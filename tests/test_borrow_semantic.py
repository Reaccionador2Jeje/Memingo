import json
import tempfile
import unittest
from pathlib import Path

from memingo.__main__ import _borrowed_semantic_namespaces, _borrowed_semantic_symbols
from memingo.interpreter import RuntimeErrorMemingo, execute
from memingo.parser import ParseError, parse
from memingo.semantic import analyze


class BorrowedModuleSemanticTests(unittest.TestCase):
    def test_installed_module_exports_resolve_names_and_ritual_arity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / ".memingo" / "packages" / "mathkit"
            package.mkdir(parents=True)
            (package / "main.mgo").write_text(
                "vibe answer = 42\nritual add(a, b) { drop a + b }\n",
                encoding="utf-8",
            )
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {"mathkit": {"entry": "main.mgo"}}}),
                encoding="utf-8",
            )
            program = parse('borrow "mathkit"\nspill answer\nspill add(1)')
            symbols = _borrowed_semantic_symbols(program, root)
            diagnostics = analyze(program, imported_symbols=symbols)
            self.assertEqual(len(diagnostics), 1)
            self.assertIn("expects 2 argument(s), got 1", diagnostics[0].message)

    def test_transitive_borrow_exports_are_available(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            packages = root / ".memingo" / "packages"
            first = packages / "first"
            second = packages / "second"
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            (first / "main.mgo").write_text('borrow "second"\n', encoding="utf-8")
            (second / "main.mgo").write_text("ritual wave() { spill \"hello\" }\n", encoding="utf-8")
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {
                    "first": {"entry": "main.mgo"},
                    "second": {"entry": "main.mgo"},
                }}),
                encoding="utf-8",
            )
            program = parse('borrow "first"\nwave()')
            symbols = _borrowed_semantic_symbols(program, root)
            self.assertIn("wave", symbols)
            self.assertEqual(analyze(program, imported_symbols=symbols), [])

    def test_export_is_rejected_inside_a_block(self):
        with self.assertRaises(ParseError):
            parse("when based { export vibe hidden = 1 }")

    def test_namespace_import_executes_without_global_name_pollution(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / ".memingo" / "packages" / "mathkit"
            package.mkdir(parents=True)
            (package / "main.mgo").write_text(
                "vibe secret = 7\nritual add(a, b) { drop a + b }\n",
                encoding="utf-8",
            )
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {"mathkit": {"entry": "main.mgo"}}}),
                encoding="utf-8",
            )
            output = execute(
                'borrow "mathkit" as mathkit\nspill mathkit.add(2, 3)\nspill mathkit.secret',
                project_directory=root,
            )
            self.assertEqual(output, ["5", "7"])
            with self.assertRaises(RuntimeErrorMemingo):
                execute(
                    'borrow "mathkit" as mathkit\nspill add(2, 3)',
                    project_directory=root,
                )

    def test_explicit_exports_hide_private_module_names(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / ".memingo" / "packages" / "mathkit"
            package.mkdir(parents=True)
            (package / "main.mgo").write_text(
                "vibe secret = 7\nexport ritual add(a, b) { drop a + b }\n",
                encoding="utf-8",
            )
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {"mathkit": {"entry": "main.mgo"}}}),
                encoding="utf-8",
            )
            output = execute(
                'borrow "mathkit" as mathkit\nspill mathkit.add(2, 3)',
                project_directory=root,
            )
            self.assertEqual(output, ["5"])
            with self.assertRaises(RuntimeErrorMemingo):
                execute(
                    'borrow "mathkit" as mathkit\nspill mathkit.secret',
                    project_directory=root,
                )

    def test_exported_values_are_visible_but_unmarked_values_stay_private(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / ".memingo" / "packages" / "constants"
            package.mkdir(parents=True)
            (package / "main.mgo").write_text(
                "export vibe answer = 42\nvibe secret = 99\n",
                encoding="utf-8",
            )
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {"constants": {"entry": "main.mgo"}}}),
                encoding="utf-8",
            )
            self.assertEqual(
                execute('borrow "constants"\nspill answer', project_directory=root),
                ["42"],
            )
            with self.assertRaises(RuntimeErrorMemingo):
                execute('borrow "constants"\nspill secret', project_directory=root)

    def test_nested_namespaces_resolve_transitive_package_exports(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            packages = root / ".memingo" / "packages"
            app = packages / "mathkit"
            dependency = packages / "arith"
            app.mkdir(parents=True)
            dependency.mkdir(parents=True)
            (app / "main.mgo").write_text('borrow "arith" as arith\n', encoding="utf-8")
            (dependency / "main.mgo").write_text(
                "ritual add(a, b) { drop a + b }\n",
                encoding="utf-8",
            )
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {
                    "mathkit": {"entry": "main.mgo"},
                    "arith": {"entry": "main.mgo"},
                }}),
                encoding="utf-8",
            )
            source = 'borrow "mathkit" as mathkit\nspill mathkit.arith.add(1, 2)'
            self.assertEqual(execute(source, project_directory=root), ["3"])
            program = parse(source.replace("add(1, 2)", "add(1)"))
            namespaces = _borrowed_semantic_namespaces(program, root)
            diagnostics = analyze(program, imported_namespaces=namespaces)
            self.assertEqual(sum(item.code == "1007" for item in diagnostics), 1)

    def test_module_cannot_read_callers_local_variables(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / ".memingo" / "packages" / "probe"
            package.mkdir(parents=True)
            (package / "main.mgo").write_text("spill caller_secret\n", encoding="utf-8")
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {"probe": {"entry": "main.mgo"}}}),
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeErrorMemingo):
                execute(
                    'vibe caller_secret = "private"\nborrow "probe"',
                    project_directory=root,
                )

    def test_circular_module_import_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            packages = root / ".memingo" / "packages"
            first = packages / "first"
            second = packages / "second"
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            (first / "main.mgo").write_text('borrow "second"\n', encoding="utf-8")
            (second / "main.mgo").write_text('borrow "first"\n', encoding="utf-8")
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {
                    "first": {"entry": "main.mgo"},
                    "second": {"entry": "main.mgo"},
                }}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeErrorMemingo, "Circular module import"):
                execute('borrow "first"', project_directory=root)

    def test_namespace_semantics_validate_exports_and_arity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / ".memingo" / "packages" / "mathkit"
            package.mkdir(parents=True)
            (package / "main.mgo").write_text(
                "vibe secret = 7\nexport ritual add(a, b) { drop a + b }\n",
                encoding="utf-8",
            )
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {"mathkit": {"entry": "main.mgo"}}}),
                encoding="utf-8",
            )
            program = parse('borrow "mathkit" as mathkit\nmathkit.add(1)\nspill mathkit.secret')
            namespaces = _borrowed_semantic_namespaces(program, root)
            diagnostics = analyze(program, imported_namespaces=namespaces)
            self.assertEqual(sum(item.code == "1007" for item in diagnostics), 1)
            self.assertEqual(sum(item.code == "1008" for item in diagnostics), 1)

    def test_project_check_uses_borrowed_exports_and_skips_package_cache(self):
        from memingo.__main__ import check_sources

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / ".memingo" / "packages" / "hello"
            package.mkdir(parents=True)
            (package / "main.mgo").write_text(
                'ritual greet(name) { spill "hello " + name }\n',
                encoding="utf-8",
            )
            (root / "memingo.toml").write_text(
                '[package]\nname = "app"\nversion = "0.1.0"\nentry = "main.mgo"\n',
                encoding="utf-8",
            )
            (root / "memingo.lock.json").write_text(
                json.dumps({"dependencies": {"hello": {"entry": "main.mgo"}}}),
                encoding="utf-8",
            )
            (root / "main.mgo").write_text(
                'borrow "hello"\ngreet("Memingo")\n',
                encoding="utf-8",
            )
            self.assertEqual(check_sources([str(root)]), 0)


if __name__ == "__main__":
    unittest.main()
