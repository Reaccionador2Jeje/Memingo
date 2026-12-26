"""Serialize only known Memingo syntax nodes; never import arbitrary classes."""
from dataclasses import fields
from . import parser as p

_NAMES = ("Borrow","Export","Let","Assign","SetProperty","Attempt","Throw",
          "Interface","Squad","Say","Return","If","While","Function","Literal",
          "Variable","ListExpression","MapExpression","Get","Binary","Unary","Call")
_TYPES = {name:getattr(p,name) for name in _NAMES}

def encode_node(value, depth=0):
    if depth > 64: raise ValueError("AST nesting limit")
    if value is None or type(value) in (str,int,float,bool): return value
    if isinstance(value,(list,tuple)):
        return [encode_node(v,depth+1) for v in value]
    if isinstance(value,dict):
        if any(not isinstance(k,str) for k in value): raise ValueError("Invalid AST mapping")
        return {"mapping":{k:encode_node(v,depth+1) for k,v in value.items()}}
    name = type(value).__name__
    if _TYPES.get(name) is not type(value): raise ValueError("Unsupported AST node")
    return {"node":name,"fields":{f.name:encode_node(getattr(value,f.name),depth+1) for f in fields(value)}}

def decode_node(value, depth=0):
    if depth > 64: raise ValueError("AST nesting limit")
    if value is None or type(value) in (str,int,float,bool): return value
    if isinstance(value,list): return [decode_node(v,depth+1) for v in value]
    if not isinstance(value,dict): raise ValueError("Invalid AST value")
    if set(value)=={"mapping"} and isinstance(value["mapping"],dict):
        return {k:decode_node(v,depth+1) for k,v in value["mapping"].items()}
    if set(value)!={"node","fields"} or not isinstance(value["node"],str):
        raise ValueError("Invalid AST record")
    cls = _TYPES.get(value["node"])
    data = value["fields"]
    if cls is None or not isinstance(data,dict) or set(data)!={f.name for f in fields(cls)}:
        raise ValueError("Invalid AST schema")
    return cls(**{k:decode_node(v,depth+1) for k,v in data.items()})
