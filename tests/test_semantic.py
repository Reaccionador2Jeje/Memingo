import unittest

from memingo.parser import parse
from memingo.semantic import analyze


class SemanticAnalysisTests(unittest.TestCase):
    def messages(self, source):
        return [item.message for item in analyze(parse(source))]

    def test_valid_program_and_builtin_names(self):
        source = (
            'vibe title = "Memingo"\n'
            'ritual greet(name) { spill upper(name) }\n'
            'greet(title)'
        )
        self.assertEqual(self.messages(source), [])

    def test_undefined_name(self):
        self.assertTrue(any("undefined name 'missing'" in item for item in self.messages("spill missing")))

    def test_duplicate_declaration(self):
        self.assertTrue(any("already declared" in item for item in self.messages("vibe x = 1\nvibe x = 2")))

    def test_assignment_requires_declaration(self):
        self.assertTrue(any("undeclared name 'x'" in item for item in self.messages("x = 2")))

    def test_ritual_arity(self):
        messages = self.messages("ritual add(a, b) { drop a + b }\nspill add(1)")
        self.assertTrue(any("expects 2 argument(s), got 1" in item for item in messages))

    def test_drop_only_inside_ritual(self):
        self.assertTrue(any("only be used inside a ritual" in item for item in self.messages("drop 4")))

    def test_block_scope(self):
        messages = self.messages("when based { vibe inside = 1 }\nspill inside")
        self.assertTrue(any("undefined name 'inside'" in item for item in messages))

    def test_nested_ritual_can_read_outer_scope(self):
        source = "vibe outer = 3\nritual read() { drop outer }\nspill read()"
        self.assertEqual(self.messages(source), [])


if __name__ == "__main__":
    unittest.main()
