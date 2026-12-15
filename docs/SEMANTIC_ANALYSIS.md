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

A diagnostic includes severity, message, line, column, and code.

## Scope model

- The program has a global scope containing Memingo built-ins.
- Rituals create lexical scopes and can read names from enclosing scopes.
- `when` and `grind` bodies create child block scopes.
- Declarations may shadow names from outer user scopes, but not built-in names.
- Assignments must resolve to an existing visible declaration.

## Deliberate limitations

This is a semantic-analysis pass, not a static type system. It does not infer value types, prove all control-flow paths, or resolve dynamic callables. For installed packages declared through `borrow`, `memingo check` reads top-level exported `vibe` values and `ritual` declarations from package entry files, including transitive borrows. Imported ritual arity is checked. Built-in call signatures and dynamically selected callables remain runtime-validated. Missing or unreadable package contents are left to the runtime package checks.

The interpreter remains the source of truth for execution. The semantic checker does not execute code or change runtime behavior.