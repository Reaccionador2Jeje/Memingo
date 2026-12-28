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

- Signed 64-bit `whole` values and `based`/`cringe` booleans.
- Typed function parameters and mandatory return annotations; local variable
  types are inferred or explicitly annotated. Assignments keep their type.
- Lexical block scopes, conditions, loops, recursion and direct ritual calls.
  Functions cannot capture top-level variables or declare nested rituals.
- Checked addition, subtraction, multiplication, negation and modulo. Traps
  exit with an error instead of triggering C signed overflow or undefined
  modulo behavior. Negative modulo follows the interpreter.
- Boolean short circuit, typed equality/comparisons and left-to-right call
  argument evaluation.
- Output of integers, booleans and UTF-8 text literals, including embedded NUL.
- Optimized builds via the host compiler (`-O3`); C source emission for
  auditing. Native output uses an atomic replacement after a successful build.

Native mode is intentionally stricter than the dynamic language: the VM has
arbitrary-precision integers, truthiness and mixed-type operations. Native
`whole` is bounded and uses a boolean condition, and cannot do floating-point
division. Top-level ritual signatures are resolved ahead of time. Unsupported
syntax is rejected rather than delegated to Python or silently translated.

## Benchmarks / Comparación

`memingo benchmark` verifies the prime-count result (9592) and reports median
wall-clock runtime over separate processes. Compilation is excluded; process
startup is included. Both optimized native compilers use overflow checks.
Rust is included only when `rustc` is installed. `--vm` includes bytecode
with a raised, finite instruction budget for this benchmark only.
This is a small CPU workload, not a general performance ranking.

## Limitations / Límites

Only the Linux GCC path has been verified locally; other host targets require
a compatible toolchain and test coverage. This backend is not yet a standalone
compiler written in Memingo; Python is required for compilation. Dynamic
objects, lists, modules/imports, strings as variables, floating-point arithmetic,
FFI, graphics, threads, ownership/borrowing, custom machine-code lowering,
JIT and freestanding builds are out of scope for this first iteration. Native
processes can still exhaust CPU or stack resources; the compiler is not a sandbox.
Do not use native mode as a drop-in replacement for the full bytecode runtime.
