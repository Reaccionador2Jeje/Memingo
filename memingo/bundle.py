"""Portable JSON bytecode bundles, with structural validation."""
import json
from pathlib import Path
from . import parser as p
from .bytecode import compile_source, VM
from .ast_codec import encode_node, decode_node

VERSION = 1
NO_ARG = {"NOP","POP","PRINT","GET","SET","THROW","ENTER","EXIT","RETURN"}
JUMPS = {"AND","OR","FALSE","JUMP"}
NAMES = {"LOAD","DEFINE","STORE"}
COUNTS = {"LIST","CALL"}
MAX_BYTES = 8 * 1024 * 1024

def encode(code):
    result = []
    for op, arg in code:
        if op == "FUNCTION":
            node, body = arg
            arg = {"name":node.name,"params":node.params,"types":node.param_types or {},"return":node.return_type,"code":encode(body)}
        elif op in ("IMPORT", "TRY"):
            arg = encode_node(arg)
        result.append([op,arg])
    return result

def decode(code, depth=0):
    if depth > 64 or not isinstance(code,list) or not code or len(code)>100000:
        raise ValueError("Invalid code block")
    result = []
    for instruction in code:
        if not isinstance(instruction,list) or len(instruction)!=2:
            raise ValueError("Invalid instruction")
        op,arg = instruction
        if not isinstance(op,str): raise ValueError("Invalid opcode")
        if op in NO_ARG:
            valid = arg is None
        elif op in JUMPS:
            valid = type(arg) is int and 0 <= arg < len(code)
        elif op == "DEFINE_TYPED":
            valid = isinstance(arg,list) and len(arg)==2 and isinstance(arg[0],str) and arg[0].isidentifier() and arg[1] in ("whole","party","caption","based","ghost","list","object","any")
        elif op in NAMES:
            valid = isinstance(arg,str) and arg.isidentifier()
        elif op in COUNTS:
            valid = type(arg) is int and 0 <= arg <= 100000
        elif op == "CONST":
            valid = arg is None or type(arg) in (str,int,float,bool)
        elif op == "MAP":
            valid = isinstance(arg,list) and all(isinstance(x,str) for x in arg)
        elif op == "UNARY":
            valid = arg in ("!","-")
        elif op == "BINARY":
            valid = arg in ("+","-","*","/","%","==","!=","<",">","<=",">=")
        elif op in ("IMPORT", "TRY"):
            arg = decode_node(arg)
            valid = isinstance(arg, p.Attempt) if op == "TRY" else isinstance(arg, (p.Borrow,p.Squad,p.Interface))
        elif op == "FUNCTION":
            valid = isinstance(arg,dict) and isinstance(arg.get("name"),str) and arg["name"].isidentifier() and isinstance(arg.get("params"),list) and all(isinstance(x,str) and x.isidentifier() for x in arg["params"])
            if valid:
                types = arg.get("types", {})
                ret = arg.get("return")
                allowed = ("whole","party","caption","based","ghost","list","object","any")
                if not isinstance(types,dict) or any(k not in arg["params"] or v not in allowed for k,v in types.items()) or (ret is not None and ret not in allowed):
                    raise ValueError("Invalid function type annotations")
                arg = (p.Function(arg["name"],arg["params"],[],types,ret),decode(arg.get("code"),depth+1))
        else:
            valid = False
        if not valid: raise ValueError("Invalid operand for "+op)
        result.append((op,arg))
    if result[-1][0] != "RETURN": raise ValueError("Missing terminal return")
    return result

def build(source, destination, optimized=False):
    code = encode(compile_source(source, optimized=optimized))
    decode(code)
    data = json.dumps({"format":"memingo-bytecode","version":VERSION,"code":code},ensure_ascii=False,allow_nan=False).encode("utf-8")
    if len(data)>MAX_BYTES: raise ValueError("Bundle too large")
    Path(destination).write_bytes(data)

def load(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES: raise ValueError("Bundle too large")
    obj = json.loads(data)
    if not isinstance(obj,dict) or obj.get("format")!="memingo-bytecode" or obj.get("version")!=VERSION:
        raise ValueError("Unsupported bundle format")
    return decode(obj.get("code"))

def run(path,max_steps=1000000,project_directory=None,program_arguments=None):
    vm = VM(project_directory or Path(path).resolve().parent,max_steps,program_arguments)
    vm.execute(load(path),vm.interpreter.global_environment)
    return list(vm.interpreter.output)

def main():
    import argparse
    cli=argparse.ArgumentParser(description="Memingo portable bytecode tools (experimental)")
    sub=cli.add_subparsers(dest="command",required=True)
    compiler=sub.add_parser("build")
    compiler.add_argument("source",type=Path)
    compiler.add_argument("--optimize",action="store_true")
    compiler.add_argument("-o","--output",type=Path,required=True)
    runner=sub.add_parser("run")
    runner.add_argument("bundle",type=Path)
    runner.add_argument("--max-steps",type=int,default=1000000)
    args=cli.parse_args()
    if args.command=="build":
        build(args.source.read_text(encoding="utf-8"),args.output,args.optimize)
    else:
        for line in run(args.bundle,args.max_steps): print(line)

if __name__=="__main__":
    main()

