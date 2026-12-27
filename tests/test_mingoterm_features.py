"""Local terminal library, SSH argv validation and CLI parsing regressions."""
import os
import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from memingo import terminal_features as f
from memingo.terminal import THEMES, validate_workspace

ROOT = Path(__file__).resolve().parents[1]

class TerminalFeatureTests(unittest.TestCase):
    def test_local_library_roundtrip_and_invalid_entries(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"XDG_CONFIG_HOME": td}):
            state = f.load_library("test", THEMES)
            self.assertIn("Development", state["profiles"])
            self.assertIn("Retro", state["profiles"])
            state["profiles"]["My Work"] = {"theme": "Ocean", "font": "Monospace 12", "cwd": td, "shell": ""}
            state["profiles"]["Default"] = {"theme": "Ocean"}
            state["profiles"]["Broken"] = {"theme": "missing"}
            state["connections"]["Test"] = {"host": "localhost", "user": "cris", "port": 2222, "password": "NEVER_SAVE"}
            state["connections"]["Bad"] = {"host": "-oProxyCommand=bad", "port": 22}
            state["snippets"]["Test"] = "printf 'hello world'"
            f.remember_directory(state, td)
            f.remember_directory(state, td)
            f.save_library("test", state, THEMES)
            loaded = f.load_library("test", THEMES)
            self.assertIn("My Work", loaded["profiles"])
            self.assertNotIn("Default", loaded["profiles"])
            self.assertNotIn("Broken", loaded["profiles"])
            self.assertNotIn("Bad", loaded["connections"])
            self.assertEqual(loaded["connections"]["Test"], {"host": "localhost", "user": "cris", "port": 2222})
            self.assertEqual(loaded["recent"], [td])
            self.assertNotIn("NEVER_SAVE", f.library_path("test").read_text())

    def test_multiple_windows_merge_independent_library_changes(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"XDG_CONFIG_HOME": td}):
            one = f.load_library("test", THEMES)
            two = copy.deepcopy(one)
            baseline = copy.deepcopy(one)
            one["snippets"]["Window A"] = "pwd"
            f.save_library("test", one, THEMES, baseline)
            two["connections"]["Window B"] = {"host": "localhost", "user": "", "port": 22}
            two["workspaces"]["Passive"] = {"version": 1, "tabs": [{"name": "Here", "layout": {
                "type": "terminal", "cwd": td, "argv": ["bad"], "password": "NEVER_SAVE"}}]}
            f.save_library("test", two, THEMES, baseline)
            merged = f.load_library("test", THEMES)
            self.assertIn("Window A", merged["snippets"])
            self.assertIn("Window B", merged["connections"])
            self.assertNotIn("argv", merged["workspaces"]["Passive"]["tabs"][0]["layout"])
            self.assertNotIn("NEVER_SAVE", f.library_path("test").read_text())

    def test_ssh_connection_only_generates_explicit_argv(self):
        self.assertEqual(f.ssh_argv({"host": "example.org", "user": "cris", "port": "2222"}),
                         ["ssh", "-p", "2222", "--", "cris@example.org"])
        self.assertEqual(f.ssh_argv({"host": "[::1]", "port": 22})[-1], "::1")
        for host in ("-oProxyCommand=bad", "x y", "user@host", "bad/host", "host\ncommand"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                f.ssh_argv({"host": host, "port": 22})
        with self.assertRaises(ValueError):
            f.ssh_argv({"host": "example.org", "port": 65536})

    def test_direct_commands_do_not_expand_shell_syntax(self):
        argv = f.command_argv('printf "%s" "a b" "$(touch x)"')
        self.assertEqual(argv, ["printf", "%s", "a b", "$(touch x)"])
        with self.assertRaises(ValueError):
            f.command_argv('printf "broken')
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(f.resolve_argv([sys.executable, "-c", "print(1)"], td)[1:], ["-c", "print(1)"])
            with self.assertRaises(ValueError):
                f.resolve_argv(["unlikely-missing-mingoterm-command"], td)

    def test_workspace_drops_commands_and_preserves_local_profile(self):
        with tempfile.TemporaryDirectory() as td:
            doc = {"version": 1, "tabs": [{"name": "Dev", "layout": {
                "type": "terminal", "cwd": td, "profile": "Development",
                "argv": ["ssh", "host"], "kind": "ssh", "password": "bad"}}]}
            clean = validate_workspace(doc, td)
            self.assertEqual(clean["tabs"][0]["layout"], {"type": "terminal", "cwd": td, "profile": "Development"})

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux terminal backend")
    def test_cli_library_queries_are_headless(self):
        with tempfile.TemporaryDirectory() as td:
            env = {**os.environ, "XDG_CONFIG_HOME": td, "PYTHONPATH": str(ROOT)}
            args = [sys.executable, "-m", "memingo", "run", str(ROOT / "packages/mingoterm/cli.mgo"), "--"]
            result = subprocess.run([*args, "--list-profiles"], env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Development", result.stdout)
            result = subprocess.run([*args, "--version"], env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("MingoTerm 0.3.0", result.stdout)
            result = subprocess.run([*args, "--help"], env=env, capture_output=True, text=True, timeout=20)
            self.assertIn("--execute", result.stdout)
            self.assertIn("--connect", result.stdout)

if __name__ == "__main__":
    unittest.main()
