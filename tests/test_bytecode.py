import unittest
from memingo.bytecode import VM, compile_source
from memingo.interpreter import RuntimeErrorMemingo

class BytecodeTests(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(VM().run("spill 2 + 3 * 4"), ["14"])

    def test_recursion(self):
        self.assertEqual(VM().run("""
ritual factorial(n) {
    when n <= 1 { drop 1 }
    drop n * factorial(n - 1)
}
spill factorial(5)
"""), ["120"])

    def test_loop(self):
        self.assertEqual(VM().run("""
vibe i = 0
grind i < 5 { i = i + 1 }
spill i
"""), ["5"])

    def test_short_circuit(self):
        self.assertEqual(VM().run("spill based || missing"), VM().run("spill based"))
        self.assertEqual(VM().run("spill cringe && missing"), VM().run("spill cringe"))

    def test_collections(self):
        self.assertEqual(VM().run('vibe a = {x: [1, 2]}\nspill a.x[1]'), ["2"])

    def test_limit(self):
        with self.assertRaises(RuntimeErrorMemingo):
            VM(max_steps=30).run("grind based { spill 1 }")

    def test_compile(self):
        self.assertIn(("BINARY", "+"), compile_source("spill 1 + 2"))
