import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from memingo.bytecode import VM
from memingo.native import NativeError, build, emit_c


class NativeValidationTests(unittest.TestCase):
    def test_rejects_dynamic_or_unsafe_subset(self):
        cases = [
            'vibe x = [1, "two"]',
            'ritual f(x) { drop x }',
            'ritual f(x: whole): whole { when x > 0 { drop x } }',
            'vibe a: whole = based',
            'vibe a = 1\na = cringe',
            'spill based / 2',
            'spill 9223372036854775808',
            'spill missing',
            'vibe x = 1\nvibe x = 2',
            'when 1 { spill 2 }',
            'ritual f(x: whole): whole { drop x }\nspill f()',
            'ritual f(): based { drop 1 }',
            'ritual f(): whole { drop 1\nspill 2 }',
            'drop 2',
            'borrow "mathkit"',
            'ritual f(): whole { drop x }\nvibe x = 5',
        ]
        for source in cases:
            with self.subTest(source=source), self.assertRaises(NativeError):
                emit_c(source)

    def test_emission_is_deterministic(self):
        source = "vibe x = 2\nspill x * 3"
        self.assertEqual(emit_c(source), emit_c(source))
        self.assertIn("mgo_mul(", emit_c(source))

    def test_missing_toolchain(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(NativeError, "toolchain not found"):
                build("spill 1", Path(folder) / "out", compiler="nonexistent-mgo-cc-xyz")


@unittest.skipUnless(shutil.which("cc") and os.name != "nt", "POSIX C toolchain required")
class NativeExecutionTests(unittest.TestCase):
    def run_native(self, source, optimize=False):
        with tempfile.TemporaryDirectory() as folder:
            binary = build(source, Path(folder) / "test", optimize=optimize, compiler="cc")
            return subprocess.run([str(binary)], text=True, capture_output=True, timeout=10)

    def test_vm_parity(self):
        cases = [
            'spill based\nspill cringe\nspill -7 % 3\nspill 7 % -3',
            'spill "¡Mingo! \\"<>&"',
            'vibe x: whole = 0\ngrind x < 5 { spill x\nx = x + 1 }',
            'when 2 < 3 { spill 1 } nah { spill 0 }',
            'ritual f(n: whole): whole { when n <= 1 { drop 1 }\ndrop n * f(n - 1) }\nspill f(10)',
            'ritual f(a: whole, b: whole): based { drop a < b }\nspill f(2, 3)',
            'spill cringe && (1 % 0 == 0)\nspill based || (1 % 0 == 0)',
        ]
        for source in cases:
            for optimize in (False, True):
                with self.subTest(source=source, optimize=optimize):
                    result = self.run_native(source, optimize)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.splitlines(), VM().run(source))

    def test_checked_arithmetic(self):
        for source in (
            "spill 9223372036854775807 + 1",
            "spill -9223372036854775808 - 1",
            "spill 3037000500 * 3037000500",
            "spill -(-9223372036854775808)",
            "spill 7 % 0",
        ):
            for optimize in (False, True):
                with self.subTest(source=source, optimize=optimize):
                    result = self.run_native(source, optimize)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Memingo native error:", result.stderr)

    def test_minimum_integer(self):
        result = self.run_native("spill -9223372036854775808\nspill -9223372036854775808 % -1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["-9223372036854775808", "0"])

    def test_lexical_scope(self):
        result = self.run_native("vibe x = 1\nwhen based { vibe x = 2\nspill x }\nspill x")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["2", "1"])
        with self.assertRaises(NativeError):
            emit_c("when based { vibe hidden = 1 }\nspill hidden")

    def test_left_to_right_calls(self):
        result = self.run_native('ritual f(n: whole): whole { spill n\ndrop n }\n'
                                 'ritual g(a: whole, b: whole): whole { drop a+b }\n'
                                 'spill g(f(1), f(2))')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["1", "2", "3"])

    def test_failed_build_preserves_old_output(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "existing"
            target.write_text("previous")
            with self.assertRaises(NativeError):
                build("spill 1", target, compiler="false")
            self.assertEqual(target.read_text(), "previous")

    def test_native_project_and_check(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "main.mgo").write_text("spill 42")
            (root / "memingo.toml").write_text(
                '[package]\nname = "native-app"\nversion = "0.1.0"\nentry = "main.mgo"\n')
            for command in [
                ["check", "--native", str(root)],
                ["build", str(root), "--native", "--release", "--verify-heap"],
            ]:
                result = subprocess.run([sys.executable, "-m", "memingo", *command],
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(subprocess.check_output(
                [str(root / "dist" / "native-app")], text=True), "42\n")

    def test_cli_and_bytecode_compatibility(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "test.mgo"
            source.write_text("spill 42")
            for flags, output in [
                (["--native", "--optimize", "--verify-heap"], root / "native"),
                (["--emit-c"], root / "native.c"),
                ([], root / "test.mgc"),
            ]:
                result = subprocess.run(
                    [sys.executable, "-m", "memingo", "compile", str(source), "-o",
                     str(output), *flags], text=True, capture_output=True
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(output.is_file())
            self.assertEqual(subprocess.check_output([str(root / "native")], text=True), "42\n")
            self.assertEqual(subprocess.check_output(
                [sys.executable, "-m", "memingo", "run-bytecode", str(root / "test.mgc")],
                text=True), "42\n")
            result = subprocess.run([sys.executable, "-m", "memingo", "compile", str(source),
                                     "--native", "-o", str(source)], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(source.read_text(), "spill 42")


if __name__ == "__main__":
    unittest.main()
