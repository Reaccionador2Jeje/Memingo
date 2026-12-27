"""MingoTerm app and generic executable/desktop lifecycle regressions."""
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from memingo.__main__ import main
from memingo.interpreter import execute, RuntimeErrorMemingo
from memingo.mgoa import install_app, remove_app, list_apps, publish_package, add_package
from memingo.terminal import normalize_options, load_settings, save_settings, resolve_shell

PACKAGE = Path(__file__).resolve().parents[1] / "packages" / "mingoterm"


class MingoTermTests(unittest.TestCase):
    def test_application_calls_native_bridge_with_policy_and_arguments(self):
        with patch("memingo.terminal.launch", return_value=True) as launch:
            self.assertEqual(main(["run", str(PACKAGE / "cli.mgo"), "--shell", "/bin/bash"]), 0)
            profile, args = launch.call_args.args
            self.assertEqual(profile["title"], "MingoTerm")
            self.assertEqual(profile["scrollback"], 12000)
            self.assertEqual(args, ["--shell", "/bin/bash"])
        self.assertEqual(main(["check", str(PACKAGE)]), 0)

    def test_default_catalog_falls_back_to_versioned_curated_registry(self):
        from memingo import mgoa
        stale = {"approved": {"packages": {"old": {"latest": "0.1.0"}}}}
        fresh = {"approved": {"packages": {"mingoterm": {"latest": "0.1.0"}}}}
        with patch("memingo.mgoa._load_registry", side_effect=[stale, fresh]):
            url, packages, approved = mgoa._catalog(mgoa.DEFAULT_REGISTRY, "mingoterm")
            self.assertEqual(url, mgoa.CURATED_RAW_INDEX)
            self.assertIn("mingoterm", packages)
            self.assertTrue(approved)

    def test_local_relative_import_is_confined_to_project(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "app"
            root.mkdir()
            (parent / "outside.mgo").write_text('spill "bad"')
            (root / "helper.mgo").write_text("ritual value() { drop 42 }")
            self.assertEqual(execute('borrow "./helper.mgo" as h\nspill h.value()', project_directory=root), ["42"])
            with self.assertRaises(RuntimeErrorMemingo):
                execute('borrow "./../outside.mgo"', project_directory=root)

    def test_settings_roundtrip_and_id_validation(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"XDG_CONFIG_HOME": td}):
            settings = normalize_options({"id": "mingoterm", "theme": "Green"})
            save_settings(settings)
            self.assertEqual(load_settings(normalize_options({"id": "mingoterm"}))["theme"], "Green")
            self.assertTrue((Path(td) / "mingoterm" / "settings.json").is_file())
        with self.assertRaises(ValueError):
            normalize_options({"id": "../escape"})
        with self.assertRaises(ValueError):
            normalize_options({"theme": "unknown"})

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux desktop entry")
    def test_install_archive_creates_executable_icon_menu_and_removes_them(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bin_home, data_home = root / "bin", root / "data"
            bin_home.mkdir()
            runtime = bin_home / "memingo"
            runtime.write_text("#!/bin/sh\nexec " + __import__("shlex").quote(sys.executable)
                               + " -m memingo \"$@\"\n")
            runtime.chmod(0o755)
            env = {"XDG_DATA_HOME": str(data_home), "MGOA_BIN_DIR": str(bin_home),
                   "PATH": str(bin_home) + os.pathsep + os.environ.get("PATH", ""),
                   "PYTHONPATH": str(PACKAGE.parents[1])}
            archive = publish_package(PACKAGE, root / "dist")
            with patch.dict(os.environ, env), patch("memingo.terminal.available", return_value=False):
                result = install_app(str(archive))
                wrapper = bin_home / "mingoterm"
                desktop = data_home / "applications" / "mgoa-mingoterm.desktop"
                self.assertTrue(os.access(wrapper, os.X_OK))
                self.assertTrue(desktop.is_file())
                validator = shutil.which("desktop-file-validate")
                if validator:
                    validation = subprocess.run([validator, str(desktop)], text=True, capture_output=True)
                    self.assertEqual(validation.returncode, 0, validation.stdout + validation.stderr)
                text = desktop.read_text()
                self.assertIn(f'Exec="{wrapper}"', text)
                self.assertIn("Terminal=false", text)
                self.assertIn("Categories=System;TerminalEmulator;", text)
                icon = next(line.split("=", 1)[1] for line in text.splitlines() if line.startswith("Icon="))
                self.assertTrue(Path(icon).is_file())
                self.assertTrue(result["warnings"])
                self.assertEqual(list_apps()[0]["name"], "mingoterm")
                # General launcher: real installed executable from an unrelated directory.
                app = root / "echoapp"
                app.mkdir()
                (app / "package.toml").write_text('[package]\nname="echoapp"\nversion="0.1.0"\n[executables]\nechoapp="main.mgo"\n')
                (app / "main.mgo").write_text("spill program_args()")
                install_app(str(app))
                p = subprocess.run([str(bin_home / "echoapp"), "--hello", "a b"], cwd=root,
                                   text=True, capture_output=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(json.loads(p.stdout), ["--hello", "a b"])
                remove_app("echoapp")
                remove_app("mingoterm")
                self.assertFalse(wrapper.exists())
                self.assertFalse(desktop.exists())
                self.assertFalse(Path(icon).exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux installer")
    def test_real_installer_and_registered_mingoterm_command(self):
        # Reproduce a fresh user install, with an unrelated current directory.
        # The --help path traverses the actual Memingo import and native bridge
        # but requires neither a display nor installed GTK libraries.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bin_dir, data = root / "bin", root / "data"
            env = {**os.environ, "HOME": td, "XDG_DATA_HOME": str(data),
                   "MEMINGO_INSTALL_DIR": str(data / "memingo"),
                   "MEMINGO_BIN_DIR": str(bin_dir), "MGOA_BIN_DIR": str(bin_dir),
                   "MEMINGO_PYTHON": sys.executable, "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", "")}
            env.pop("PYTHONPATH", None)
            installed = subprocess.run(["sh", str(PACKAGE.parents[1] / "scripts/install.sh")],
                                       cwd=root, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(installed.returncode, 0, installed.stderr)
            result = subprocess.run([str(bin_dir / "mgoa"), "install-app", str(PACKAGE)],
                                    cwd=root, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            launch = subprocess.run([str(bin_dir / "mingoterm"), "--help"], cwd=root,
                                    env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(launch.returncode, 0, launch.stderr)
            self.assertIn("usage: mingoterm", launch.stdout)
            self.assertIn("--working-directory", launch.stdout)
            self.assertTrue((data / "applications/mgoa-mingoterm.desktop").is_file())

    @unittest.skipUnless(sys.platform.startswith("linux"), "GTK terminal backend")
    def test_native_window_when_display_and_vte_are_available(self):
        try:
            from memingo.terminal import _gtk, create_application
            Gtk, Gdk, GLib, Vte, Pango = _gtk()
            ready, _ = Gtk.init_check([])
        except (ImportError, ValueError):
            self.skipTest("GTK/VTE introspection unavailable")
        if not ready:
            self.skipTest("No graphical display")
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"XDG_CONFIG_HOME": td}):
            app = create_application(normalize_options({"id": "mingoterm-test"}), td, "/bin/sh")
            try:
                self.assertEqual(app.notebook.get_n_pages(), 1)
                self.assertTrue(app.panes[app.active()]["alive"])
                app.new_tab()
                self.assertEqual(app.notebook.get_n_pages(), 2)
                app.split(Gtk.Orientation.HORIZONTAL)
                self.assertEqual(len(app.panes), 3)
                self.assertTrue(all(info["alive"] for info in app.panes.values()))
            finally:
                app.window.destroy()


if __name__ == "__main__":
    unittest.main()
