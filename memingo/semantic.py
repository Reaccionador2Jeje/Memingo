"""Static semantic analysis for Memingo source programs.

The checker is deliberately conservative: it validates lexical names, declarations,
return placement and known user-function arity without executing user code.
"""
from dataclasses import dataclass

from .parser import (
    Assign, Binary, Borrow, Call, Export, Function, Get, If, Let, ListExpression,
    Literal, MapExpression, Program, Return, Say, Unary, Variable, While,
    Squad, Interface, Attempt, Throw, SetProperty,
)


BUILTINS = {
    "program_args", "program_is_entry", "headcount", "whatkind", "json_parse", "json_stringify", "env", "random",
    "random_int", "shuffle", "uuid", "range", "keys", "values", "push",
    "append", "set_value", "delete_key", "upper", "lower", "trim", "split",
    "join", "replace", "contains", "starts_with", "ends_with", "meme_case",
    "meme", "classic", "meme_info", "meme_catalog", "meme_search",
    "meme_caption", "meme_react", "slice", "repeat", "lines", "sort",
    "reverse", "unique", "sum", "min", "max", "abs", "floor", "ceil",
    "round", "clamp", "parse_int", "parse_float", "map", "filter", "reduce",
    "now", "sleep", "http_get", "http_post", "read_file", "write_file",
    "file_exists", "list_files", "api", "api_route", "api_get", "api_post",
    "api_put", "api_patch", "api_delete", "api_use", "response_header",
    "response_status", "response_body", "request_json", "request_form",
    "request_files", "save_upload", "response_json", "response_text",
    "response_html", "response_redirect", "response_error", "api_listen",
    "process", "storage", "ipc", "host", "ai", "gui", "tasks", "sqlite", "crypto", "csv", "compression", "dates", "encoding",
}


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    line: int
    column: int
    severity: str = "error"

    def __str__(self):
        return f"{self.severity}: {self.message} [MGO{self.code}] at {self.line}:{self.column}"


class _Scope:
    def __init__(self, parent=None, function=False):
        self.parent = parent
        self.function = function
        self.names = {}
        self.functions = {}

    def resolve(self, name):
        scope = self
        while scope is not None:
            if name in scope.names:
                return scope.names[name]
            scope = scope.parent
        return None

    def resolve_function(self, name):
        scope = self
        while scope is not None:
            if name in scope.functions:
                return scope.functions[name]
            scope = scope.parent
        return None


class SemanticAnalyzer:
    def __init__(self, filename="<memory>", imported_symbols=None, imported_namespaces=None):
        self.filename = filename
        self.diagnostics = []
        self.scope = _Scope()
        self.imported_namespaces = imported_namespaces or {}
        self.namespaces = {}
        for name in BUILTINS:
            self.scope.names[name] = (0, 0)
        for name, arity in (imported_symbols or {}).items():
            if name not in BUILTINS:
                self.scope.names[name] = (-1, -1)
                if isinstance(arity, int):
                    self.scope.functions[name] = arity

    def analyze(self, program):
        self._statements(program.statements)
        return self.diagnostics

    def _report(self, code, message, node):
        self.diagnostics.append(Diagnostic(
            code, message, getattr(node, "line", 1),
            getattr(node, "column", 1),
        ))

    def _declare(self, name, node, arity=None):
        if name in self.scope.names and name not in BUILTINS:
            self._report("1001", f"'{name}' is already declared in this scope", node)
            return
        if name in BUILTINS:
            self._report("1002", f"'{name}' shadows a built-in name", node)
            return
        location = (getattr(node, "line", 1), getattr(node, "column", 1))
        self.scope.names[name] = location
        if arity is not None:
            self.scope.functions[name] = arity

    def _statements(self, statements):
        for node in statements:
            if isinstance(node, Interface):
                self._declare(node.name, node)
            elif isinstance(node, Squad):
                if node.parent is not None:
                    self._expression(node.parent)
                for contract in node.contracts or []:
                    if self.scope.resolve(contract) is None:
                        self._report("1006", f"undefined interface '{contract}'", node)
                self._declare(node.name, node)
                previous = self.scope
                self.scope = _Scope(previous)
                self.scope.names["self"] = (0, 0)
                seen = set()
                for member in node.members:
                    if member.name in seen:
                        self._report("1001", f"duplicate class member '{member.name}'", member)
                    seen.add(member.name)
                    if isinstance(member, Function):
                        outer = self.scope
                        self.scope = _Scope(outer, function=True)
                        for param in member.params:
                            self.scope.names[param] = (0, 0)
                        self._statements(member.body)
                        self.scope = outer
                    elif isinstance(member, Let):
                        self._expression(member.value)
                        self._literal_type(member.value, member.annotation, member)
                self.scope = previous
            elif isinstance(node, Attempt):
                self._in_block(node.body)
                previous = self.scope
                self.scope = _Scope(previous)
                self._declare(node.name, node)
                self._statements(node.handler)
                self.scope = previous
            elif isinstance(node, Throw):
                self._expression(node.value)
            elif isinstance(node, SetProperty):
                self._expression(node.target)
                self._expression(node.key)
                self._expression(node.value)
            elif isinstance(node, Let):
                self._literal_type(node.value, node.annotation, node)
                self._expression(node.value)
                self._declare(node.name, node)
            elif isinstance(node, Assign):
                self._expression(node.value)
                if self.scope.resolve(node.name) is None:
                    self._report("1003", f"cannot assign to undeclared name '{node.name}'", node)
            elif isinstance(node, Function):
                self._declare(node.name, node, len(node.params))
                child = _Scope(self.scope, function=True)
                previous = self.scope
                self.scope = child
                for parameter in node.params:
                    if parameter in child.names:
                        self._report("1004", f"duplicate parameter '{parameter}'", node)
                    child.names[parameter] = (getattr(node, "line", 1), getattr(node, "column", 1))
                self._statements(node.body)
                self.scope = previous
            elif isinstance(node, Return):
                if not self._inside_function():
                    self._report("1005", "'drop' can only be used inside a ritual", node)
                self._expression(node.value)
            elif isinstance(node, If):
                self._expression(node.condition)
                self._in_block(node.then_branch)
                if node.else_branch:
                    self._in_block(node.else_branch)
            elif isinstance(node, While):
                self._expression(node.condition)
                self._in_block(node.body)
            elif isinstance(node, Say):
                self._expression(node.value)
            elif isinstance(node, Borrow):
                self._expression(node.package)
                if node.alias:
                    if node.alias in self.scope.names and node.alias not in BUILTINS:
                        self._report("1001", f"'{node.alias}' is already declared in this scope", node)
                    elif node.alias in BUILTINS:
                        self._report("1002", f"'{node.alias}' shadows a built-in name", node)
                    else:
                        self.scope.names[node.alias] = (getattr(node, "line", 1), getattr(node, "column", 1))
                        self.namespaces[node.alias] = self.imported_namespaces.get(node.alias, {})
            elif isinstance(node, Export):
                self._statements([node.declaration])
            else:
                self._expression(node)

    def _literal_type(self, expression, annotation, node):
        if not annotation or annotation == "any" or not isinstance(expression, Literal):
            return
        value = expression.value
        checks = {"whole": type(value) is int, "party": type(value) in (int,float),
                  "caption": isinstance(value,str), "based": type(value) is bool,
                  "ghost": value is None, "list": isinstance(value,list),
                  "object": isinstance(value,dict)}
        if annotation in checks and not checks[annotation]:
            self._report("1009", f"literal is incompatible with type '{annotation}'", node)

    def _namespace_value(self, node):
        if isinstance(node, Variable):
            return self.namespaces.get(node.name)
        if isinstance(node, Get) and isinstance(node.key, Literal):
            parent = self._namespace_value(node.target)
            if isinstance(parent, dict):
                return parent.get(node.key.value)
        return None

    def _inside_function(self):
        scope = self.scope
        while scope is not None:
            if scope.function:
                return True
            scope = scope.parent
        return False

    def _in_block(self, statements):
        previous = self.scope
        self.scope = _Scope(previous, function=previous.function)
        self._statements(statements)
        self.scope = previous

    def _expression(self, node):
        if isinstance(node, Variable):
            if self.scope.resolve(node.name) is None:
                self._report("1006", f"undefined name '{node.name}'", node)
        elif isinstance(node, Call):
            if isinstance(node.callee, Variable):
                if self.scope.resolve(node.callee.name) is None:
                    self._report("1006", f"undefined name '{node.callee.name}'", node)
            elif isinstance(node.callee, Get) and isinstance(node.callee.key, Literal):
                self._expression(node.callee.target)
                self._expression(node.callee.key)
            else:
                self._expression(node.callee)
            for argument in node.arguments:
                self._expression(argument)
            if isinstance(node.callee, Variable):
                expected = self.scope.resolve_function(node.callee.name)
                if expected is not None and expected != len(node.arguments):
                    self._report(
                        "1007",
                        f"'{node.callee.name}' expects {expected} argument(s), got {len(node.arguments)}",
                        node,
                    )
            elif isinstance(node.callee, Get) and isinstance(node.callee.key, Literal):
                namespace = self._namespace_value(node.callee.target)
                if isinstance(namespace, dict):
                    member_name = node.callee.key.value
                    member = namespace.get(member_name)
                    if member_name not in namespace:
                        self._report("1008", f"module member '{member_name}' is not exported", node)
                    elif isinstance(member, int) and member != len(node.arguments):
                        self._report("1007", f"module ritual '{member_name}' expects {member} argument(s), got {len(node.arguments)}", node)
        elif isinstance(node, Binary):
            self._expression(node.left)
            self._expression(node.right)
        elif isinstance(node, Unary):
            self._expression(node.operand)
        elif isinstance(node, (ListExpression,)):
            for item in node.items:
                self._expression(item)
        elif isinstance(node, MapExpression):
            for _, value in node.entries:
                self._expression(value)
        elif isinstance(node, Get):
            self._expression(node.target)
            self._expression(node.key)
            if isinstance(node.key, Literal):
                namespace = self._namespace_value(node.target)
                if isinstance(namespace, dict) and node.key.value not in namespace:
                    self._report("1008", f"module member '{node.key.value}' is not exported", node)
        elif isinstance(node, Literal):
            return


def analyze(program, filename="<memory>", imported_symbols=None, imported_namespaces=None):
    """Analyze a program with symbols and namespace exports from borrowed modules."""
    return SemanticAnalyzer(
        filename, imported_symbols=imported_symbols,
        imported_namespaces=imported_namespaces,
    ).analyze(program)

