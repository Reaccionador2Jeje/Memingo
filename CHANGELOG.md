# Changelog

All notable changes to Memingo are documented here.

## [0.5.0] - Unreleased

### Added
- First standalone semantic-analysis pass, separate from the runtime interpreter.
- `memingo check` now validates syntax and statically checks names, declarations, assignments, ritual return placement, and known user-defined function arity.
- `memingo check --syntax-only` preserves parser-only validation for workflows that intentionally defer semantic checks.
- Stable diagnostic identifiers (`MGO1001`–`MGO1008`) with source line and column fields.
- Expression nodes now retain their starting source location for more precise diagnostics.
- `memingo check` resolves installed `borrow` package exports, including transitive module borrows, and validates imported ritual arity.
- Regression coverage for direct and transitive borrowed-module symbol resolution.
- `borrow "package" as alias` for namespace-based imports.
- Explicit `export vibe` and `export ritual` declarations to define a package's public API.
- Namespace member validation and imported ritual arity diagnostics (`MGO1008` for private or missing exports).
- Runtime tests for namespace isolation and private module declarations.
- Imported modules now run without access to caller-local variables.
- Circular imports and package-store symlink escapes are rejected.
- `export` declarations are restricted to module top level.
- Regression tests for valid programs, unresolved names, duplicate declarations, scope, assignments, return placement, and ritual arity.

### Changed
- Python package and runtime version metadata now identify Memingo as 0.5.0.
- The AST interpreter remains the execution engine; this release does not claim bytecode or native compilation.

### Compatibility
- Existing dynamic execution behavior is unchanged. Semantic analysis runs when using `memingo check`, not when executing a program.
- The semantic checker resolves installed package exports declared through `borrow`; missing packages and dynamic module behavior remain runtime-validated.

### Validation
- CI is responsible for confirming the full cross-platform test suite before this version is tagged or published.