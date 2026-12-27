"""Experimental stack bytecode engine for Memingo 1.0."""
from . import parser as p
from .interpreter import Interpreter, Environment, MemingoFunction, RuntimeErrorMemingo, ThrownError, ReturnSignal, check_type

class Compiler:
    def __init__(self):
        self.code = []

    def emit(self, op, arg=None):
        self.code.append((op, arg))
        return len(self.code)-1

    def patch(self, index):
        self.code[index] = (self.code[index][0], len(self.code))

    def expression(self, n):
        if isinstance(n, p.Literal): self.emit("CONST", n.value)
        elif isinstance(n, p.Variable): self.emit("LOAD", n.name)
        elif isinstance(n, p.ListExpression):
            for item in n.items: self.expression(item)
            self.emit("LIST", len(n.items))
        elif isinstance(n, p.MapExpression):
            for _, value in n.entries: self.expression(value)
            self.emit("MAP", [key for key, _ in n.entries])
        elif isinstance(n, p.Get):
            self.expression(n.target); self.expression(n.key); self.emit("GET")
        elif isinstance(n, p.Unary):
            self.expression(n.operand); self.emit("UNARY", n.operator)
        elif isinstance(n, p.Binary):
            self.expression(n.left)
            if n.operator in ("&&", "||"):
                jump = self.emit("AND" if n.operator == "&&" else "OR")
                self.expression(n.right); self.patch(jump)
            else:
                self.expression(n.right); self.emit("BINARY", n.operator)
        elif isinstance(n, p.Call):
            self.expression(n.callee)
            for arg in n.arguments: self.expression(arg)
            self.emit("CALL", len(n.arguments))
        else: raise RuntimeErrorMemingo("Unsupported expression: " + type(n).__name__)

    def block(self, statements):
        self.emit("ENTER")
        for n in statements: self.statement(n)
        self.emit("EXIT")

    def statement(self, n):
        if isinstance(n, p.Export): self.statement(n.declaration)
        elif isinstance(n, (p.Let, p.Assign)):
            self.expression(n.value)
            if isinstance(n,p.Let) and n.annotation:
                self.emit("DEFINE_TYPED", [n.name,n.annotation])
            else: self.emit("DEFINE" if isinstance(n,p.Let) else "STORE", n.name)
        elif isinstance(n, p.Say):
            self.expression(n.value); self.emit("PRINT")
        elif isinstance(n, p.Return):
            self.expression(n.value); self.emit("RETURN")
        elif isinstance(n, p.If):
            self.expression(n.condition); skip = self.emit("FALSE")
            self.block(n.then_branch); end = self.emit("JUMP"); self.patch(skip)
            self.block(n.else_branch); self.patch(end)
        elif isinstance(n, p.While):
            start = len(self.code)
            self.expression(n.condition); end = self.emit("FALSE")
            self.block(n.body); self.emit("JUMP", start); self.patch(end)
        elif isinstance(n, p.Function):
            child = Compiler()
            for stmt in n.body: child.statement(stmt)
            child.emit("CONST"); child.emit("RETURN")
            self.emit("FUNCTION", (n, child.code))
        elif isinstance(n, p.Throw):
            self.expression(n.value); self.emit("THROW")
        elif isinstance(n, p.Attempt):
            self.emit("TRY", n)
        elif isinstance(n, (p.Borrow, p.Squad, p.Interface)): self.emit("IMPORT", n)
        elif isinstance(n, p.SetProperty):
            self.expression(n.target); self.expression(n.key); self.expression(n.value)
            self.emit("SET")
        else:
            self.expression(n); self.emit("POP")

def compile_source(source, optimized=False):
    compiler = Compiler()
    for stmt in p.parse(source).statements: compiler.statement(stmt)
    compiler.emit("CONST"); compiler.emit("RETURN")
    if optimized:
        from .optimizer import optimize
        return optimize(compiler.code)
    return compiler.code

class BytecodeFunction(MemingoFunction):
    def __init__(self, declaration, closure, code, vm):
        super().__init__(declaration, closure)
        self.code, self.vm = code, vm

    def call(self, interpreter, arguments):
        if len(arguments) != len(self.declaration.params):
            raise RuntimeErrorMemingo("Incorrect argument count for " + self.declaration.name)
        env = Environment(self.closure)
        for name, value in zip(self.declaration.params, arguments): env.define(name, value, (self.declaration.param_types or {}).get(name))
        return check_type(self.declaration.name, self.vm.execute(self.code, env), self.declaration.return_type)

class VM:
    def __init__(self, project_directory=".", max_steps=1000000, program_arguments=None):
        self.interpreter = Interpreter(project_directory, program_arguments=program_arguments)
        self.max_steps = max_steps
        self.steps = 0

    def run(self, source):
        self.steps = 0
        self.interpreter.output.clear()
        self.execute(compile_source(source), self.interpreter.global_environment)
        return list(self.interpreter.output)

    def execute(self, code, env):
        stack, ip = [], 0
        host = self.interpreter
        def take(count):
            if not count: return []
            result = stack[-count:]
            del stack[-count:]
            return result
        while ip < len(code):
            self.steps += 1
            if self.steps > self.max_steps: raise RuntimeErrorMemingo("Bytecode instruction limit exceeded")
            op, arg = code[ip]; ip += 1
            if op == "NOP": continue
            elif op == "CONST": stack.append(arg)
            elif op == "LOAD": stack.append(env.get(arg))
            elif op == "DEFINE": env.define(arg, stack.pop())
            elif op == "DEFINE_TYPED": env.define(arg[0], stack.pop(), arg[1])
            elif op == "STORE": env.assign(arg, stack.pop())
            elif op == "POP": stack.pop()
            elif op == "PRINT": host.output.append(host._display(stack.pop()))
            elif op == "LIST": stack.append(take(arg))
            elif op == "MAP": stack.append(dict(zip(arg, take(len(arg)))))
            elif op == "GET":
                key, target = stack.pop(), stack.pop()
                try: stack.append(target[key])
                except (KeyError, IndexError, TypeError) as exc: raise RuntimeErrorMemingo("Invalid property access") from exc
            elif op == "SET":
                value, key, target = stack.pop(), stack.pop(), stack.pop()
                if not isinstance(target, (dict, list)):
                    raise RuntimeErrorMemingo("Property assignment requires an object or list")
                try: target[key] = value
                except (TypeError, IndexError, KeyError) as exc:
                    raise RuntimeErrorMemingo("Invalid property assignment") from exc
            elif op == "UNARY":
                value = stack.pop()
                if arg == "!": stack.append(not bool(value))
                elif isinstance(value, (int,float)): stack.append(-value)
                else: raise RuntimeErrorMemingo("Unary '-' requires a number")
            elif op == "BINARY":
                right, left = stack.pop(), stack.pop()
                stack.append(host._binary(arg,left,right))
            elif op == "AND":
                if not stack.pop(): stack.append(False); ip = arg
            elif op == "OR":
                if stack[-1]: ip = arg
                else: stack.pop()
            elif op == "FALSE":
                if not stack.pop(): ip = arg
            elif op == "JUMP": ip = arg
            elif op == "ENTER": env = Environment(env)
            elif op == "EXIT": env = env.parent
            elif op == "FUNCTION":
                declaration, body = arg
                env.define(declaration.name, BytecodeFunction(declaration,env,body,self))
            elif op == "CALL":
                args = take(arg); fn = stack.pop()
                if isinstance(fn, MemingoFunction): stack.append(fn.call(host,args))
                elif callable(fn):
                    try: stack.append(fn(*args))
                    except RuntimeErrorMemingo: raise
                    except Exception as exc: raise RuntimeErrorMemingo(str(exc)) from exc
                else: raise RuntimeErrorMemingo("Attempted to call a non-function value")
            elif op == "THROW": raise ThrownError(stack.pop())
            elif op in ("IMPORT", "TRY"):
                previous = getattr(host, "environment", host.global_environment)
                try:
                    host.environment = env
                    host.execute(arg)
                except ReturnSignal as signal:
                    return signal.value
                finally: host.environment = previous
            elif op == "RETURN": return stack.pop()
            else: raise RuntimeErrorMemingo("Unknown opcode: " + op)

def main():
    import argparse
    from pathlib import Path
    cli = argparse.ArgumentParser(description="Experimental Memingo bytecode runtime")
    cli.add_argument("source", type=Path)
    cli.add_argument("--disassemble", action="store_true")
    cli.add_argument("--max-steps", type=int, default=1000000)
    args = cli.parse_args()
    source = args.source.read_text(encoding="utf-8")
    if args.disassemble:
        for index, instruction in enumerate(compile_source(source)): print(index, *instruction)
    else:
        for line in VM(args.source.resolve().parent,args.max_steps).run(source): print(line)

if __name__ == "__main__":
    main()

