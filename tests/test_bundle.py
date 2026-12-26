import unittest
import tempfile
from pathlib import Path
from memingo.bundle import build, run, decode, load

class BundleTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"test.mgc"
            build("ritual double(x) { drop x * 2 }\nspill double(21)",path)
            self.assertEqual(run(path),["42"])

    def test_loop(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"test.mgc"
            build("vibe i = 0\ngrind i < 3 { i = i + 1 }\nspill i",path)
            self.assertEqual(run(path),["3"])

    def test_invalid_opcode(self):
        with self.assertRaises(ValueError):
            decode([["UNKNOWN",None],["RETURN",None]])

    def test_invalid_jump(self):
        with self.assertRaises(ValueError):
            decode([["JUMP",100],["RETURN",None]])

    def test_invalid_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"test.mgc"
            path.write_text("{}")
            with self.assertRaises(ValueError): load(path)
