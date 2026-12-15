# Memingo 0.5 — Semantic analysis

Memingo 0.5 adds a static semantic pass between parsing and project validation.

## CLI

```sh
memingo check
memingo check src/
memingo check src/main.mgo
memingo check --syntax-only src/
```

The default check performs both parsing and semantic analysis. Use `--syntax-only` when a tool only needs grammar validation.

## Diagnostics

Diagnostics use stable identifiers:

| Code | Meaning |
|---|---|
| MGO1001 | Duplicate declaration in the same scope |
| MGO1002 | Declaration shadows a built-in |
| MGO1003 | Assignment to an undeclared name |
| MGO1004 | Duplicate ritual parameter |
| MGO1005 | `drop` outside a ritual |
| MGO1006 | Unresolved name |
| MGO1007 | Incorrect argument count for a known ritual |
| MGO1008 | Access to a name that a module does not export |

A diagnostic includes severity, message, line, column, and code.

## Scope model

- The program has a global scope containing Memingo built-ins.
- Rituals create lexical scopes and can read names from enclosing scopes.
- `when` and `grind` bodies create child block scopes.
- Declarations may shadow names from outer user scopes, but not built-in names.
- Assignments must resolve to an existing visible declaration.

## Deliberate limitations

This is a semantic-analysis pass, not a static type system. It does not infer value types, prove all control-flow paths, or resolve dynamic callables. For installed packages declared through `borrow`, `memingo check` reads top-level exported `vibe` values and `ritual` declarations from package entry files, including transitive borrows. Imported ritual arity is checked. Built-in call signatures and dynamically selected callables remain runtime-validated. Missing or unreadable package contents are left to the runtime package checks.

## Modules

A dependency can be imported into the current scope for backward compatibility:

```mgo
borrow "mathkit"
spill add(2, 3)
```

Use an alias to keep its names inside a namespace:

```mgo
borrow "mathkit" as math
spill math.add(2, 3)
```

Packages can expose a deliberate public API with `export`:

```mgo
vibe internal_value = 42
ritual helper() { drop internal_value }
export ritual answer() { drop helper() }
```

When a package contains at least one explicit export, only its exported top-level declarations are visible to importing programs. Unmarked declarations remain private but can still be used internally by exported rituals. Packages without `export` keep the legacy behavior and expose their top-level declarations.

Namespace aliases are checked for exported member names and known ritual arity. Existing unaliased imports retain their compatibility behavior. Imported modules execute in their own module environment with built-ins available, not caller-local variables. The loader rejects circular imports and package-directory or entry-point paths that resolve outside the installed package store.

The interpreter remains the source of truth for execution. The semantic checker does not execute code or change runtime behavior.