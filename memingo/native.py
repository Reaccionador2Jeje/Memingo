"""Experimental typed AOT compiler using a GCC/Clang-compatible C11 toolchain.

The supported subset deliberately rejects dynamic features instead of silently
changing their semantics. Python is used at build time only.
"""
from dataclasses import dataclass
from pathlib import Path
import os
import shlex
import shutil
import subprocess
import tempfile

from . import parser as ast


class NativeError(ValueError):
    """A source or toolchain error in the experimental native backend."""


_TYPES = {"whole": "int64_t", "based": "bool"}
_MIN = -(1 << 63)
_MAX = (1 << 63) - 1

_RUNTIME = r'''
#include <stdint.h>
#include <stdbool.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <limits.h>

static void mgo_trap(const char *message) {
    fprintf(stderr, "Memingo native error: %s\n", message);
    exit(1);
}
static inline int64_t mgo_add(int64_t a, int64_t b) {
    int64_t out;
    if (__builtin_add_overflow(a, b, &out)) mgo_trap("whole overflow");
    return out;
}
static inline int64_t mgo_sub(int64_t a, int64_t b) {
    int64_t out;
    if (__builtin_sub_overflow(a, b, &out)) mgo_trap("whole overflow");
    return out;
}
static inline int64_t mgo_mul(int64_t a, int64_t b) {
    int64_t out;
    if (__builtin_mul_overflow(a, b, &out)) mgo_trap("whole overflow");
    return out;
}
static inline int64_t mgo_mod(int64_t a, int64_t b) {
    if (b == 0) mgo_trap("modulo by zero");
    if (a == INT64_MIN && b == -1) return 0;
    int64_t r = a % b;
    return (r != 0 && ((r < 0) != (b < 0))) ? r + b : r;
}
static inline void mgo_spill_whole(int64_t v) { printf("%" PRId64 "\n", v); }
static inline void mgo_spill_based(bool v) { puts(v ? "based" : "cringe"); }
'''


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
        self.depth += 1

    def pop(self):
        self.scopes.pop()
        self.depth -= 1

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
        return value

    def temporary(self, code, kind):
        value = Value(self.fresh("tmp"), kind)
        self.emit(f"{_TYPES[kind]} {value.code} = {code};")
        return value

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
            self.fail("native expressions support only whole and based; text literals may be spilled")
        if isinstance(node, ast.Variable):
            return self.lookup(node.name)
        if isinstance(node, ast.Unary):
            if (node.operator == "-" and isinstance(node.operand, ast.Literal)
                    and type(node.operand.value) is int and node.operand.value == 1 << 63):
                return Value("INT64_MIN", "whole")
            value = self.expression(node.operand)
            if node.operator == "-":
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
            if op in ("+", "-", "*", "%"):
                self.require(left, "whole")
                self.require(right, "whole")
                helper = {"+": "add", "-": "sub", "*": "mul", "%": "mod"}[op]
                return self.temporary(f"mgo_{helper}({left.code}, {right.code})", "whole")
            if op in ("==", "!=", "<", "<=", ">", ">="):
                self.require(right, left.kind)
                if op not in ("==", "!="):
                    self.require(left, "whole")
                return self.temporary(f"{left.code} {op} {right.code}", "based")
            self.fail(f"operator '{op}' is not supported by native whole/based mode")
        if isinstance(node, ast.Call):
            if not isinstance(node.callee, ast.Variable):
                self.fail("native calls require a named ritual")
            sig = self.functions.get(node.callee.name)
            if sig is None:
                self.fail(f"unknown or unsupported native ritual '{node.callee.name}'")
            if len(node.arguments) != len(sig.params):
                self.fail(f"'{node.callee.name}' expects {len(sig.params)} argument(s)")
            arguments = []
            for arg, kind in zip(node.arguments, sig.params):
                value = self.expression(arg)
                self.require(value, kind)
                arguments.append(self.temporary(value.code, kind).code)
            return self.temporary(f"{sig.symbol}({', '.join(arguments)})", sig.result)
        self.fail(f"{type(node).__name__} is not supported by the native backend")

    def block(self, nodes):
        self.push()
        returned = self.statements(nodes)
        self.pop()
        return returned

    def statements(self, nodes):
        returned = False
        for node in nodes:
            self.location = node
            if returned:
                self.fail("unreachable statement after unconditional drop")
            returned = self.statement(node)
        return returned

    def statement(self, node):
        if isinstance(node, ast.Let):
            value = self.expression(node.value)
            if node.annotation:
                self.require(value, node.annotation)
            target = self.declare(node.name, value.kind)
            self.emit(f"{_TYPES[target.kind]} {target.code} = {value.code};")
        elif isinstance(node, ast.Assign):
            target = self.lookup(node.name)
            value = self.expression(node.value)
            self.require(value, target.kind)
            self.emit(f"{target.code} = {value.code};")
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
            self.require(value, self.return_type)
            self.emit(f"return {value.code};")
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
            self.emit(f"if (!{condition.code}) break;")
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
                self.fail("native rituals require whole/based annotations for every parameter and return")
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
            self.return_type = sig.result
            params = [self.declare(n, t) for n, t in zip(func.params, sig.params)]
            args = ", ".join(f"{_TYPES[p.kind]} {p.code}" for p in params) or "void"
            self.emit(f"static {_TYPES[sig.result]} {sig.symbol}({args}) {{")
            self.depth += 1
            if not self.statements(func.body):
                self.fail(f"ritual '{func.name}' must drop a value on every path", func)
            self.depth -= 1
            self.emit("}")
        self.scopes = [{}]
        self.return_type = None
        self.emit("int main(void) {")
        self.depth += 1
        self.statements([n for n in program.statements if not isinstance(n, ast.Function)])
        self.emit("return 0;")
        self.depth -= 1
        self.emit("}")
        return "\n".join(self.lines) + "\n"


def emit_c(source):
    """Validate and lower a source string to standalone C11."""
    return Compiler().compile(source)


def build(source, output, *, optimize=False, compiler=None):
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
        proc = subprocess.run([*command, "-std=c11", "-O3" if optimize else "-O0",
                               str(c_file), "-o", str(binary)],
                              capture_output=True, text=True)
        if proc.returncode:
            raise NativeError(f"C compiler failed: {proc.stderr.strip()}")
        os.replace(binary, path)
    return path
