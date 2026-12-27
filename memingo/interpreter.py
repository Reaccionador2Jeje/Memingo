import json
import math
import os
import random
import re
import time
import threading
import urllib.request
import uuid
from pathlib import Path

from .server import MAX_UPLOAD_FILE_SIZE, MemingoApp, Response, serve_app
from .parser import (
    Assign, Binary, Borrow, Call, Export, Function, Get, If, Let, ListExpression,
    Literal, MapExpression, Program, Return, Say, Unary, Variable, While, parse,
)
from . import ai as memingo_ai


class RuntimeErrorMemingo(Exception):
    pass


class ThrownError(RuntimeErrorMemingo):
    def __init__(self, value):
        self.value = value
        super().__init__(str(value))


class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value


_MISSING = object()


def check_type(name, value, annotation):
    checks = {"whole": lambda v: type(v) is int,
              "party": lambda v: type(v) in (int, float),
              "caption": lambda v: isinstance(v, str),
              "based": lambda v: type(v) is bool,
              "ghost": lambda v: v is None,
              "list": lambda v: isinstance(v, list),
              "object": lambda v: isinstance(v, dict),
              "any": lambda v: True}
    if annotation is not None and not checks[annotation](value):
        raise RuntimeErrorMemingo(f"'{name}' expects {annotation}, got {type(value).__name__}")
    return value


class Environment:
    def __init__(self, parent=None):
        self.values = {}
        self.annotations = {}
        self.parent = parent

    def define(self, name, value, annotation=None):
        self.values[name] = check_type(name, value, annotation)
        self.annotations[name] = annotation

    def get(self, name):
        if name in self.values:
            return self.values[name]
        if self.parent is not None:
            return self.parent.get(name)
        raise RuntimeErrorMemingo(f"Undefined variable '{name}'")

    def assign(self, name, value):
        if name in self.values:
            self.values[name] = check_type(name, value, self.annotations.get(name))
            return
        if self.parent is not None:
            self.parent.assign(name, value)
            return
        raise RuntimeErrorMemingo(f"Undefined variable '{name}'")


class MemingoFunction:
    def __init__(self, declaration, closure):
        self.declaration = declaration
        self.closure = closure

    def call(self, interpreter, arguments):
        if len(arguments) != len(self.declaration.params):
            raise RuntimeErrorMemingo(
                f"Function '{self.declaration.name}' expects {len(self.declaration.params)} arguments, got {len(arguments)}"
            )
        environment = Environment(self.closure)
        for name, value in zip(self.declaration.params, arguments):
            environment.define(name, value, (self.declaration.param_types or {}).get(name))
        try:
            interpreter.execute_block(self.declaration.body, environment)
        except ReturnSignal as signal:
            return check_type(self.declaration.name, signal.value, self.declaration.return_type)
        return check_type(self.declaration.name, None, self.declaration.return_type)


class MemingoInterface:
    def __init__(self, node):
        self.node = node


def method_signature(method):
    return (tuple((method.param_types or {}).get(p) for p in method.params), method.return_type)


class MemingoClass:
    def __init__(self, node, closure, parent, interpreter):
        self.node, self.closure, self.parent, self.interpreter = node, closure, parent, interpreter

    def methods(self):
        result = self.parent.methods() if self.parent is not None else {}
        for member in self.node.members:
            if isinstance(member, Function):
                result[member.name] = member
            else:
                result.pop(member.name, None)
        return result

    def validate_contracts(self):
        methods = self.methods()
        contracts = list(self.parent.contracts) if self.parent is not None else []
        for name in self.node.contracts or []:
            contract = self.closure.get(name)
            if not isinstance(contract, MemingoInterface):
                raise RuntimeErrorMemingo(name + " is not an interface")
            contracts.append(contract)
        for contract in contracts:
            for required in contract.node.methods:
                actual = methods.get(required.name)
                if actual is None or method_signature(actual) != method_signature(required):
                    raise RuntimeErrorMemingo(f"Class {self.node.name} does not implement {contract.node.name}.{required.name}")
        self.contracts = contracts

    def populate(self, instance):
        if self.parent is not None:
            self.parent.populate(instance)
        env = Environment(self.closure)
        env.define("self", instance)
        previous = self.interpreter.environment
        self.interpreter.environment = env
        try:
            for member in self.node.members:
                if isinstance(member, Function):
                    instance[member.name] = MemingoFunction(member, env)
            for member in self.node.members:
                if isinstance(member, Let):
                    instance[member.name] = self.interpreter.evaluate(member.value)
        finally:
            self.interpreter.environment = previous

    def __call__(self, *args):
        instance = {}
        self.populate(instance)
        constructor = instance.get("init")
        if isinstance(constructor, MemingoFunction):
            constructor.call(self.interpreter, list(args))
        elif args:
            raise RuntimeErrorMemingo("Class has no constructor accepting arguments")
        return instance


class Interpreter:
    def __init__(self, project_directory=".", program_arguments=None, file_directory=None):
        self.project_directory = Path(project_directory).resolve()
        self.file_directory = Path(file_directory).resolve() if file_directory is not None else self.project_directory
        self.output = []
        self.debug_trace = None
        self._loading_packages = set()
        env_path = self.project_directory / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                name, value = line.split("=", 1)
                os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))
        self.global_environment = Environment()
        self.global_environment.define("program_args", lambda: list(program_arguments or []))
        self.global_environment.define("program_is_entry", lambda: not self._loading_packages)
        self.global_environment.define("headcount", lambda value: len(value))
        self.global_environment.define("whatkind", self._whatkind)
        self.global_environment.define("json_parse", lambda text: json.loads(text))
        self.global_environment.define("json_stringify", lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":")))
        self.global_environment.define("env", lambda name, default=None: os.environ.get(name, default))
        self.global_environment.define("random", random.random)
        self.global_environment.define("ai", {
            "create": memingo_ai.create,
            "dataset": memingo_ai.dataset,
            "train": lambda model, data, options=None: model.train(data, options),
            "predict": lambda model, inputs: model.predict(inputs),
            "evaluate": lambda model, data: model.evaluate(data),
            "save": lambda model, path: model.save(path, self.project_directory),
            "load": lambda path: memingo_ai.load(path, self.project_directory),
        })
        self.global_environment.define("random_int", lambda low, high: random.randint(low, high))
        self.global_environment.define("shuffle", self._shuffle)
        self.global_environment.define("uuid", lambda: str(uuid.uuid4()))
        self.global_environment.define("range", self._range)
        self.global_environment.define("keys", lambda value: list(value.keys()) if isinstance(value, dict) else [])
        self.global_environment.define("values", self._values)
        self.global_environment.define("push", lambda items, value: items.append(value) or value if isinstance(items, list) else None)
        self.global_environment.define("append", lambda items, value: items.append(value) or len(items) if isinstance(items, list) else None)
        self.global_environment.define("set_value", lambda container, key, value: container.__setitem__(key, value) or value if isinstance(container, (dict, list)) else None)
        self.global_environment.define("delete_key", lambda container, key: container.pop(key, None) if isinstance(container, dict) else None)
        self.global_environment.define("upper", self._upper)
        self.global_environment.define("lower", self._lower)
        self.global_environment.define("trim", self._trim)
        self.global_environment.define("split", self._split)
        self.global_environment.define("join", self._join)
        self.global_environment.define("replace", self._replace)
        self.global_environment.define("contains", self._contains)
        self.global_environment.define("starts_with", self._starts_with)
        self.global_environment.define("ends_with", self._ends_with)
        self.global_environment.define("meme_case", self._meme_case)
        from . import memes as meme_library
        self.global_environment.define("meme", meme_library.meme_info)
        self.global_environment.define("classic", meme_library.meme_info)
        self.global_environment.define("meme_info", meme_library.meme_info)
        self.global_environment.define("meme_catalog", meme_library.meme_catalog)
        self.global_environment.define("meme_search", meme_library.meme_search)
        self.global_environment.define("meme_caption", meme_library.meme_caption)
        self.global_environment.define("meme_react", meme_library.meme_react)
        self.global_environment.define("slice", self._slice)
        self.global_environment.define("repeat", self._repeat)
        self.global_environment.define("lines", self._lines)
        self.global_environment.define("sort", self._sort)
        self.global_environment.define("reverse", self._reverse)
        self.global_environment.define("unique", self._unique)
        self.global_environment.define("sum", self._sum)
        self.global_environment.define("min", self._min)
        self.global_environment.define("max", self._max)
        self.global_environment.define("abs", self._abs)
        self.global_environment.define("floor", self._floor)
        self.global_environment.define("ceil", self._ceil)
        self.global_environment.define("round", self._round)
        self.global_environment.define("clamp", self._clamp)
        self.global_environment.define("parse_int", self._parse_int)
        self.global_environment.define("parse_float", self._parse_float)
        self.global_environment.define("map", self._map)
        self.global_environment.define("filter", self._filter)
        self.global_environment.define("reduce", self._reduce)
        self.global_environment.define("now", time.time)
        self.global_environment.define("sleep", self._sleep)
        self.global_environment.define("http_get", self._http_get)
        self.global_environment.define("http_post", self._http_post)
        self.global_environment.define("read_file", self._read_file)
        self.global_environment.define("write_file", self._write_file)
        self.global_environment.define("file_exists", self._file_exists)
        self.global_environment.define("list_files", self._list_files)
        self.global_environment.define("api", self._api_create)
        self.global_environment.define("api_route", self._api_route)
        self.global_environment.define("api_get", lambda app, path, handler: self._api_route(app, ("GET",), path, handler))
        self.global_environment.define("api_post", lambda app, path, handler: self._api_route(app, ("POST",), path, handler))
        self.global_environment.define("api_put", lambda app, path, handler: self._api_route(app, ("PUT",), path, handler))
        self.global_environment.define("api_patch", lambda app, path, handler: self._api_route(app, ("PATCH",), path, handler))
        self.global_environment.define("api_delete", lambda app, path, handler: self._api_route(app, ("DELETE",), path, handler))
        self.global_environment.define("api_use", self._api_use)
        self.global_environment.define("response_header", self._response_header)
        self.global_environment.define("response_status", self._response_status)
        self.global_environment.define("response_body", self._response_body)
        self.global_environment.define("request_json", self._request_json)
        self.global_environment.define("request_form", self._request_form)
        self.global_environment.define("request_files", self._request_files)
        self.global_environment.define("save_upload", self._save_upload)
        self.global_environment.define("response_json", self._response_json)
        self.global_environment.define("response_text", self._response_text)
        self.global_environment.define("response_html", self._response_html)
        self.global_environment.define("response_redirect", self._response_redirect)
        self.global_environment.define("response_error", self._response_error)
        self.global_environment.define("api_listen", self._api_listen)
        from .stdlib import namespaces
        for name, value in namespaces(self.project_directory).items():
            self.global_environment.define(name, value)
        from .gui import namespace as gui_namespace
        self.global_environment.define("gui", gui_namespace(lambda fn, args: fn.call(self, args) if isinstance(fn, MemingoFunction) else fn(*args), self.project_directory))
        self.builtin_environment = self.global_environment
        self.global_environment = Environment(self.builtin_environment)
        self.api_host = "127.0.0.1"
        self.api_port = 8000
        self.api_server_started = False
        self._api_execution_lock = threading.RLock()

    def run(self, program):
        try:
            return self.execute_block(program.statements, self.global_environment)
        except ReturnSignal as signal:
            return signal.value

    def execute_block(self, statements, environment):
        previous = getattr(self, "environment", None)
        self.environment = environment
        try:
            result = None
            for statement in statements:
                result = self.execute(statement)
            return result
        finally:
            self.environment = previous

    def execute(self, node):
        if self.debug_trace is not None:
            if len(self.debug_trace) >= 10000:
                raise RuntimeErrorMemingo("Debug trace limit reached (10,000 steps). Check for an endless loop.")
            self.debug_trace.append({
                "line": getattr(node, "line", None),
                "type": type(node).__name__,
                "variables": self._debug_variables(),
            })
        from .parser import Squad, SetProperty, Attempt, Throw, Interface
        if isinstance(node, Interface):
            self.environment.define(node.name, MemingoInterface(node))
            return None
        if isinstance(node, Throw):
            raise ThrownError(self.evaluate(node.value))
        if isinstance(node, Attempt):
            try:
                return self.execute_block(node.body, Environment(self.environment))
            except RuntimeErrorMemingo as error:
                scope = Environment(self.environment)
                scope.define(node.name, error.value if isinstance(error, ThrownError) else str(error))
                return self.execute_block(node.handler, scope)
        if isinstance(node, Squad):
            parent = self.evaluate(node.parent) if node.parent is not None else None
            if node.parent is not None and not isinstance(parent, MemingoClass):
                raise RuntimeErrorMemingo("Parent must be a class")
            cls = MemingoClass(node, self.environment, parent, self)
            cls.validate_contracts()
            self.environment.define(node.name, cls)
            return cls
        if isinstance(node, SetProperty):
            target, key = self.evaluate(node.target), self.evaluate(node.key)
            value = self.evaluate(node.value)
            if not isinstance(target, (dict, list)):
                raise RuntimeErrorMemingo("Property assignment requires an object or list")
            try:
                target[key] = value
            except (TypeError, IndexError, KeyError) as exc:
                raise RuntimeErrorMemingo("Invalid property assignment") from exc
            return value
        if isinstance(node, Export):
            if not isinstance(node.declaration, (Let, Function)):
                raise RuntimeErrorMemingo("export must wrap a top-level vibe or ritual declaration")
            return self.execute(node.declaration)
        if isinstance(node, Let):
            value = self.evaluate(node.value)
            self.environment.define(node.name, value, node.annotation)
            return value
        if isinstance(node, Assign):
            value = self.evaluate(node.value)
            self.environment.assign(node.name, value)
            return value
        if isinstance(node, Say):
            value = self.evaluate(node.value)
            text = self._display(value)
            self.output.append(text)
            return value
        if isinstance(node, Return):
            raise ReturnSignal(self.evaluate(node.value))
        if isinstance(node, Borrow):
            package_name = self.evaluate(node.package)
            if not isinstance(package_name, str):
                raise RuntimeErrorMemingo("borrow requires a package name")
            if package_name.startswith("./"):
                entry_path = (self.project_directory / package_name).resolve()
                if entry_path.suffix.lower() != ".mgo" or self.project_directory not in entry_path.parents:
                    raise RuntimeErrorMemingo(f"Unsafe local module path '{package_name}'")
                package_name = str(entry_path)
            else:
                if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", package_name):
                    raise RuntimeErrorMemingo(f"Invalid package name '{package_name}'")
                package_dir = self.project_directory / ".memingo" / "packages" / package_name
                lock_path = self.project_directory / "memingo.lock.json"
                lock = {}
                if lock_path.exists():
                    try:
                        lock = json.loads(lock_path.read_text(encoding="utf-8"))
                    except (json.JSONDecodeError, OSError, UnicodeError) as error:
                        raise RuntimeErrorMemingo(f"Could not read package lockfile: {error}") from error
                if not isinstance(lock, dict):
                    raise RuntimeErrorMemingo("Package lockfile is invalid")
                dependencies = lock.get("dependencies", {})
                if not isinstance(dependencies, dict):
                    raise RuntimeErrorMemingo("Package lockfile is invalid")
                record = dependencies.get(package_name)
                entry = record.get("entry", "main.mgo") if isinstance(record, dict) else "main.mgo"
                if not isinstance(entry, str) or not entry:
                    raise RuntimeErrorMemingo(f"Borrowed package '{package_name}' has an invalid entry point")
                packages_root = (self.project_directory / ".memingo" / "packages").resolve()
                package_root = package_dir.resolve()
                if package_root != packages_root and packages_root not in package_root.parents:
                    raise RuntimeErrorMemingo(f"Borrowed package '{package_name}' resolves outside the package store")
                entry_path = (package_dir / entry).resolve()
                if entry_path != package_root and package_root not in entry_path.parents:
                    raise RuntimeErrorMemingo(f"Borrowed package '{package_name}' has an unsafe entry point")
            if not entry_path.is_file():
                raise RuntimeErrorMemingo(f"Borrowed package '{package_name}' is not installed")
            if package_name in self._loading_packages:
                raise RuntimeErrorMemingo(f"Circular module import detected for '{package_name}'")
            if node.alias is not None:
                if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", node.alias):
                    raise RuntimeErrorMemingo(f"Invalid module alias '{node.alias}'")
                if node.alias in self.environment.values or node.alias in self.global_environment.values or node.alias in self.builtin_environment.values:
                    raise RuntimeErrorMemingo(f"Module alias '{node.alias}' is already declared or shadows a built-in")
            module_environment = Environment(self.builtin_environment)
            previous = self.environment
            self._loading_packages.add(package_name)
            try:
                try:
                    module_source = entry_path.read_text(encoding="utf-8")
                except UnicodeError as error:
                    raise RuntimeErrorMemingo(
                        f"Borrowed package '{package_name}' is not valid UTF-8"
                    ) from error
                module_program = parse(module_source)
                explicit_exports = {
                    statement.declaration.name
                    for statement in module_program.statements
                    if isinstance(statement, Export)
                }
                self.execute_block(module_program.statements, module_environment)
            finally:
                self.environment = previous
                self._loading_packages.discard(package_name)
            if explicit_exports:
                exported_values = {
                    name: module_environment.values[name]
                    for name in explicit_exports
                    if name in module_environment.values
                }
            else:
                exported_values = dict(module_environment.values)
            if node.alias is not None:
                self.environment.define(node.alias, exported_values)
            else:
                for name, value in exported_values.items():
                    self.environment.define(name, value)
            return None
        if isinstance(node, Function):
            function = MemingoFunction(node, self.environment)
            self.environment.define(node.name, function)
            return function
        if isinstance(node, If):
            if self.evaluate(node.condition):
                return self.execute_block(node.then_branch, Environment(self.environment))
            return self.execute_block(node.else_branch, Environment(self.environment)) if node.else_branch else None
        if isinstance(node, While):
            result = None
            iterations = 0
            while self.evaluate(node.condition):
                iterations += 1
                if self.debug_trace is not None and iterations > 10000:
                    raise RuntimeErrorMemingo("Debug loop limit reached (10,000 iterations). Check the loop condition.")
                result = self.execute_block(node.body, Environment(self.environment))
            return result
        return self.evaluate(node)

    def _debug_variables(self):
        visible = {}
        environment = getattr(self, "environment", self.global_environment)
        chain = []
        while environment is not None:
            chain.append(environment)
            environment = environment.parent
        for scope in reversed(chain):
            for name, value in scope.values.items():
                try:
                    rendered = self._display(value)
                except Exception:
                    rendered = f"<{type(value).__name__}>"
                if len(rendered) > 160:
                    rendered = rendered[:157] + "..."
                visible[name] = rendered
        return visible

    def evaluate(self, node):
        if isinstance(node, Literal):
            return node.value
        if isinstance(node, Variable):
            return self.environment.get(node.name)
        if isinstance(node, ListExpression):
            return [self.evaluate(item) for item in node.items]
        if isinstance(node, MapExpression):
            return {key: self.evaluate(value) for key, value in node.entries}
        if isinstance(node, Get):
            target = self.evaluate(node.target)
            key = self.evaluate(node.key)
            try:
                return target[key]
            except (KeyError, IndexError, TypeError):
                raise RuntimeErrorMemingo(f"Cannot access {key!r} on value")
        if isinstance(node, Unary):
            value = self.evaluate(node.operand)
            if node.operator == "!":
                return not bool(value)
            if node.operator == "-":
                if not isinstance(value, (int, float)):
                    raise RuntimeErrorMemingo("Unary '-' requires a number")
                return -value
        if isinstance(node, Binary):
            left = self.evaluate(node.left)
            if node.operator == "&&":
                return self.evaluate(node.right) if bool(left) else False
            if node.operator == "||":
                return left if bool(left) else self.evaluate(node.right)
            right = self.evaluate(node.right)
            return self._binary(node.operator, left, right)
        if isinstance(node, Call):
            callee = self.evaluate(node.callee)
            arguments = [self.evaluate(argument) for argument in node.arguments]
            if isinstance(callee, MemingoFunction):
                return callee.call(self, arguments)
            if callable(callee):
                try:
                    return callee(*arguments)
                except RuntimeErrorMemingo:
                    raise
                except Exception as exception:
                    name = node.callee.name if isinstance(node.callee, Variable) else getattr(callee, "__name__", "built-in")
                    raise RuntimeErrorMemingo(f"{name}() failed: {exception}") from exception
            raise RuntimeErrorMemingo("Attempted to call a non-function value")
        raise RuntimeErrorMemingo(f"Unknown expression: {type(node).__name__}")

    def _binary(self, operator, left, right):
        if operator == "+":
            if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                return left + right
            if isinstance(left, str) or isinstance(right, str):
                return str(left) + str(right)
            raise RuntimeErrorMemingo("Operator '+' requires numbers or strings")
        if operator == "-":
            return self._number_operation(operator, left, right, lambda a, b: a - b)
        if operator == "*":
            return self._number_operation(operator, left, right, lambda a, b: a * b)
        if operator == "/":
            if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
                raise RuntimeErrorMemingo("Operator '/' requires numbers")
            if right == 0:
                raise RuntimeErrorMemingo("Division by zero")
            return left / right
        if operator == "%":
            return self._number_operation(operator, left, right, lambda a, b: a % b)
        if operator == "==":
            return left == right
        if operator == "!=":
            return left != right
        if operator in ("<", ">", "<=", ">="):
            try:
                return {"<": left < right, ">": left > right, "<=": left <= right, ">=": left >= right}[operator]
            except TypeError:
                raise RuntimeErrorMemingo(f"Operator '{operator}' requires comparable values")
        raise RuntimeErrorMemingo(f"Unknown operator '{operator}'")

    def _api_create(self):
        return MemingoApp()

    def _api_route(self, app, methods, path, handler):
        if not isinstance(app, MemingoApp):
            raise RuntimeErrorMemingo("api route requires an app created by api()")
        if not isinstance(path, str):
            raise RuntimeErrorMemingo("API route path must be text")
        if not isinstance(handler, MemingoFunction) and not callable(handler):
            raise RuntimeErrorMemingo("API route handler must be a ritual")
        if isinstance(methods, str):
            methods = (methods,)
        elif not isinstance(methods, (list, tuple)):
            raise RuntimeErrorMemingo("API route methods must be text or a list of methods")

        def dispatch(request):
            request_data = {
                "method": request.method,
                "path": request.path,
                "query": request.query,
                "params": request.params,
                "headers": request.headers,
                "body": request.text(errors="replace"),
                "form": request.form(),
                "files": request.files(),
            }
            # The HTTP server is threaded; protect the interpreter's shared scope.
            with self._api_execution_lock:
                try:
                    if isinstance(handler, MemingoFunction):
                        return handler.call(self, [request_data])
                    return handler(request_data)
                except RuntimeErrorMemingo as error:
                    if "request_json() failed: Request body is not valid JSON" in str(error):
                        raise ValueError("Request body is not valid JSON") from error
                    raise

        app.route(path, tuple(methods), dispatch)
        return app

    def _api_use(self, app, middleware):
        if not isinstance(app, MemingoApp):
            raise RuntimeErrorMemingo("api_use() requires an app created by api()")
        if not isinstance(middleware, MemingoFunction):
            raise RuntimeErrorMemingo("api_use() requires a ritual with parameters (request, next)")

        def middleware_adapter(request, next_handler):
            request_data = {
                "method": request.method,
                "path": request.path,
                "query": request.query,
                "params": request.params,
                "headers": request.headers,
                "body": request.text(errors="replace"),
                "form": request.form(),
                "files": request.files(),
            }

            next_called = False

            def next_adapter():
                nonlocal next_called
                if next_called:
                    raise RuntimeErrorMemingo("Middleware next() may only be called once")
                next_called = True
                response = next_handler()
                return {
                    "__memingo_response__": True,
                    "status": response.status,
                    "body": response.body.decode("utf-8", errors="replace") if isinstance(response.body, bytes) else response.body,
                    "headers": dict(response.headers),
                    "content_type": response.content_type,
                }

            with self._api_execution_lock:
                result = middleware.call(self, [request_data, next_adapter])
            if isinstance(result, dict) and result.get("__memingo_response__") is True:
                return Response(
                    result.get("body", ""),
                    status=result.get("status", 200),
                    headers=result.get("headers", {}),
                    content_type=result.get("content_type", "text/plain; charset=utf-8"),
                )
            return result

        app.use(middleware_adapter)
        return app

    def _response_header(self, response, name, value):
        if not isinstance(response, dict) or response.get("__memingo_response__") is not True:
            raise RuntimeErrorMemingo("response_header() requires the response returned by next()")
        if not isinstance(name, str) or not re.fullmatch(r"[!#$%&'*+.^_\u0060|~0-9A-Za-z-]+", name):
            raise RuntimeErrorMemingo("Response header name is invalid")
        if not isinstance(value, (str, int, float)):
            raise RuntimeErrorMemingo("Response header value must be text or a number")
        rendered = str(value)
        if "\r" in rendered or "\n" in rendered:
            raise RuntimeErrorMemingo("Response header value cannot contain line breaks")
        response.setdefault("headers", {})[name] = rendered
        return response

    def _response_status(self, response, status):
        if not isinstance(response, dict) or response.get("__memingo_response__") is not True:
            raise RuntimeErrorMemingo("response_status() requires the response returned by next()")
        if not isinstance(status, int) or isinstance(status, bool) or not 100 <= status <= 599:
            raise RuntimeErrorMemingo("Response status must be an integer from 100 to 599")
        response["status"] = status
        return response

    def _response_body(self, response, body):
        if not isinstance(response, dict) or response.get("__memingo_response__") is not True:
            raise RuntimeErrorMemingo("response_body() requires the response returned by next()")
        response["body"] = body if isinstance(body, (str, bytes)) else json.dumps(body, ensure_ascii=False)
        return response

    def _response_json(self, value, status=200, headers=None):
        self._validate_response_status(status)
        if headers is not None and not isinstance(headers, dict):
            raise RuntimeErrorMemingo("Response headers must be an object")
        return Response.json(value, status=status, headers=headers)

    def _response_text(self, value, status=200, headers=None):
        self._validate_response_status(status)
        if headers is not None and not isinstance(headers, dict):
            raise RuntimeErrorMemingo("Response headers must be an object")
        return Response.text(value, status=status, headers=headers)

    def _response_html(self, value, status=200, headers=None):
        self._validate_response_status(status)
        if headers is not None and not isinstance(headers, dict):
            raise RuntimeErrorMemingo("Response headers must be an object")
        return Response(str(value), status=status, headers=headers,
                        content_type="text/html; charset=utf-8")

    def _response_redirect(self, location, status=302):
        self._validate_response_status(status)
        if status not in (301, 302, 303, 307, 308):
            raise RuntimeErrorMemingo("Redirect status must be 301, 302, 303, 307, or 308")
        if not isinstance(location, str) or not location.strip():
            raise RuntimeErrorMemingo("Redirect location must be non-empty text")
        if "\r" in location or "\n" in location:
            raise RuntimeErrorMemingo("Redirect location cannot contain line breaks")
        return Response("", status=status, headers={"Location": location})

    def _response_error(self, status, message):
        self._validate_response_status(status)
        if status < 400:
            raise RuntimeErrorMemingo("Error response status must be 400 or higher")
        if not isinstance(message, str) or not message:
            raise RuntimeErrorMemingo("Error message must be non-empty text")
        return Response.json({"error": message, "status": status}, status=status)

    def _validate_response_status(self, status):
        if not isinstance(status, int) or isinstance(status, bool) or not 100 <= status <= 599:
            raise RuntimeErrorMemingo("Response status must be an integer from 100 to 599")

    def _request_form(self, request):
        if not isinstance(request, dict) or not isinstance(request.get("form", {}), dict):
            raise RuntimeErrorMemingo("request_form() requires a request object")
        return request.get("form", {})

    def _request_files(self, request):
        if not isinstance(request, dict) or not isinstance(request.get("files", []), list):
            raise RuntimeErrorMemingo("request_files() requires a request object")
        return request.get("files", [])

    def _save_upload(self, upload, directory="uploads"):
        if not isinstance(upload, dict) or not isinstance(upload.get("data"), bytes):
            raise RuntimeErrorMemingo("save_upload() requires a file from request_files()")
        data = upload["data"]
        if len(data) > MAX_UPLOAD_FILE_SIZE:
            raise RuntimeErrorMemingo("save_upload() file exceeds the 5 MB limit")
        original_name = upload.get("filename", "upload")
        if not isinstance(original_name, str) or not original_name:
            original_name = "upload"
        original_name = original_name.replace("\\", "/").split("/")[-1]
        suffix = Path(original_name).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
            suffix = ""
        target_dir = self._project_path("save_upload", directory)
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            stored_name = uuid.uuid4().hex + suffix
            target = (target_dir / stored_name).resolve()
            if target_dir.resolve() not in target.parents:
                raise RuntimeErrorMemingo("save_upload() target must remain inside its directory")
            with target.open("xb") as stream:
                stream.write(data)
        except OSError as error:
            raise RuntimeErrorMemingo(f"save_upload() failed: {error}") from error
        relative_path = target.relative_to(self.file_directory).as_posix()
        return {
            "filename": stored_name,
            "original_name": original_name,
            "path": relative_path,
            "size": len(data),
            "content_type": str(upload.get("content_type", "application/octet-stream")),
        }

    def _request_json(self, request):
        if not isinstance(request, dict) or "body" not in request:
            raise RuntimeErrorMemingo("request_json() requires a request object")
        try:
            return json.loads(request["body"]) if request["body"] else {}
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError("Request body is not valid JSON") from error

    def _api_listen(self, app, host=None, port=None):
        if not isinstance(app, MemingoApp):
            raise RuntimeErrorMemingo("api_listen() requires an app created by api()")
        selected_host = self.api_host if host is None else host
        selected_port = self.api_port if port is None else port
        if not isinstance(selected_host, str) or not selected_host:
            raise RuntimeErrorMemingo("api_listen() host must be non-empty text")
        if not isinstance(selected_port, int) or isinstance(selected_port, bool) or not 0 <= selected_port <= 65535:
            raise RuntimeErrorMemingo("api_listen() port must be an integer from 0 to 65535")
        self.api_server_started = True
        serve_app(app, selected_host, selected_port)
        return None

    def _http_get(self, url):
        request = urllib.request.Request(str(url), headers={"User-Agent": "Memingo/0.2"})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8")) if response.headers.get_content_type() == "application/json" else response.read().decode("utf-8")

    def _http_post(self, url, payload=None):
        body = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(str(url), data=body, headers={"Content-Type": "application/json", "User-Agent": "Memingo/0.2"}, method="POST")
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read().decode("utf-8")
            return json.loads(data) if response.headers.get_content_type() == "application/json" else data

    def _project_path(self, function, path):
        if not isinstance(path, str) or not path.strip():
            raise RuntimeErrorMemingo(f"{function}() requires a non-empty relative path")
        candidate = Path(path)
        if candidate.is_absolute():
            raise RuntimeErrorMemingo(f"{function}() requires a path inside the project")
        resolved = (self.file_directory / candidate).resolve()
        if resolved != self.file_directory and self.file_directory not in resolved.parents:
            raise RuntimeErrorMemingo(f"{function}() cannot leave the project directory")
        return resolved

    def _read_file(self, path):
        target = self._project_path("read_file", path)
        if not target.is_file():
            raise RuntimeErrorMemingo(f"read_file() could not find '{path}'")
        try:
            return target.read_text(encoding="utf-8")
        except UnicodeError as exception:
            raise RuntimeErrorMemingo(f"read_file() requires a UTF-8 file: {exception}") from exception

    def _write_file(self, path, contents):
        target = self._project_path("write_file", path)
        if not isinstance(contents, str):
            raise RuntimeErrorMemingo("write_file() requires string contents")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents, encoding="utf-8")
        except OSError as exception:
            raise RuntimeErrorMemingo(f"write_file() failed: {exception}") from exception
        return len(contents)

    def _file_exists(self, path):
        return self._project_path("file_exists", path).exists()

    def _list_files(self, path="."):
        target = self._project_path("list_files", path)
        if not target.is_dir():
            raise RuntimeErrorMemingo(f"list_files() could not find directory '{path}'")
        return sorted(entry.name for entry in target.iterdir())

    def _string_argument(self, function, value, label="value"):
        if not isinstance(value, str):
            raise RuntimeErrorMemingo(f"{function}() requires a string {label}")
        return value

    def _number_argument(self, function, value):
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise RuntimeErrorMemingo(f"{function}() requires a number")
        return value

    def _list_argument(self, function, value):
        if not isinstance(value, list):
            raise RuntimeErrorMemingo(f"{function}() requires a list")
        return value

    def _range(self, *arguments):
        if not 1 <= len(arguments) <= 3:
            raise RuntimeErrorMemingo("range() expects 1 to 3 whole numbers")
        if any(not isinstance(value, int) or isinstance(value, bool) for value in arguments):
            raise RuntimeErrorMemingo("range() expects whole numbers")
        try:
            return list(range(*arguments))
        except ValueError as exception:
            raise RuntimeErrorMemingo(f"range() failed: {exception}") from exception

    def _values(self, container):
        if not isinstance(container, dict):
            return []
        return list(container.values())

    def _upper(self, text):
        return self._string_argument("upper", text).upper()

    def _lower(self, text):
        return self._string_argument("lower", text).lower()

    def _trim(self, text):
        return self._string_argument("trim", text).strip()

    def _split(self, text, separator=None):
        text = self._string_argument("split", text)
        if separator is None:
            return text.split()
        separator = self._string_argument("split", separator, "separator")
        if separator == "":
            raise RuntimeErrorMemingo("split() separator cannot be empty")
        return text.split(separator)

    def _join(self, items, separator=""):
        items = self._list_argument("join", items)
        separator = self._string_argument("join", separator, "separator")
        return separator.join(self._display(item) for item in items)

    def _replace(self, text, old, new):
        text = self._string_argument("replace", text)
        old = self._string_argument("replace", old, "old text")
        new = self._string_argument("replace", new, "new text")
        return text.replace(old, new)

    def _contains(self, container, value):
        if not isinstance(container, (str, list, dict)):
            raise RuntimeErrorMemingo("contains() requires a string, list, or object")
        try:
            return value in container
        except TypeError as exception:
            raise RuntimeErrorMemingo(f"contains() failed: {exception}") from exception

    def _starts_with(self, text, prefix):
        text = self._string_argument("starts_with", text)
        prefix = self._string_argument("starts_with", prefix, "prefix")
        return text.startswith(prefix)

    def _ends_with(self, text, suffix):
        text = self._string_argument("ends_with", text)
        suffix = self._string_argument("ends_with", suffix, "suffix")
        return text.endswith(suffix)

    def _meme_case(self, text):
        text = self._string_argument("meme_case", text)
        letters = iter(text)
        result = []
        capital = True
        for character in letters:
            if character.isalpha():
                result.append(character.upper() if capital else character.lower())
            else:
                result.append(character)
            capital = not capital
        return "".join(result)

    def _shuffle(self, items):
        shuffled = list(self._list_argument("shuffle", items))
        random.shuffle(shuffled)
        return shuffled

    def _slice(self, value, start, end=None):
        if not isinstance(value, (str, list)):
            raise RuntimeErrorMemingo("slice() requires a string or list")
        if not isinstance(start, int) or isinstance(start, bool):
            raise RuntimeErrorMemingo("slice() start must be a whole number")
        if end is not None and (not isinstance(end, int) or isinstance(end, bool)):
            raise RuntimeErrorMemingo("slice() end must be a whole number")
        return value[start:end]

    def _repeat(self, text, count):
        text = self._string_argument("repeat", text)
        if not isinstance(count, int) or isinstance(count, bool):
            raise RuntimeErrorMemingo("repeat() count must be a whole number")
        if count < 0:
            raise RuntimeErrorMemingo("repeat() count must be zero or greater")
        return text * count

    def _lines(self, text):
        return self._string_argument("lines", text).splitlines()

    def _sort(self, items, descending=False):
        items = self._list_argument("sort", items)
        if not isinstance(descending, bool):
            raise RuntimeErrorMemingo("sort() descending must be based or cringe")
        try:
            return sorted(items, reverse=descending)
        except TypeError as exception:
            raise RuntimeErrorMemingo(f"sort() failed: {exception}") from exception

    def _reverse(self, items):
        if isinstance(items, str):
            return items[::-1]
        return list(reversed(self._list_argument("reverse", items)))

    def _unique(self, items):
        items = self._list_argument("unique", items)
        result = []
        for item in items:
            if item not in result:
                result.append(item)
        return result

    def _sum(self, items):
        items = self._list_argument("sum", items)
        if any(not isinstance(value, (int, float)) or isinstance(value, bool) for value in items):
            raise RuntimeErrorMemingo("sum() requires a list of numbers")
        return sum(items)

    def _numeric_arguments(self, function, values):
        if len(values) == 1 and isinstance(values[0], list):
            candidates = values[0]
        else:
            candidates = list(values)
        if not candidates:
            raise RuntimeErrorMemingo(f"{function}() requires at least one number")
        if any(not isinstance(value, (int, float)) or isinstance(value, bool) for value in candidates):
            raise RuntimeErrorMemingo(f"{function}() requires numbers")
        return candidates

    def _min(self, *values):
        return min(self._numeric_arguments("min", values))

    def _max(self, *values):
        return max(self._numeric_arguments("max", values))

    def _abs(self, value):
        return abs(self._number_argument("abs", value))

    def _floor(self, value):
        return math.floor(self._number_argument("floor", value))

    def _ceil(self, value):
        return math.ceil(self._number_argument("ceil", value))

    def _round(self, value):
        return round(self._number_argument("round", value))

    def _clamp(self, value, low, high):
        value = self._number_argument("clamp", value)
        low = self._number_argument("clamp", low)
        high = self._number_argument("clamp", high)
        if low > high:
            raise RuntimeErrorMemingo("clamp() requires low <= high")
        return max(low, min(value, high))

    def _parse_int(self, text):
        text = self._string_argument("parse_int", text)
        try:
            return int(text.strip())
        except ValueError as exception:
            raise RuntimeErrorMemingo(f"parse_int() failed: {exception}") from exception

    def _parse_float(self, text):
        text = self._string_argument("parse_float", text)
        try:
            return float(text.strip())
        except ValueError as exception:
            raise RuntimeErrorMemingo(f"parse_float() failed: {exception}") from exception

    def _invoke(self, function, arguments, label):
        if isinstance(function, MemingoFunction):
            return function.call(self, arguments)
        if callable(function):
            try:
                return function(*arguments)
            except RuntimeErrorMemingo:
                raise
            except Exception as exception:
                raise RuntimeErrorMemingo(f"{label}() failed: {exception}") from exception
        raise RuntimeErrorMemingo(f"{label}() requires a function")

    def _map(self, items, function):
        items = self._list_argument("map", items)
        return [self._invoke(function, [item], "map") for item in items]

    def _filter(self, items, function):
        items = self._list_argument("filter", items)
        return [item for item in items if bool(self._invoke(function, [item], "filter"))]

    def _reduce(self, items, function, initial=_MISSING):
        items = self._list_argument("reduce", items)
        if not callable(function) and not isinstance(function, MemingoFunction):
            raise RuntimeErrorMemingo("reduce() requires a function")
        if initial is _MISSING:
            if not items:
                raise RuntimeErrorMemingo("reduce() requires an initial value for an empty list")
            accumulator = items[0]
            remaining = items[1:]
        else:
            accumulator = initial
            remaining = items
        for item in remaining:
            accumulator = self._invoke(function, [accumulator, item], "reduce")
        return accumulator

    def _sleep(self, seconds):
        seconds = self._number_argument("sleep", seconds)
        if seconds < 0:
            raise RuntimeErrorMemingo("sleep() requires a non-negative number")
        time.sleep(seconds)
        return None

    def _whatkind(self, value):
        if value is None:
            return "ghost"
        if isinstance(value, bool):
            return "based-or-cringe"
        if isinstance(value, (int, float)):
            return "whole"
        if isinstance(value, str):
            return "caption"
        if isinstance(value, (list, dict)):
            return "party"
        return type(value).__name__

    def _number_operation(self, operator, left, right, operation):
        if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
            raise RuntimeErrorMemingo(f"Operator '{operator}' requires numbers")
        return operation(left, right)

    def _display(self, value):
        if value is None:
            return "ghost"
        if value is True:
            return "based"
        if value is False:
            return "cringe"
        if isinstance(value, (list, dict)):
            return json.dumps(value, ensure_ascii=False)
        return str(value)


def execute(source, capture_output=True, project_directory=".", program_arguments=None):
    interpreter = Interpreter(project_directory=project_directory, program_arguments=program_arguments)
    interpreter.run(parse(source))
    return interpreter.output

