"""Native managed values, semantic parity and deterministic heap accounting."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from memingo.bytecode import VM
from memingo.native import NativeError, build, emit_c


@unittest.skipUnless(shutil.which("cc") and os.name != "nt", "POSIX C toolchain required")
class NativeManagedTests(unittest.TestCase):
    def native(self, source, optimize=False, compiler="cc"):
        with tempfile.TemporaryDirectory() as directory:
            binary = build(source, Path(directory) / "program", optimize=optimize, compiler=compiler, verify_heap=True)
            return subprocess.run([str(binary)], capture_output=True, text=True, timeout=10,
                                  encoding="utf-8")

    def parity(self, source):
        for optimize in False, True:
            with self.subTest(optimize=optimize):
                result = self.native(source, optimize)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), VM().run(source))

    def test_unicode_caption(self):
        self.parity('''
ritual hello(name: caption): caption { drop "¡Hola " + name + "!" }
vibe text = hello("Mingo 🐕é")
spill text
spill text[0]
spill text[-2]
spill headcount(text)
spill contains(text, "🐕")
spill slice(text, -4, -1)
spill reverse("Aé🐕")
spill repeat("é", 3)
spill "abc" < "abd"
spill "" == slice(text, 0, 0)
''')

    def test_whole_lists_shared_mutation(self):
        self.parity('''
ritual update(items: list): list {
    items[-1] = 9
    push(items, 10)
    drop items
}
vibe a: list = [1, 2, 3]
vibe b = update(a)
spill a
spill b
spill append(b, 11)
spill set_value(a, 0, 5)
spill sum(a)
spill contains(a, 9)
spill headcount(a)
spill b[-1]
spill slice(a, -10, 2)
spill reverse(a)
spill sort(a, based)
spill range(7, 0, -2)
spill range(3)
spill [] == range(0)
spill [1,2] < [1,3]
''')

    def test_early_returns_and_nested_reference_lifetimes(self):
        self.parity('''
ritual f(text: caption, n: whole): caption {
    when n <= 0 { drop text }
    vibe part = text + "x"
    grind contains(part, "x") {
        vibe extra = part + "!"
        when n == 1 { drop extra }
        drop f(part, n - 1)
    }
    drop text
}
vibe message = f("M", 5)
message = message
spill message
vibe a = [1]
vibe b = a
a = [2, 3]
spill b
spill a
vibe i = 0
grind i < 100 {
    vibe text = repeat("🐕", i)
    when headcount(text) > 0 {
        vibe tail = text[-1]
    }
    i = i + 1
}
grind "a" == "b" { spill 1 }
spill i
''')

    def test_party(self):
        source = '''
ritual twice(n: party): party { drop n * 2 }
vibe a: party = 1
a = a + 0.5
spill a
spill twice(2.5)
spill 7 / 2
spill -7.5 % 3.0
spill 1.5 < 2.5
spill -0.0
'''
        self.parity(source)
        result = self.native("spill 1 / 3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(float(result.stdout), 1 / 3)

    def test_traps(self):
        cases = [
            ('spill [1][1]', "index out of bounds"),
            ('spill ""[-1]', "index out of bounds"),
            ('spill [1][-9223372036854775808]', "index out of bounds"),
            ('spill 1 / 0', "division by zero"),
            ('spill 1.0 % 0.0', "modulo by zero"),
            ('spill range(1, 2, 0)', "range step"),
            ('spill repeat("a", -1)', "repeat count"),
            ('spill sum([9223372036854775807, 1])', "whole overflow"),
            ('vibe a = [1]\na[2] = 3', "index out of bounds"),
        ]
        for source, error in cases:
            with self.subTest(source=source):
                result = self.native(source, True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)

    def test_heap_accounting_long_loop_and_aliases(self):
        result = self.native('''
vibe s = "x"
vibe l = [1]
vibe i = 0
grind i < 10000 {
    s = s + "x"
    l = [i, i + 1]
    vibe alias = l
    push(alias, 3)
    i = i + 1
}
spill headcount(s)
spill l
''', True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["10001", "[9999, 10000, 3]"])


class NativeManagedValidation(unittest.TestCase):
    def test_reject_unsupported(self):
        for source in (
            'vibe items = [1, based]',
            'vibe items = [[1]]',
            'vibe items = ["a"]',
            'vibe s = "a"\ns[0] = "b"',
            'spill 1 == 1.0',
            'spill "a" + 2',
            'vibe s: caption = [1]',
            'spill slice([1], "x")',
            'spill headcount(1)',
            'spill sort([1], 1)',
            'spill range()',
            'spill reverse(1)',
        ):
            with self.subTest(source=source), self.assertRaises(NativeError):
                emit_c(source)
