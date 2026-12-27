"""All curated packages can expose real PATH commands without changing imports."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from memingo.mgoa import add_package, expose_project_packages, install_app, list_apps, remove_app, publish_package
from memingo.mgoa_cli import main as mgoa_main
from memingo.package_cli import run_package_cli

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"


@unittest.skipIf(os.name == "nt", "POSIX launcher installation")
class PackageCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.data = self.root / "data"
        self.project = self.root / "project"
        self.project.mkdir()
        self.cwd = self.root / "work"
        self.cwd.mkdir()
        runtime = self.bin / "memingo"
        runtime.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + ' -m memingo "$@"\n')
        runtime.chmod(0o755)
        env = patch.dict(os.environ, {
            "XDG_DATA_HOME": str(self.data), "MGOA_BIN_DIR": str(self.bin),
            "MGOA_CACHE": str(self.root / "cache"), "XDG_CONFIG_HOME": str(self.root / "config"),
            "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
            "PYTHONPATH": str(ROOT),
        })
        env.start()
        self.addCleanup(env.stop)

    def run_command(self, command, *args):
        return subprocess.run([str(self.bin / command), *args], cwd=self.cwd, text=True, capture_output=True, timeout=15)

    def test_add_creates_project_and_global_executable(self):
        self.assertEqual(mgoa_main(["add", str(PACKAGES / "randomkit"), "--project", str(self.project)]), 0)
        wrapper = self.bin / "randomkit"
        self.assertTrue(wrapper.is_file() and os.access(wrapper, os.X_OK))
        self.assertTrue((self.project / ".memingo/packages/randomkit/main.mgo").is_file())
        p = self.run_command("randomkit", "roll", "1")
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "1"), p.stderr)
        p = self.run_command("randomkit", "roll_many", "1", "3")
        self.assertEqual(json.loads(p.stdout), [1, 1, 1])
        p = self.run_command("randomkit")
        self.assertEqual(p.returncode, 0)
        self.assertIn("randomkit roll <sides>", p.stdout)
        self.assertTrue(self.run_command("randomkit", "roll").returncode)
        remove_app("randomkit")
        self.assertFalse(wrapper.exists())
        self.assertTrue((self.project / ".memingo/packages/randomkit/main.mgo").is_file())

    def test_project_only_does_not_install_global_command(self):
        self.assertEqual(mgoa_main(["add", str(PACKAGES / "mathkit"), "--project", str(self.project), "--project-only"]), 0)
        self.assertFalse((self.bin / "mathkit").exists())
        self.assertEqual(mgoa_main(["expose", "--all", "--project", str(self.project)]), 0)
        self.assertEqual(self.run_command("mathkit", "factorial", "5").stdout.strip(), "120")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Full catalog includes the GTK Linux application")
    def test_all_curated_packages_expose_command_and_library_help(self):
        for package in sorted(PACKAGES.iterdir()):
            if package.is_dir() and (package / "package.toml").is_file():
                add_package(self.project, str(package))
        with patch("memingo.terminal.available", return_value=True):
            results, failures = expose_project_packages(self.project)
        self.assertEqual(failures, [])
        expected = sum((p / "package.toml").is_file() for p in PACKAGES.iterdir() if p.is_dir())
        self.assertEqual(len(results), expected)
        self.assertEqual(len(list_apps()), expected)
        for result in results:
            name = result["name"]
            for command in result["commands"]:
                with self.subTest(package=name, command=command):
                    self.assertTrue(os.access(self.bin / command, os.X_OK))
                    if name == "mingoterm":
                        self.assertTrue((self.data / "applications/mgoa-mingoterm.desktop").exists())
                    elif name == "mingovm":
                        self.assertTrue((self.data / "applications/mgoa-mingovm.desktop").exists())
                        self.assertEqual(self.run_command(command,"--self-test").stdout.strip(),"based")
                    elif name == "hello-memes":
                        self.assertEqual(self.run_command(command).returncode, 0)
                    else:
                        p = self.run_command(command, "--help")
                        self.assertEqual(p.returncode, 0, p.stderr)
                        self.assertIn("Available rituals:", p.stdout)
                        # Filekit self_test writes a hidden fixture in cwd. Every library
                        # is exercised outside the package installation directory.
                        p = self.run_command(command, "self_test")
                        self.assertEqual((p.returncode, p.stdout.strip()), (0, "based"), p.stderr)

    def test_install_library_from_registry_with_empty_executables_metadata(self):
        archive = publish_package(PACKAGES / "randomkit", self.root / "dist")
        registry = self.root / "registry.json"
        registry.write_text(json.dumps({"approved": {"packages": {"randomkit": {
            "latest": "0.1.0", "type": "library", "executables": {},
            "versions": {"0.1.0": {"archive": archive.as_uri(),
                "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(), "executables": {}}}
        }}}}))
        self.assertEqual(mgoa_main(["install", "randomkit", "--registry", registry.as_uri()]), 0)
        self.assertEqual(self.run_command("randomkit", "roll", "1").stdout.strip(), "1")

    def test_install_library_directly_and_update(self):
        installed = install_app(str(PACKAGES / "stringkit"))
        command = installed["commands"][0]
        self.assertEqual(self.run_command(command, "slugify", "Hola Mundo").stdout.strip(), "hola-mundo")
        installed = install_app(str(PACKAGES / "stringkit"))
        self.assertEqual(installed["commands"], [command])

    def test_user_files_are_relative_to_cwd_not_package(self):
        installed = install_app(str(PACKAGES / "filekit"))
        command = installed["commands"][0]
        p = self.run_command(command, "write_json", "example.json", '{"answer":42}')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads((self.cwd / "example.json").read_text()), {"answer": 42})
        p = self.run_command(command, "read_json", "example.json")
        self.assertEqual(json.loads(p.stdout), {"answer": 42})
        self.assertNotEqual(self.run_command(command, "write_json", "../outside.json", "{}").returncode, 0)
        self.assertFalse((self.root / "outside.json").exists())

    def test_conflicting_library_command_uses_safe_alias(self):
        existing = self.bin / "randomkit"
        existing.write_text("existing command")
        existing.chmod(0o755)
        installed = install_app(str(PACKAGES / "randomkit"))
        self.assertEqual(installed["commands"], ["mgoa-randomkit"])
        self.assertEqual(existing.read_text(), "existing command")
        self.assertEqual(self.run_command("mgoa-randomkit", "roll", "1").stdout.strip(), "1")
        remove_app("randomkit")
        self.assertTrue(existing.exists())

    def test_existing_project_packages_can_be_exposed_offline(self):
        add_package(self.project, str(PACKAGES / "randomkit"))
        with patch("urllib.request.urlopen", side_effect=AssertionError("unexpected download")):
            self.assertEqual(mgoa_main(["expose", "randomkit", "--project", str(self.project)]), 0)
        self.assertEqual(self.run_command("randomkit", "roll", "1").stdout.strip(), "1")


class CLIAdapterTests(unittest.TestCase):
    def test_explicit_exports_help_no_execution_and_text_arguments(self):
        with tempfile.TemporaryDirectory() as td:
            entry = Path(td) / "main.mgo"
            entry.write_text('ritual private() { drop 0 }\nexport ritual echo(value) { drop value }\nexport vibe answer = 42\nspill "boot"')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(run_package_cli(entry, "demo", []), 0)
            self.assertIn("demo echo", out.getvalue())
            self.assertNotIn("private", out.getvalue())
            self.assertNotIn("boot", out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(run_package_cli(entry, "demo", ["echo", "--text", "true"]), 0)
            self.assertEqual(out.getvalue().splitlines(), ["boot", "true"])
