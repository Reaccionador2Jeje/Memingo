# Memingo Native (experimental, 1.0 runtime)

The native backend is opt-in. It shares Memingo's existing lexer and parser
but performs additional strict type, scope, return and supported-feature
checks, then lowers the AST to C11. GCC or Clang compiles this to a native
executable. The emitted executable does not embed Python or the bytecode VM.
The normal interpreter, MGOA, graphical packages and .mgc format are unchanged.

<img src="../branding/mingo-shiba.svg" width="160" alt="Mingo, a Shiba Inu with a blue neckerchief">

## Quick start / Inicio rápido

On Debian, Ubuntu and AnduinOS, install the native toolchain if needed:

```sh
sudo apt install build-essential
memingo check --native examples/native/prime.mgo
memingo compile examples/native/prime.mgo --native --optimize -o prime
./prime
# 9592
memingo compile examples/native/prime.mgo --emit-c -o prime.c
memingo benchmark --repeats 3
memingo benchmark --vm --repeats 1
memingo compile examples/native/collections.mgo --native --optimize --verify-heap -o collections
./collections
```

Use `--cc clang` or the `CC` environment variable to select a compatible
compiler. For an existing project with a `memingo.toml` entry, use
`memingo build --native --release`; the binary is written under `dist/`.
The usual `memingo build` still builds the project archive.

```mgo
ritual factorial(n: whole): whole {
    when n <= 1 { drop 1 }
    drop n * factorial(n - 1)
}
spill factorial(10)
```

## Supported subset

- Signed 64-bit `whole` values, `based`/`cringe` booleans, finite
 64-bit floating-point `party`, immutable UTF-8 `caption`, and mutable
 `list` values containing only signed 64-bit integers.
- Reference-counted native heap storage for captions and lists, with cleanup
  after each statement, on block exit, on loop exit and before ritual returns.
  List assignment shares the same list (like the interpreter); `slice`,
  `reverse` and `sort` produce independent collections.
- UTF-8 text concatenation, comparisons, code-point indexing, `headcount`,
  `contains`, `slice`, `repeat` and `reverse`. Negative indices and clamped
  slice endpoints match Python-style behavior.
- Whole lists support indexing/assignment, comparisons, `push`, `append`,
  `set_value`, `range`, `sum`, `contains`, `headcount`, `slice`,
  `reverse` and `sort`.
- Floating-point arithmetic, mixed whole/party arithmetic, unary negation
  and finite-result checks. Division returns `party`, with zero checks.
- Typed function parameters and mandatory return annotations; local variable
  types are inferred or explicitly annotated. Assignments keep their type.
- Lexical block scopes, conditions, loops, recursion and direct ritual calls.
  Functions cannot capture top-level variables or declare nested rituals.
- Checked addition, subtraction, multiplication, negation and modulo. Traps
  exit with an error instead of triggering C signed overflow or undefined
  modulo behavior. Negative modulo follows the interpreter.
- Boolean short circuit, typed equality/comparisons and left-to-right call
  argument evaluation.
- Output of all five supported types, including UTF-8 text with embedded NUL.
- Optimized builds via the host compiler (`-O3`); C source emission for
  auditing. Native output uses an atomic replacement after a successful build.

Native mode is intentionally stricter than the dynamic language: the VM has
arbitrary-precision integers, truthiness and heterogeneous lists. Native
`whole` is bounded and conditions require booleans. A `party` annotation
converts whole values to double; mixed whole/party arithmetic may round large
integers, and mixed-type comparisons are rejected. Floating output uses a
short round-trip spelling that can differ from Python's in edge cases.
Top-level ritual signatures are resolved ahead of time. Unsupported syntax
is rejected rather than delegated to Python or silently translated.

### Memory model

Captions and integer lists are reference-counted. The compiler inserts
retains when creating aliases and releases when lifetimes end. Ritual calls
retain their managed parameters and transfer a retained return value to the
caller. Reassignments retain the new value before releasing the old one.
No nested heap references are permitted, so cycles cannot be constructed.
This is automatic lifetime management, **not** Rust's static ownership and
borrow checker. Native programs are not sandboxes.

Use `--verify-heap` on native compile or project build to enable allocation
accounting: it traps if any managed native allocations remain on normal exit.
For additional debugging on supported compilers:

```sh
memingo compile examples/native/collections.mgo --native --verify-heap \
  --cc 'cc -fsanitize=address,undefined -fno-omit-frame-pointer' -o collections
./collections
```

This checks managed allocations and does not prove absence of all memory
errors. The test suite exercises Unicode, aliases, repeated reassignments,
early returns, recursive calls, out-of-bounds accesses and heap balance.

## Benchmarks / Comparación

`memingo benchmark` verifies the prime-count result (9592) and reports median
wall-clock runtime over separate processes. Compilation is excluded; process
startup is included. Both optimized native compilers use overflow checks.
Rust is included only when `rustc` is installed. `--vm` includes bytecode
with a raised, finite instruction budget for this benchmark only.
This is a small CPU workload, not a general performance ranking.

## Limitations / Límites

The Linux GCC path has been verified locally; other host targets require a
compatible toolchain and test coverage. Python is required for compilation.
Dynamic objects, heterogeneous and nested lists, modules/imports, full standard
library coverage, FFI, graphics, threads, static ownership/borrowing, custom
machine-code lowering, JIT and freestanding builds are not yet supported.
Native processes can exhaust CPU, heap or stack; the compiler is not a sandbox.
Do not use native mode as a drop-in replacement for the full bytecode runtime.
