"""Experimental typed AOT compiler using a GCC/Clang-compatible C11 toolchain.

The supported subset deliberately rejects dynamic features instead of silently
changing their semantics. Python is used at build time only.
"""
from dataclasses import dataclass
from pathlib import Path
import math
import os
import shlex
import shutil
import subprocess
import tempfile

from . import parser as ast
from .native_runtime import RUNTIME as _RUNTIME


class NativeError(ValueError):
    """A source or toolchain error in the experimental native backend."""


_TYPES = {"whole": "int64_t", "based": "bool", "party": "double",
          "caption": "mgo_text *", "list": "mgo_list *"}
_REFS = {"caption", "list"}
_MIN = -(1 << 63)
_MAX = (1 << 63) - 1


@dataclass(frozen=True)
class Value:
    code: str
    kind: str


@dataclass(frozen=True)
class Signature:
    symbol: str
    params: tuple
    result: str


class Compiler:
    def __init__(self):
        self.functions = {}
        self.scopes = []
        self.owned = []
        self.lines = []
        self.depth = 0
        self.counter = 0
        self.return_type = None
        self.location = None

    def fail(self, message, node=None):
        node = node or self.location
        line = getattr(node, "line", 1)
        col = getattr(node, "column", 1)
        raise NativeError(f"{line}:{col}: {message}")

    def fresh(self, prefix="v"):
        self.counter += 1
        return f"mgo_{prefix}_{self.counter}"

    def emit(self, line):
        self.lines.append("    " * self.depth + line)

    def push(self):
        self.scopes.append({})
        self.owned.append([])
        self.depth += 1

    def cleanup(self, values):
        for value in reversed(values):
            self.emit(f"mgo_release_{value.kind}({value.code});")

    def pop(self, returned=False):
        if not returned:
            self.cleanup(self.owned[-1])
        self.owned.pop()
        self.scopes.pop()
        self.depth -= 1

    def track(self, value):
        if value.kind in _REFS:
            self.owned[-1].append(value)

    def retain(self, value):
        return f"mgo_retain_{value.kind}({value.code})" if value.kind in _REFS else value.code

    def coerce(self, value, kind):
        if kind == "party" and value.kind == "whole":
            return self.temporary(f"(double){value.code}", "party")
        self.require(value, kind)
        return value

    def lookup(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        self.fail(f"unknown native variable '{name}'")

    def declare(self, name, kind):
        if name in self.scopes[-1]:
            self.fail(f"duplicate declaration '{name}'")
        if name in self.functions:
            self.fail(f"variable '{name}' conflicts with ritual")
        value = Value(self.fresh(), kind)
        self.scopes[-1][name] = value
        self.track(value)
        return value

    def temporary(self, code, kind, *, owned=False):
        value = Value(self.fresh("tmp"), kind)
        if kind in _REFS and not owned:
            code = f"mgo_retain_{kind}({code})"
        self.emit(f"{_TYPES[kind]} {value.code} = {code};")
        self.track(value)
        return value

    def text_literal(self, value):
        data = value.encode("utf-8")
        encoded = ", ".join(str(byte) for byte in data) or "0"
        return self.temporary(f"mgo_text_new((const unsigned char[]){{{encoded}}}, {len(data)})",
                              "caption", owned=True)

    def require(self, value, kind):
        if value.kind != kind:
            self.fail(f"expected {kind}, got {value.kind}")

    def expression(self, node):
        if isinstance(node, ast.Literal):
            if type(node.value) is bool:
                return Value("true" if node.value else "false", "based")
            if type(node.value) is int:
                if not _MIN <= node.value <= _MAX:
                    self.fail("whole literal is outside signed 64-bit range")
                return Value("INT64_MIN" if node.value == _MIN else f"INT64_C({node.value})", "whole")
            if type(node.value) is float:
                if not math.isfinite(node.value):
                    self.fail("party literal must be finite")
                return Value(node.value.hex(), "party")
            if isinstance(node.value, str):
                return self.text_literal(node.value)
            self.fail("unsupported native literal")
        if isinstance(node, ast.ListExpression):
            result = self.temporary("mgo_list_new()", "list", owned=True)
            for item in node.items:
                value = self.expression(item)
                self.require(value, "whole")
                self.emit(f"mgo_list_push({result.code}, {value.code});")
            return result
        if isinstance(node, ast.Get):
            target = self.expression(node.target)
            index = self.expression(node.key)
            self.require(index, "whole")
            if target.kind == "list":
                return self.temporary(f"mgo_list_get({target.code}, {index.code})", "whole")
            if target.kind == "caption":
                return self.temporary(f"mgo_text_get({target.code}, {index.code})", "caption", owned=True)
            self.fail("native indexing requires list or caption")
        if isinstance(node, ast.Variable):
            return self.lookup(node.name)
        if isinstance(node, ast.Unary):
            if (node.operator == "-" and isinstance(node.operand, ast.Literal)
                    and type(node.operand.value) is int and node.operand.value == 1 << 63):
                return Value("INT64_MIN", "whole")
            value = self.expression(node.operand)
            if node.operator == "-":
                if value.kind == "party":
                    return self.temporary(f"mgo_finite(-{value.code})", "party")
                self.require(value, "whole")
                return self.temporary(f"mgo_sub(0, {value.code})", "whole")
            if node.operator == "!":
                self.require(value, "based")
                return self.temporary(f"!{value.code}", "based")
            self.fail(f"unsupported unary operator {node.operator}")
        if isinstance(node, ast.Binary):
            left = self.expression(node.left)
            op = node.operator
            # Explicit control flow keeps short-circuit semantics and evaluation order.
            if op in ("&&", "||"):
                self.require(left, "based")
                result = self.temporary(left.code, "based")
                self.emit(f"if ({'' if op == '&&' else '!'}{result.code}) {{")
                self.push()
                right = self.expression(node.right)
                self.require(right, "based")
                self.emit(f"{result.code} = {right.code};")
                self.pop()
                self.emit("}")
                return result
            # Value snapshots preserve left-to-right evaluation even around calls.
            left = self.temporary(left.code, left.kind)
            right = self.expression(node.right)
            comparisons = ("==", "!=", "<", "<=", ">", ">=")
            if left.kind == right.kind == "caption":
                if op == "+":
                    return self.temporary(f"mgo_text_concat({left.code}, {right.code})",
                                          "caption", owned=True)
                if op in comparisons:
                    return self.temporary(f"mgo_text_compare({left.code}, {right.code}) {op} 0", "based")
            if left.kind == right.kind == "list" and op in comparisons:
                return self.temporary(f"mgo_list_compare({left.code}, {right.code}) {op} 0", "based")
            if op in ("+", "-", "*", "%") and left.kind == right.kind == "whole":
                helper = {"+": "add", "-": "sub", "*": "mul", "%": "mod"}[op]
                return self.temporary(f"mgo_{helper}({left.code}, {right.code})", "whole")
            if left.kind in ("whole", "party") and right.kind in ("whole", "party"):
                if op in ("+", "-", "*", "/", "%"):
                    left, right = self.coerce(left, "party"), self.coerce(right, "party")
                    if op in ("/", "%"):
                        helper = "div" if op == "/" else "fmod"
                        return self.temporary(f"mgo_{helper}({left.code}, {right.code})", "party")
                    return self.temporary(f"mgo_finite({left.code} {op} {right.code})", "party")
                if op in comparisons:
                    self.require(right, left.kind)  # no lossy mixed comparison
                    return self.temporary(f"{left.code} {op} {right.code}", "based")
            if op in ("==", "!=") and left.kind == right.kind == "based":
                return self.temporary(f"{left.code} {op} {right.code}", "based")
            self.fail(f"operator '{op}' is not supported for {left.kind} and {right.kind}")
        if isinstance(node, ast.Call):
            if not isinstance(node.callee, ast.Variable):
                self.fail("native calls require a named ritual")
            sig = self.functions.get(node.callee.name)
            if sig is None:
                return self.builtin(node.callee.name, node.arguments)
            if len(node.arguments) != len(sig.params):
                self.fail(f"'{node.callee.name}' expects {len(sig.params)} argument(s)")
            arguments = []
            for arg, kind in zip(node.arguments, sig.params):
                value = self.expression(arg)
                value = self.coerce(value, kind)
                arguments.append(self.temporary(value.code, kind).code)
            return self.temporary(f"{sig.symbol}({', '.join(arguments)})", sig.result,
                                  owned=sig.result in _REFS)
        self.fail(f"{type(node).__name__} is not supported by the native backend")

    def builtin(self, name, nodes):
        arities = {"headcount": (1,), "sum": (1,), "push": (2,), "append": (2,),
                   "set_value": (3,), "contains": (2,), "range": (1, 2, 3),
                   "slice": (2, 3), "reverse": (1,), "repeat": (2,), "sort": (1, 2)}
        if name not in arities:
            self.fail(f"unknown or unsupported native ritual '{name}'")
        if len(nodes) not in arities[name]:
            self.fail(f"'{name}' expects {' or '.join(map(str, arities[name]))} argument(s)")
        args = []
        for node in nodes:
            value = self.expression(node)
            args.append(self.temporary(value.code, value.kind))
        first = args[0]
        if name == "range":
            for arg in args:
                self.require(arg, "whole")
            codes = [arg.code for arg in args]
            if len(codes) == 1:
                codes.insert(0, "0")
            if len(codes) == 2:
                codes.append("1")
            return self.temporary(f"mgo_list_range({', '.join(codes)})", "list", owned=True)
        if name in ("slice", "reverse") and first.kind in _REFS:
            helper = "text" if first.kind == "caption" else "list"
            for arg in args[1:]:
                self.require(arg, "whole")
            codes = [arg.code for arg in args]
            if name == "slice" and len(codes) == 2:
                codes.append("INT64_MAX")
            return self.temporary(f"mgo_{helper}_{name}({', '.join(codes)})", first.kind, owned=True)
        if name == "repeat":
            self.require(first, "caption")
            self.require(args[1], "whole")
            return self.temporary(f"mgo_text_repeat({first.code}, {args[1].code})", "caption", owned=True)
        if name == "sort":
            self.require(first, "list")
            desc = args[1] if len(args) == 2 else Value("false", "based")
            self.require(desc, "based")
            return self.temporary(f"mgo_list_sort({first.code}, {desc.code})", "list", owned=True)
        if name == "headcount" and first.kind in _REFS:
            helper = "text" if first.kind == "caption" else "list"
            return self.temporary(f"mgo_{helper}_len({first.code})", "whole")
        if name == "contains" and first.kind == "caption":
            self.require(args[1], "caption")
            return self.temporary(f"mgo_text_contains({first.code}, {args[1].code})", "based")
        self.require(first, "list")
        for arg in args[1:]:
            self.require(arg, "whole")
        helper = {"sum": "sum", "push": "push", "append": "append",
                  "set_value": "set", "contains": "contains"}.get(name)
        if helper is None:
            self.fail(f"unsupported arguments to {name}")
        return self.temporary(f"mgo_list_{helper}({', '.join(v.code for v in args)})",
                              "based" if name == "contains" else "whole")

    def block(self, nodes):
        self.push()
        returned = self.statements(nodes)
        self.pop(returned)
        return returned

    def statements(self, nodes):
        returned = False
        for node in nodes:
            self.location = node
            if returned:
                self.fail("unreachable statement after unconditional drop")
            start = len(self.owned[-1])
            returned = self.statement(node)
            # Expression-owned references are no longer needed after their statement.
            # Declared local variables remain live until lexical scope exit.
            if not returned:
                new_values = self.owned[-1][start:]
                temporary = [v for v in new_values if v.code.startswith("mgo_tmp_")]
                self.cleanup(temporary)
                self.owned[-1][start:] = [v for v in new_values if v not in temporary]
        return returned

    def statement(self, node):
        if isinstance(node, ast.Let):
            value = self.expression(node.value)
            if node.annotation:
                value = self.coerce(value, node.annotation)
            target = self.declare(node.name, value.kind)
            self.emit(f"{_TYPES[target.kind]} {target.code} = {self.retain(value)};")
        elif isinstance(node, ast.Assign):
            target = self.lookup(node.name)
            value = self.expression(node.value)
            value = self.coerce(value, target.kind)
            if target.kind in _REFS:
                snapshot = self.temporary(value.code, value.kind)
                self.emit(f"mgo_release_{target.kind}({target.code});")
                value = snapshot
            self.emit(f"{target.code} = {self.retain(value)};")
        elif isinstance(node, ast.SetProperty):
            target = self.expression(node.target)
            self.require(target, "list")
            index = self.expression(node.key)
            self.require(index, "whole")
            value = self.expression(node.value)
            self.require(value, "whole")
            self.emit(f"mgo_list_set({target.code}, {index.code}, {value.code});")
        elif isinstance(node, ast.Say):
            if isinstance(node.value, ast.Literal) and isinstance(node.value.value, str):
                # Numeric byte array avoids C escaping, injection, and embedded-NUL issues.
                data = node.value.value.encode("utf-8") + b"\n"
                encoded = ", ".join(str(byte) for byte in data)
                self.emit(f'fwrite((const unsigned char[]){{{encoded}}}, 1, {len(data)}, stdout);')
            else:
                value = self.expression(node.value)
                self.emit(f"mgo_spill_{value.kind}({value.code});")
        elif isinstance(node, ast.Return):
            if self.return_type is None:
                self.fail("drop outside a ritual")
            value = self.expression(node.value)
            value = self.coerce(value, self.return_type)
            result = self.fresh("ret")
            self.emit(f"{_TYPES[value.kind]} {result} = {self.retain(value)};")
            self.cleanup([item for scope in self.owned for item in scope])
            self.emit(f"return {result};")
            return True
        elif isinstance(node, ast.If):
            condition = self.expression(node.condition)
            self.require(condition, "based")
            self.emit(f"if ({condition.code}) {{")
            a = self.block(node.then_branch)
            self.emit("}")
            if node.else_branch:
                self.emit("else {")
                b = self.block(node.else_branch)
                self.emit("}")
                return a and b
        elif isinstance(node, ast.While):
            self.emit("while (true) {")
            self.push()
            condition = self.expression(node.condition)
            self.require(condition, "based")
            self.emit(f"if (!{condition.code}) {{")
            self.depth += 1
            self.cleanup(self.owned[-1])
            self.emit("break;")
            self.depth -= 1
            self.emit("}")
            self.block(node.body)
            self.pop()
            self.emit("}")
        elif isinstance(node, ast.Call):
            value = self.expression(node)
            self.emit(f"(void){value.code};")
        else:
            self.fail(f"{type(node).__name__} statement is not supported by native mode")
        return False

    def compile(self, source):
        program = ast.parse(source)
        functions = [n for n in program.statements if isinstance(n, ast.Function)]
        for func in functions:
            self.location = func
            if func.name in self.functions:
                self.fail(f"duplicate ritual '{func.name}'")
            types = func.param_types or {}
            params = tuple(types.get(name) for name in func.params)
            if func.return_type not in _TYPES or any(t not in _TYPES for t in params):
                self.fail("native rituals require supported type annotations for every parameter and return")
            self.functions[func.name] = Signature(self.fresh("fn"), params, func.return_type)
        self.lines.append(_RUNTIME)
        for func in functions:
            sig = self.functions[func.name]
            types = ", ".join(_TYPES[p] for p in sig.params) or "void"
            self.emit(f"static {_TYPES[sig.result]} {sig.symbol}({types});")
        for func in functions:
            sig = self.functions[func.name]
            self.location = func
            self.scopes = [{}]
            self.owned = [[]]
            self.return_type = sig.result
            params = [self.declare(n, t) for n, t in zip(func.params, sig.params)]
            args = ", ".join(f"{_TYPES[p.kind]} {p.code}" for p in params) or "void"
            self.emit(f"static {_TYPES[sig.result]} {sig.symbol}({args}) {{")
            self.depth += 1
            for param in params:
                if param.kind in _REFS:
                    self.emit(f"{param.code} = {self.retain(param)};")
            if not self.statements(func.body):
                self.fail(f"ritual '{func.name}' must drop a value on every path", func)
            self.depth -= 1
            self.emit("}")
        self.scopes = [{}]
        self.owned = [[]]
        self.return_type = None
        self.emit("int main(void) {")
        self.depth += 1
        self.statements([n for n in program.statements if not isinstance(n, ast.Function)])
        self.cleanup(self.owned[-1])
        self.emit("mgo_verify_heap();")
        self.emit("return 0;")
        self.depth -= 1
        self.emit("}")
        return "\n".join(self.lines) + "\n"


def emit_c(source):
    """Validate and lower a source string to standalone C11."""
    return Compiler().compile(source)


def build(source, output, *, optimize=False, compiler=None, verify_heap=False):
    """Build an OS-native executable and atomically replace output on success."""
    code = emit_c(source)
    command = shlex.split(compiler or os.environ.get("CC") or "cc")
    if not command or not shutil.which(command[0]):
        raise NativeError("C toolchain not found; install GCC or Clang, or set CC")
    path = Path(output).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mgo-native-", dir=path.parent) as directory:
        c_file = Path(directory) / "program.c"
        binary = Path(directory) / ("program.exe" if os.name == "nt" else "program")
        c_file.write_text(code, encoding="utf-8")
        flags = ["-DMGO_VERIFY_HEAP"] if verify_heap else []
        proc = subprocess.run([*command, "-std=c11", "-O3" if optimize else "-O0",
                               *flags, str(c_file), "-o", str(binary), "-lm"],
                              capture_output=True, text=True)
        if proc.returncode:
            raise NativeError(f"C compiler failed: {proc.stderr.strip()}")
        os.replace(binary, path)
    return path
