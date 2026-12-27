"""Project icon compiler, desktop integration, rollback and GUI identity."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import zlib

from memingo import mgoa
from memingo.__main__ import main
from memingo.app_manager import doctor_apps, repair_apps
from memingo.icons import (SIZES, app_identity, compile_icon, manifest_icon, read_icon,
                           _png_dimensions, PNG_SIGNATURE)
from memingo.interpreter import execute

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 32"><rect width="48" height="32" fill="#387944"/></svg>'
ROOT = Path(__file__).resolve().parents[1]


def png():
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content) & 0xffffffff)
    return PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 6, 0, 0, 0)) + chunk(
        b"IDAT", zlib.compress((b"\0" + b"\x22\x99\x55\xff" * 16) * 16)) + chunk(b"IEND", b"")


class IconTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "app"
        self.project.mkdir()
        self.artwork = self.project / "art.svg"
        self.artwork.write_text(SVG)
        self.manifest = self.project / "package.toml"
        self.manifest.write_text('[package]\nname="icon-demo"\nversion="0.1.0"\ntype="application"\n'
                                 '[executables]\nicon-demo="main.mgo"\n'
                                 '[desktop]\nname="Icon demo"\nexec="icon-demo"\nicon="art.svg"\n')
        (self.project / "main.mgo").write_text("spill gui.app_icon()\n")

    def test_svg_static_validation_and_manifest_identity(self):
        self.assertEqual(app_identity(self.project)[0], "mgoa-icon-demo")
        self.assertEqual(execute("spill gui.app_icon()", project_directory=self.project), [str(self.artwork.resolve())])
        for content in ('<svg/>', SVG.replace("</svg>", "<script>oops</script></svg>"),
                        SVG.replace("</svg>", '<use href="file:///etc/passwd"/></svg>'),
                        SVG.replace("</svg>", '<path fill="url(https://example.org/a.svg)"/></svg>'),
                        '<!DOCTYPE svg [<!ENTITY x "boom">]>' + SVG,
                        SVG.replace("0 0 48 32", "0 0 -1 32")):
            with self.subTest(content=content):
                self.artwork.write_text(content)
                with self.assertRaises(ValueError):
                    read_icon(self.project, "art.svg")
        self.artwork.write_text(SVG)
        for path in ("../app/art.svg", str(self.artwork), "dist/art.svg", "missing.png"):
            with self.assertRaises(ValueError):
                read_icon(self.project, path)

    def test_png_validation_and_optional_renderer_fallback(self):
        path = self.project / "art.png"
        path.write_bytes(png())
        icon = read_icon(self.project, "art.png")
        self.assertEqual(icon.dimensions, (16, 16))
        with patch("memingo.icons._render", return_value=None):
            files, note = compile_icon("icon-demo", icon)
            self.assertEqual(files, {"hicolor/16x16/apps/mgoa-icon-demo.png": png()})
            self.assertTrue(note)
            files, note = compile_icon("icon-demo", read_icon(self.project, "art.svg"))
            self.assertEqual(set(files), {"hicolor/scalable/apps/mgoa-icon-demo.svg"})
        path.write_bytes(png()[:-1])
        with self.assertRaises(ValueError):
            read_icon(self.project, "art.png")

    def test_actual_rasterization_dimensions(self):
        icon = read_icon(self.project, "art.svg")
        files, note = compile_icon("icon-demo", icon)
        if note:
            self.skipTest("Native optional icon compiler unavailable")
        for size in SIZES:
            self.assertEqual(_png_dimensions(files[f"hicolor/{size}x{size}/apps/mgoa-icon-demo.png"]), (size, size))

    def test_build_and_publish_package_validate_icon_and_include_source(self):
        dist = self.root / "build"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["run", str(self.project)]), 0)
            self.assertEqual(main(["icon", "check", str(self.project)]), 0)
            self.assertEqual(main(["icon", "build", str(self.project), "-o", str(dist)]), 0)
            self.assertTrue((dist / "hicolor/scalable/apps/mgoa-icon-demo.svg").is_file())
            self.assertEqual(main(["build", str(self.project), "-o", str(dist)]), 0)
            with zipfile.ZipFile(dist / "icon-demo.zip") as bundle:
                self.assertEqual(bundle.read("art.svg"), SVG.encode())
            path = mgoa.publish_package(self.project, self.root / "publish")
            with zipfile.ZipFile(path) as bundle:
                self.assertEqual(bundle.read("art.svg"), SVG.encode())
            self.artwork.unlink()
            self.assertEqual(main(["icon", "check", str(self.project)]), 1)
            self.assertEqual(main(["check", str(self.project)]), 1)
            with self.assertRaisesRegex(mgoa.PackageError, "icon"):
                mgoa.publish_package(self.project, self.root / "publish")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux integration")
    def test_install_repair_upgrade_remove_and_isolation(self):
        bin_dir, data = self.root / "bin", self.root / "data"
        bin_dir.mkdir()
        runtime = bin_dir / "memingo"
        import shlex
        runtime.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + ' -m memingo "$@"\n')
        runtime.chmod(0o755)
        env = {"XDG_DATA_HOME": str(data), "MGOA_BIN_DIR": str(bin_dir),
               "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""), "PYTHONPATH": str(ROOT)}
        with patch.dict(os.environ, env):
            result = mgoa.install_app(str(self.project))
            desktop = Path(result["desktop"])
            self.assertIn("Icon=mgoa-icon-demo", desktop.read_text())
            paths = [Path(p) for p in result["icons"]]
            self.assertTrue(paths and all(p.exists() for p in paths))
            actual = subprocess.run([str(bin_dir / "icon-demo")], cwd=self.root,
                                    text=True, capture_output=True, timeout=15)
            self.assertEqual(actual.returncode, 0, actual.stderr)
            self.assertEqual(Path(actual.stdout.strip()), data / "mgoa/apps/icon-demo/0.1.0/art.svg")
            self.assertTrue(doctor_apps(["icon-demo"])["healthy"])
            paths[0].unlink()
            self.assertFalse(doctor_apps(["icon-demo"])["healthy"])
            self.assertEqual(repair_apps(["icon-demo"])[0]["status"], "repaired")
            self.assertTrue(doctor_apps(["icon-demo"])["healthy"])
            # New artwork replaces the stable theme icon; rollback must restore it.
            before = {p: p.read_bytes() for p in paths}
            self.artwork.write_text(SVG.replace("#387944", "#aa5444"))
            self.manifest.write_text(self.manifest.read_text().replace("0.1.0", "0.2.0"))
            write = mgoa._atomic_file
            failed = False
            def fail_once(path, content, mode=0o644):
                nonlocal failed
                if path.name == "installed.json" and not failed:
                    failed = True
                    raise OSError("simulated")
                return write(path, content, mode)
            with patch("memingo.mgoa._atomic_file", side_effect=fail_once):
                with self.assertRaisesRegex(mgoa.PackageError, "rolled back"):
                    mgoa.install_app(str(self.project))
            self.assertEqual({p: p.read_bytes() for p in paths}, before)
            mgoa.install_app(str(self.project))
            self.assertNotEqual(paths[0].read_bytes(), before[paths[0]])
            # Changing to a CLI-only app removes all of its icon assets.
            self.manifest.write_text(self.manifest.read_text().split("[desktop]")[0].replace("0.2.0", "0.3.0"))
            mgoa.install_app(str(self.project))
            self.assertFalse(desktop.exists())
            self.assertFalse(any(p.exists() for p in paths))
            mgoa.remove_app("icon-demo")
            # Existing unrelated icon blocks a fresh installation.
            self.manifest.write_text(self.manifest.read_text() + '[desktop]\nexec="icon-demo"\nicon="art.svg"\n')
            foreign = data / "icons/hicolor/scalable/apps/mgoa-icon-demo.svg"
            foreign.parent.mkdir(parents=True, exist_ok=True)
            foreign.write_text("unrelated")
            with self.assertRaisesRegex(mgoa.PackageError, "another program"):
                mgoa.install_app(str(self.project))
            self.assertEqual(foreign.read_text(), "unrelated")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux native Tk")
    def test_real_tk_window_icon_if_display_available(self):
        try:
            import tkinter as tk
        except ImportError:
            self.skipTest("Tk unavailable")
        try:
            probe = tk.Tk()
            probe.destroy()
        except tk.TclError:
            self.skipTest("Graphical display unavailable")
        from memingo.gui import namespace
        path = self.project / "art.png"
        path.write_bytes(png())
        self.manifest.write_text(self.manifest.read_text().replace("art.svg", "art.png"))
        window = namespace(lambda fn, args: fn(*args), self.project)["window"]("Icon test", 300, 200)
        try:
            root = tk._default_root
            self.assertEqual(root._memingo_icon.width(), 16)
            self.assertTrue(window["set_icon"]("art.png"))
        finally:
            window["close"]()


if __name__ == "__main__":
    unittest.main()
