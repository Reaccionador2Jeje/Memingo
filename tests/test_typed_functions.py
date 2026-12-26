import tempfile
import unittest
from pathlib import Path
from memingo.bytecode import VM
from memingo.bundle import build, run
from memingo.interpreter import RuntimeErrorMemingo

class TypedTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(VM().run("ritual f(x: whole): whole { drop x + 1 }\nspill f(41)"), ["42"])

    def test_invalid_argument(self):
        with self.assertRaises(RuntimeErrorMemingo):
            VM().run('ritual f(x: whole) { drop x }\nf("bad")')

    def test_invalid_return(self):
        with self.assertRaises(RuntimeErrorMemingo):
            VM().run('ritual f(): whole { drop "bad" }\nf()')

    def test_reassignment(self):
        with self.assertRaises(RuntimeErrorMemingo):
            VM().run('vibe x: whole = 1\nx = "bad"')

    def test_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "typed.mgc"
            build("ritual f(x: whole): whole { drop x }\nspill f(42)", path)
            self.assertEqual(run(path), ["42"])
