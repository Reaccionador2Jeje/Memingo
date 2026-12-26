"""Conservative optimizer preserving instruction addresses."""
import operator

_OPERATORS = {"+": operator.add, "-": operator.sub, "*": operator.mul,
              "==": operator.eq, "!=": operator.ne, "<": operator.lt,
              ">": operator.gt, "<=": operator.le, ">=": operator.ge}

def optimize(code):
    result = list(code)
    targets = {arg for op,arg in code if op in ("JUMP","FALSE","AND","OR")}
    for i,(op,arg) in enumerate(result):
        if op == "FUNCTION":
            node,body = arg
            result[i] = (op,(node,optimize(body)))
    for i in range(len(result)-2):
        a,b,c = result[i:i+3]
        if a[0] != "CONST" or b[0] != "CONST" or c[0] != "BINARY":
            continue
        if i+1 in targets or i+2 in targets or c[1] not in _OPERATORS:
            continue
        if type(a[1]) is not int or type(b[1]) is not int:
            continue
        if max(a[1].bit_length(),b[1].bit_length()) > 256:
            continue
        value = _OPERATORS[c[1]](a[1],b[1])
        result[i:i+3] = [("CONST",value),("NOP",None),("NOP",None)]
    return result
