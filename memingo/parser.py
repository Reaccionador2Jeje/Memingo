from dataclasses import dataclass
from .lexer import Lexer, LexerError, Token


@dataclass
class Program:
    statements: list


@dataclass
class Borrow:
    package: object
    alias: str = None


@dataclass
class Export:
    declaration: object


@dataclass
class Let:
    name: str
    value: object
    annotation: str = None


@dataclass
class Assign:
    name: str
    value: object


@dataclass
class SetProperty:
    target: object
    key: object
    value: object


@dataclass
class Attempt:
    body: list
    name: str
    handler: list


@dataclass
class Throw:
    value: object


@dataclass
class Interface:
    name: str
    methods: list


@dataclass
class Squad:
    name: str
    parent: object
    members: list
    contracts: list = None


@dataclass
class Say:
    value: object


@dataclass
class Return:
    value: object


@dataclass
class If:
    condition: object
    then_branch: list
    else_branch: list


@dataclass
class While:
    condition: object
    body: list


@dataclass
class Function:
    name: str
    params: list
    body: list
    param_types: dict = None
    return_type: str = None


@dataclass
class Literal:
    value: object


@dataclass
class Variable:
    name: str


@dataclass
class ListExpression:
    items: list


@dataclass
class MapExpression:
    entries: list


@dataclass
class Get:
    target: object
    key: object


@dataclass
class Binary:
    operator: str
    left: object
    right: object


@dataclass
class Unary:
    operator: str
    operand: object


@dataclass
class Call:
    callee: object
    arguments: list


class ParseError(Exception):
    pass


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0
        self.block_depth = 0

    def parse(self):
        statements = []
        self._skip_separators()
        while not self._check("EOF"):
            statements.append(self._statement())
            self._skip_separators()
        return Program(statements)

    def _statement(self):
        token = self._peek()
        node = self._statement_impl()
        if hasattr(node, "__dict__"):
            node.line = token.line
            node.column = token.column
        return node

    def _statement_impl(self):
        if self._check("IDENTIFIER") and self._peek().value == "try" and self.tokens[self.index+1].kind == "LBRACE":
            self._advance()
            body = self._block()
            self._skip_separators()
            catch = self._consume("IDENTIFIER", "Expected catch")
            if catch.value != "catch":
                raise ParseError("Expected catch")
            self._consume("LPAREN", "Expected '('")
            name = self._consume("IDENTIFIER", "Expected error name").value
            self._consume("RPAREN", "Expected ')'")
            return Attempt(body, name, self._block())
        if self._check("IDENTIFIER") and self._peek().value == "throw" and self.tokens[self.index+1].kind == "LPAREN":
            self._advance()
            self._advance()
            value = self._expression()
            self._consume("RPAREN", "Expected ')'")
            return Throw(value)
        if self._check("IDENTIFIER") and self._peek().value == "interface" and self.tokens[self.index+1].kind == "IDENTIFIER":
            self._advance()
            name = self._advance().value
            self._consume("LBRACE", "Expected interface body")
            self._skip_separators()
            methods = []
            while not self._check("RBRACE"):
                self._consume("RITUAL", "Expected method signature")
                methods.append(self._function_statement(signature_only=True))
                self._skip_separators()
            self._consume("RBRACE", "Expected closing brace")
            if len({m.name for m in methods}) != len(methods):
                raise ParseError("Duplicate interface method")
            return Interface(name, methods)
        if self._check("IDENTIFIER") and self._peek().value == "squad" and self.tokens[self.index+1].kind == "IDENTIFIER":
            self._advance()
            name = self._advance().value
            parent = None
            if self._check("IDENTIFIER") and self._peek().value == "extends":
                self._advance()
                parent = Variable(self._consume("IDENTIFIER", "Expected parent class").value)
            contracts = []
            if self._check("IDENTIFIER") and self._peek().value == "implements":
                self._advance()
                while True:
                    contracts.append(self._consume("IDENTIFIER", "Expected interface name").value)
                    if not self._match("COMMA"): break
            members = self._block()
            if any(not isinstance(m, (Let, Function)) for m in members):
                raise ParseError("Class members must be vibe or ritual declarations")
            return Squad(name, parent, members, contracts)
        if self._match("VIBE"):
            return self._let_statement()
        if self._match("RITUAL"):
            return self._function_statement()
        if self._match("WHEN"):
            return self._if_statement()
        if self._match("GRIND"):
            return self._while_statement()
        if self._match("DROP"):
            return Return(self._expression())
        if self._match("SPILL"):
            return Say(self._expression())
        if self._match("BORROW"):
            package = self._expression()
            alias = None
            if self._check("IDENTIFIER") and self._peek().value == "as":
                self._advance()
                alias = self._consume("IDENTIFIER", "Expected module alias after 'as'").value
            return Borrow(package, alias)
        if self._match("EXPORT"):
            if self.block_depth:
                raise ParseError("'export' declarations must be at module top level")
            declaration = self._statement_impl()
            if not isinstance(declaration, (Let, Function)):
                raise ParseError("'export' must precede a top-level 'vibe' or 'ritual' declaration")
            return Export(declaration)
        if self._check("IDENTIFIER"):
            name = self._advance().value
            if self._match("EQUAL"):
                return Assign(name, self._expression())
            self.index -= 1
        expr = self._expression()
        if isinstance(expr, Get) and self._match("EQUAL"):
            return SetProperty(expr.target, expr.key, self._expression())
        return expr

    def _let_statement(self):
        name = self._consume("IDENTIFIER", "Expected variable name after 'vibe'").value
        annotation = None
        if self._match("COLON"):
            annotation = self._consume("IDENTIFIER", "Expected type name").value
            if annotation not in ("whole", "caption", "party", "based", "ghost", "list", "object", "any"):
                raise ParseError("Unknown type: " + annotation)
        self._consume("EQUAL", "Expected '=' after variable name")
        return Let(name, self._expression(), annotation)

    def _type_annotation(self):
        token = self._advance()
        if token.value not in ("whole", "caption", "party", "based", "ghost", "list", "object", "any"):
            raise ParseError("Unknown type: " + str(token.value))
        return token.value

    def _function_statement(self, signature_only=False):
        name = self._consume("IDENTIFIER", "Expected function name").value
        self._consume("LPAREN", "Expected '(' after function name")
        self._skip_separators()
        params, types = [], {}
        while not self._check("RPAREN"):
            param = self._consume("IDENTIFIER", "Expected parameter name").value
            if param in params:
                raise ParseError("Duplicate parameter: " + param)
            params.append(param)
            if self._match("COLON"):
                types[param] = self._type_annotation()
            self._skip_separators()
            if not self._match("COMMA"):
                break
            self._skip_separators()
        self._consume("RPAREN", "Expected ')' after parameters")
        result = self._type_annotation() if self._match("COLON") else None
        return Function(name, params, [] if signature_only else self._block(), types, result)

    def _if_statement(self):
        condition = self._expression()
        then_branch = self._block()
        else_branch = []
        if self._match("NAH"):
            else_branch = self._block()
        return If(condition, then_branch, else_branch)

    def _while_statement(self):
        condition = self._expression()
        return While(condition, self._block())

    def _block(self):
        self._consume("LBRACE", "Expected '{' to start a block")
        statements = []
        self.block_depth += 1
        try:
            self._skip_separators()
            while not self._check("RBRACE") and not self._check("EOF"):
                statements.append(self._statement())
                self._skip_separators()
            self._consume("RBRACE", "Expected '}' after block")
            return statements
        finally:
            self.block_depth -= 1

    def _expression(self):
        token = self._peek()
        expression = self._or()
        if hasattr(expression, "__dict__"):
            expression.line = token.line
            expression.column = token.column
        return expression

    def _or(self):
        expr = self._and()
        while self._match("OP", "||"):
            expr = Binary("||", expr, self._and())
        return expr

    def _and(self):
        expr = self._equality()
        while self._match("OP", "&&"):
            expr = Binary("&&", expr, self._equality())
        return expr

    def _equality(self):
        expr = self._comparison()
        while self._check("OP") and self._peek().value in ("==", "!="):
            operator = self._advance().value
            expr = Binary(operator, expr, self._comparison())
        return expr

    def _comparison(self):
        expr = self._term()
        while self._check("OP") and self._peek().value in ("<", ">", "<=", ">="):
            operator = self._advance().value
            expr = Binary(operator, expr, self._term())
        return expr

    def _term(self):
        expr = self._factor()
        while self._check("PLUS") or self._check("MINUS"):
            operator = self._advance().value
            expr = Binary(operator, expr, self._factor())
        return expr

    def _factor(self):
        expr = self._unary()
        while self._check("STAR") or self._check("SLASH") or self._check("PERCENT"):
            operator = self._advance().value
            expr = Binary(operator, expr, self._unary())
        return expr

    def _unary(self):
        if self._check("OP") and self._peek().value in ("!", "-"):
            operator = self._advance().value
            return Unary(operator, self._unary())
        if self._match("MINUS"):
            return Unary("-", self._unary())
        return self._call()

    def _call(self):
        expr = self._primary()
        while True:
            if self._match("LPAREN"):
                arguments = []
                self._skip_separators()
                if not self._check("RPAREN"):
                    arguments.append(self._expression())
                    while True:
                        self._skip_separators()
                        if not self._match("COMMA"):
                            break
                        self._skip_separators()
                        if self._check("RPAREN"):
                            break
                        arguments.append(self._expression())
                self._skip_separators()
                self._consume("RPAREN", "Expected ')' after arguments")
                expr = Call(expr, arguments)
            elif self._match("DOT"):
                key = self._consume("IDENTIFIER", "Expected property name after '.'").value
                expr = Get(expr, Literal(key))
            elif self._match("LBRACKET"):
                self._skip_separators()
                key = self._expression()
                self._skip_separators()
                self._consume("RBRACKET", "Expected ']' after index")
                expr = Get(expr, key)
            else:
                break
        return expr

    def _primary(self):
        if self._match("NUMBER"):
            return Literal(self._previous().value)
        if self._match("STRING"):
            return Literal(self._previous().value)
        if self._match("BASED"):
            return Literal(True)
        if self._match("CRINGE"):
            return Literal(False)
        if self._match("GHOST"):
            return Literal(None)
        if self._match("IDENTIFIER"):
            return Variable(self._previous().value)
        if self._match("LPAREN"):
            expr = self._expression()
            self._consume("RPAREN", "Expected ')' after expression")
            return expr
        if self._match("LBRACKET"):
            items = []
            self._skip_separators()
            if not self._check("RBRACKET"):
                items.append(self._expression())
                while True:
                    self._skip_separators()
                    if not self._match("COMMA"):
                        break
                    self._skip_separators()
                    if self._check("RBRACKET"):
                        break
                    items.append(self._expression())
            self._skip_separators()
            self._consume("RBRACKET", "Expected ']' after list")
            return ListExpression(items)
        if self._match("LBRACE"):
            entries = []
            self._skip_separators()
            if not self._check("RBRACE"):
                while True:
                    if self._check("STRING"):
                        key = self._advance().value
                    else:
                        key = self._consume("IDENTIFIER", "Expected object key").value
                    self._consume("COLON", "Expected ':' after object key")
                    entries.append((key, self._expression()))
                    self._skip_separators()
                    if not self._match("COMMA"):
                        break
                    self._skip_separators()
                    if self._check("RBRACE"):
                        break
            self._skip_separators()
            self._consume("RBRACE", "Expected '}' after object")
            return MapExpression(entries)
        raise ParseError(f"Unexpected token {self._peek().value!r} at line {self._peek().line}, column {self._peek().column}")

    def _skip_separators(self):
        while self._match("NEWLINE") or self._match("SEMICOLON"):
            pass

    def _match(self, kind, value=None):
        if self._check(kind) and (value is None or self._peek().value == value):
            self._advance()
            return True
        return False

    def _check(self, kind):
        return self._peek().kind == kind

    def _advance(self):
        if not self._check("EOF"):
            self.index += 1
        return self.tokens[self.index - 1]

    def _previous(self):
        return self.tokens[self.index - 1]

    def _peek(self):
        return self.tokens[self.index]

    def _consume(self, kind, message):
        if self._check(kind):
            return self._advance()
        token = self._peek()
        raise ParseError(f"{message} at line {token.line}, column {token.column}")


def parse(source):
    tokens = Lexer(source).tokenize()
    return Parser(tokens).parse()
