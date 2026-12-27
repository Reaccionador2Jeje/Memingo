"""CLI adapter for packages exposing Memingo rituals and values.

The package is parsed, not converted into Python or evaluated as generated
source. Arguments are passed directly as Memingo values.
"""
import json
import sys
from pathlib import Path

from .interpreter import Interpreter, MemingoFunction, RuntimeErrorMemingo
from .lexer import LexerError
from .parser import Export, Function, Let, ParseError, parse


def _exports(program):
    explicit = [node.declaration for node in program.statements if isinstance(node, Export)]
    declarations = explicit or program.statements
    return {node.name: node for node in declarations if isinstance(node, (Function, Let))}


def _argument(value):
    try:
        return json.loads(value, parse_constant=lambda value: _invalid_constant(value))
    except ValueError:
        return value


def _invalid_constant(value):
    raise ValueError("Non-finite JSON number")


def _arguments(values):
    result = []
    i = 0
    while i < len(values):
        token = values[i]
        if token == "--text":
            i += 1
            if i == len(values):
                raise ValueError("--text requires a value")
            result.append(values[i])
        else:
            result.append(_argument(token))
        i += 1
    return result


def _signature(command, ritual):
    annotations = ritual.param_types or {}
    arguments = " ".join(f"<{name}:{annotations[name]}>" if name in annotations else f"<{name}>" for name in ritual.params)
    return f"{command} {ritual.name}" + (" " + arguments if arguments else "")


def show_help(command, exports):
    print(f"Usage: {command} <ritual> [arguments...]")
    print(f"       {command} --list | --help | --run")
    print("Arguments: JSON numbers, booleans, arrays and objects, or ordinary text.")
    print('Use --text VALUE or a JSON quoted string to force text.')
    print("Available rituals:")
    for name, node in sorted(exports.items()):
        if isinstance(node, Function):
            print("  " + _signature(command, node))
        else:
            print(f"  {command} --get {name}")
    if not exports:
        print(f"  (No exported rituals or values; use {command} --run to execute the entry.)")


def run_package_cli(path, command, argv=None):
    args = list(argv or [])
    try:
        entry = Path(path).resolve()
        if not entry.is_file() or entry.suffix.lower() != ".mgo":
            raise ValueError("Package entry is missing; reinstall the package")
        program = parse(entry.read_text(encoding="utf-8"))
        exports = _exports(program)
        if not args or args in (["--help"], ["-h"], ["--list"]):
            show_help(command, exports)
            return 0
        operation, rest = args[0], args[1:]
        if operation in exports and rest in (["--help"], ["-h"]) and isinstance(exports[operation], Function):
            print("Usage: " + _signature(command, exports[operation]))
            return 0
        if operation == "--get":
            if len(rest) != 1 or not isinstance(exports.get(rest[0]), Let):
                raise ValueError("Pass the name of an exported value to --get")
        elif operation != "--run":
            if not isinstance(exports.get(operation), Function):
                raise ValueError(f"Unknown ritual '{operation}'. Run '{command} --help'.")
        if operation not in {"--run", "--get"}:
            values = _arguments(rest)
            if len(values) != len(exports[operation].params):
                raise ValueError("Usage: " + _signature(command, exports[operation]))
        # Code and module lookup stay in the installed package; ordinary file
        # operations are scoped to the user's current working directory.
        interpreter = Interpreter(project_directory=entry.parent,
                                  program_arguments=rest, file_directory=Path.cwd())
        if operation != "--run":
            interpreter._loading_packages.add(str(entry))
        try:
            interpreter.run(program)
        finally:
            interpreter._loading_packages.discard(str(entry))
        result = None
        display_result = False
        if operation == "--get":
            result = interpreter.global_environment.get(rest[0])
            display_result = True
        elif operation != "--run":
            ritual = interpreter.global_environment.get(operation)
            if not isinstance(ritual, MemingoFunction):
                raise ValueError(f"'{operation}' is not an executable ritual")
            result = ritual.call(interpreter, values)
            display_result = result is not None or not interpreter.output
        for line in interpreter.output:
            print(line)
        if display_result:
            print(interpreter._display(result))
        return 0
    except (OSError, ValueError, ParseError, LexerError, RuntimeErrorMemingo, TypeError, RecursionError) as exc:
        print(f"{command}: {exc}", file=sys.stderr)
        return 1
