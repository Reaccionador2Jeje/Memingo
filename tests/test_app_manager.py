"""Registry install, update, offline repair, and transactional rollback."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from memingo import mgoa
from memingo.app_manager import doctor_apps, install_catalog, repair_apps, upgrade_apps

ROOT = Path(__file__).resolve().parents[1]

@unittest.skipUnless(sys.platform.startswith("linux"), "Linux app lifecycle")
class AppManagerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.data = self.root / "data"
        self.store = self.data / "mgoa/apps"
        self.registry = self.root / "registry.json"
        runtime = self.bin / "memingo"
        runtime.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + ' -m memingo "$@"\n')
        runtime.chmod(0o755)
        env = patch.dict(os.environ, {"MGOA_BIN_DIR": str(self.bin),
            "XDG_DATA_HOME": str(self.data), "XDG_CONFIG_HOME": str(self.root / "config"),
            "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""), "PYTHONPATH": str(ROOT)})
        env.start()
        self.addCleanup(env.stop)

    def release(self, package):
        manifest = mgoa._load_toml(package / "package.toml")
        version = manifest["package"]["version"]
        archive = mgoa.publish_package(package, self.root / "dist")
        return {"latest": version, "executables": manifest.get("executables", {}),
                "versions": {version: {"archive": archive.as_uri(),
                    "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}}}

    def write_registry(self, approved, community=None):
        self.registry.write_text(json.dumps({"approved": {"packages": approved}, "packages": community or {}}))

    def package(self, name, version, number):
        path = self.root / (name + "-" + version)
        path.mkdir()
        (path / "package.toml").write_text(f'[package]\nname="{name}"\nversion="{version}"\n')
        (path / "main.mgo").write_text(f"ritual value() {{ drop {number} }}\n")
        return path

    def record(self, name):
        return json.loads((self.store / name / "installed.json").read_text())

    def command(self, name, *args):
        result = subprocess.run([str(self.bin / name), *args], cwd=self.root,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_catalog_installs_all_approved_and_excludes_community(self):
        approved = {p.name: self.release(p) for p in sorted((ROOT / "packages").iterdir())
                    if (p / "package.toml").exists()}
        self.write_registry(approved, {"community-demo": self.release(self.package("community-demo", "0.1.0", 5))})
        with patch("memingo.terminal.available", return_value=True):
            results = install_catalog(self.registry.as_uri())
            self.assertEqual({r["name"] for r in results if r["status"] == "installed"}, set(approved), results)
            report = doctor_apps()
        self.assertTrue(report["healthy"], report)
        self.assertFalse((self.bin / "community-demo").exists())
        self.assertEqual(self.command("randomkit", "roll", "1"), "1")
        self.assertIn("usage: mingoterm", self.command("mingoterm", "--help"))
        self.assertTrue((self.data / "applications/mgoa-mingoterm.desktop").exists())
        self.assertEqual(self.record("randomkit")["source"]["registry"], self.registry.as_uri())

    def test_upgrade_and_no_downgrade_or_local_replacement(self):
        first = self.package("demo-managed", "0.1.0", 1)
        second = self.package("demo-managed", "0.2.0", 2)
        local = self.package("demo-local", "0.1.0", 9)
        old, new = self.release(first), self.release(second)
        self.write_registry({"demo-managed": old, "demo-local": self.release(local)})
        mgoa.install_app("demo-managed", self.registry.as_uri())
        mgoa.install_app(str(local))
        self.assertEqual(self.command("demo-managed", "value"), "1")
        self.write_registry({"demo-managed": new, "demo-local": self.release(local)})
        results = {r["name"]: r for r in upgrade_apps()}
        self.assertEqual(results["demo-managed"]["status"], "upgraded")
        self.assertEqual(results["demo-local"]["status"], "skipped")
        self.assertEqual(self.command("demo-managed", "value"), "2")
        self.assertEqual(self.command("demo-local", "value"), "9")
        results = {r["name"]: r for r in install_catalog(self.registry.as_uri())}
        self.assertEqual(results["demo-local"]["status"], "skipped")
        self.write_registry({"demo-managed": old})
        self.assertEqual(upgrade_apps(["demo-managed"])[0]["status"], "error")
        self.assertEqual(self.command("demo-managed", "value"), "2")

    def test_offline_repair_restores_missing_entry_and_refuses_modified_payload(self):
        self.write_registry({"mingoterm": self.release(ROOT / "packages/mingoterm")})
        with patch("memingo.terminal.available", return_value=True):
            mgoa.install_app("mingoterm", self.registry.as_uri())
            before = self.record("mingoterm")
            desktop = Path(before["desktop"])
            desktop.unlink()
            (self.bin / "mingoterm").unlink()
            self.assertFalse(doctor_apps(["mingoterm"])["healthy"])
            with patch("urllib.request.urlopen", side_effect=AssertionError("repair must be offline")):
                self.assertEqual(repair_apps(["mingoterm"])[0]["status"], "repaired")
            self.assertTrue(doctor_apps(["mingoterm"])["healthy"])
        after = self.record("mingoterm")
        self.assertEqual(before["source"], after["source"])
        self.assertEqual(before["sha256"], after["sha256"])
        self.assertTrue(desktop.is_file())
        self.assertIn("usage: mingoterm", self.command("mingoterm", "--help"))
        (self.store / "mingoterm" / after["version"] / "main.mgo").write_text("spill 999")
        self.assertFalse(doctor_apps(["mingoterm"])["healthy"])
        self.assertEqual(repair_apps(["mingoterm"])[0]["status"], "error")

    def test_same_version_install_rolls_back_when_record_write_fails(self):
        pkg = self.package("demo-rollback", "0.1.0", 1)
        mgoa.install_app(str(pkg))
        prior = self.record("demo-rollback")
        wrapper = (self.bin / "demo-rollback").read_bytes()
        (pkg / "main.mgo").write_text("ritual value() { drop 2 }")
        actual = mgoa._atomic_file
        failed = False
        def fail_once(path, content, mode=0o644):
            nonlocal failed
            if path.name == "installed.json" and not failed:
                failed = True
                raise OSError("simulated write failure")
            return actual(path, content, mode)
        with patch("memingo.mgoa._atomic_file", side_effect=fail_once):
            with self.assertRaisesRegex(mgoa.PackageError, "rolled back"):
                mgoa.install_app(str(pkg))
        self.assertEqual(self.record("demo-rollback"), prior)
        self.assertEqual((self.bin / "demo-rollback").read_bytes(), wrapper)
        self.assertEqual(self.command("demo-rollback", "value"), "1")

if __name__ == "__main__":
    unittest.main()
