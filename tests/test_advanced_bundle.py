import tempfile
import unittest
from pathlib import Path
from memingo.bundle import build, run
from memingo.bytecode import VM
from memingo.interpreter import RuntimeErrorMemingo
from memingo.ast_codec import decode_node

class AdvancedTests(unittest.TestCase):
    def bundle(self, source, optimized=False):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"app.mgc"
            build(source,path,optimized)
            return run(path)

    def test_class_interface_bundle(self):
        self.assertEqual(self.bundle("""
interface Named {
    ritual name(): caption
}
squad Player implements Named {
    ritual name(): caption { drop "Player" }
}
vibe player = Player()
spill player.name()
"""),["Player"])

    def test_missing_method(self):
        with self.assertRaises(RuntimeErrorMemingo):
            VM().run("interface Named { ritual name(): caption }\nsquad Empty implements Named {}")

    def test_exception_bundle(self):
        self.assertEqual(self.bundle('try { throw("error") } catch (e) { spill e }'),["error"])

    def test_optimizer(self):
        self.assertEqual(self.bundle("spill 20 * 5",True),["100"])

    def test_unknown_ast(self):
        with self.assertRaises(ValueError):
            decode_node({"node":"Unknown","fields":{}})
