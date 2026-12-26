import unittest
from memingo.bytecode import VM

class LanguageTests(unittest.TestCase):
    def test_inheritance(self):
        self.assertEqual(VM().run("""
squad Base {
    vibe health = 100
    ritual hit(n) { self.health = self.health - n }
}
squad Player extends Base {
    ritual init(name) { self.name = name }
}
vibe a = Player("A")
vibe b = Player("B")
a.hit(25)
spill a.health
spill b.health
spill a.name
"""), ["75", "100", "A"])

    def test_exception(self):
        self.assertEqual(VM().run("""
try { throw("failure") } catch (error) { spill error }
spill "ok"
"""), ["failure", "ok"])

    def test_return_inside_try(self):
        self.assertEqual(VM().run("""
ritual f() {
    try { drop 42 } catch (error) { drop 0 }
}
spill f()
"""), ["42"])

    def test_property_assignment(self):
        self.assertEqual(VM().run("vibe a = {x: 1}\na.x = 2\nspill a.x"), ["2"])

    def test_runtime_error(self):
        self.assertEqual(VM().run('try { spill 1 / 0 } catch (error) { spill "caught" }'), ["caught"])
