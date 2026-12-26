"""Deterministic resolver for registry metadata, without network side effects."""
import re

def version(value):
    if not isinstance(value,str) or not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)",value):
        raise ValueError("Expected stable semantic version: "+str(value))
    return tuple(map(int,value.split(".")))

def matches(value, constraint):
    v = version(value)
    for part in constraint.split(","):
        part = part.strip()
        if part == "*": continue
        m = re.fullmatch(r"(\^|~|>=|<=|>|<|=)?\s*(\d+\.\d+\.\d+)",part)
        if not m: raise ValueError("Invalid version constraint: "+part)
        op, raw = m.groups()
        target = version(raw)
        if op == "^":
            a,b,c = target
            upper = (a+1,0,0) if a else ((0,b+1,0) if b else (0,0,c+1))
            ok = target <= v < upper
        elif op == "~": ok = target <= v < (target[0],target[1]+1,0)
        elif op == ">=": ok = v >= target
        elif op == "<=": ok = v <= target
        elif op == ">": ok = v > target
        elif op == "<": ok = v < target
        else: ok = v == target
        if not ok: return False
    return True

def validate_name(name):
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}",name):
        raise ValueError("Invalid package name: "+str(name))
    return name

def resolve(requirements, catalog, max_steps=10000):
    """Catalog maps names to version -> metadata containing dependencies."""
    steps = 0
    def search(selected, constraints):
        nonlocal steps
        steps += 1
        if steps > max_steps: raise ValueError("Dependency resolution budget exceeded")
        for name, chosen in selected.items():
            if not all(matches(chosen,c) for c in constraints[name]): return None
        pending = sorted(set(constraints)-set(selected))
        if not pending: return selected
        name = pending[0]
        validate_name(name)
        for candidate in sorted(catalog.get(name,{}),key=version,reverse=True):
            if not all(matches(candidate,c) for c in constraints[name]): continue
            updated = {n:list(c) for n,c in constraints.items()}
            for dep, constraint in catalog[name][candidate].get("dependencies",{}).items():
                validate_name(dep)
                updated.setdefault(dep,[]).append(constraint)
            if len(updated)>128: raise ValueError("Dependency graph exceeds 128 packages")
            result = search(dict(selected,**{name:candidate}),updated)
            if result is not None: return result
        return None
    if len(requirements)>128: raise ValueError("Too many dependencies")
    result = search({}, {validate_name(n):[c] for n,c in requirements.items()})
    if result is None: raise ValueError("No compatible dependency graph")
    return {name:{"version":v, **{k:val for k,val in catalog[name][v].items() if k in ("dependencies","sha256","url")}} for name,v in sorted(result.items())}
