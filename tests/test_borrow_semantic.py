import json
import tempfile
import unittest
from pathlib import Path

from memingo.__main__ import _borrowed_semantic_symbols
from memingo.parser import parse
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


if __name__ == "__main__":
    unittest.main()
