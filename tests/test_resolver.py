import unittest
from memingo.resolver import matches, resolve

class ResolverTests(unittest.TestCase):
    def test_ranges(self):
        self.assertTrue(matches("1.4.0","^1.2.0, <1.5.0"))
        self.assertFalse(matches("0.3.0","^0.2.0"))
        self.assertFalse(matches("1.3.0","~1.2.0"))
    def test_backtracking(self):
        catalog={"a":{"2.0.0":{"dependencies":{"b":"^2.0.0"}},"1.0.0":{"dependencies":{"b":"^1.0.0"}}},"b":{"1.0.0":{},"2.0.0":{}}}
        self.assertEqual(resolve({"a":"*","b":"^1.0.0"},catalog)["a"]["version"],"1.0.0")
    def test_conflict(self):
        with self.assertRaises(ValueError): resolve({"a":"^2.0.0"},{"a":{"1.0.0":{}}})
    def test_cycle(self):
        catalog={"a":{"1.0.0":{"dependencies":{"b":"*"}}},"b":{"1.0.0":{"dependencies":{"a":"*"}}}}
        self.assertEqual(len(resolve({"a":"*"},catalog)),2)
    def test_invalid_name(self):
        with self.assertRaises(ValueError): resolve({"../bad":"*"},{})
