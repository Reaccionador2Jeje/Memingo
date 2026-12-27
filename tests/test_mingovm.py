"""MingoVM policy, real portable bytecode, native GUI and QEMU/QMP smoke tests."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from memingo import mgoa
from memingo.app_manager import doctor_apps, repair_apps
from memingo.bundle import build, run
from memingo.bytecode import VM
from memingo.host import app_storage, run as run_process

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "packages/mingovm"
SOURCE = (APP / "main.mgo").read_text()


def code(extra=""):
    # Running --self-test initializes the Memingo policy without opening a GUI.
    vm = VM(APP, program_arguments=["--self-test"])
    return vm.run(SOURCE + "\n" + extra)


class MingoVMTests(unittest.TestCase):
    def test_bundle_and_argument_forwarding(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "app.mgc"
            build(SOURCE, path)
            self.assertEqual(run(path, project_directory=APP, program_arguments=["--self-test"]), ["based"])
            self.assertIn("MingoVM", run(path, project_directory=APP, program_arguments=["--help"])[0])

    def test_six_architecture_presets_and_acceleration(self):
        out = code('''
vibe names = keys(architectures)
vibe i = 0
grind i < headcount(names) {
    vibe p = new_profile("Example","012345abcdef")
    p.arch = names[i]
    p.iso = "/tmp/install.iso"
    spill build_argv(p,"qemu-system-"+p.arch,"tcg","/tmp/mgo.sock")
    i = i+1
}
''')
        self.assertEqual(out[0], "based")
        self.assertEqual(len(out), 7)
        for name, line in zip(("x86_64","i386","aarch64","arm","riscv64","ppc64"),out[1:]):
            args = json.loads(line)
            self.assertEqual(args[0], "qemu-system-"+name)
            self.assertIn("tcg", args)
            self.assertIn("-qmp", args)
            self.assertTrue(any("install.iso" in arg for arg in args))
        out = code('vibe p = new_profile("VM","012345abcdef")\np.accel = "kvm"\nspill acceleration(p,"arm",based)\nspill validate({id:"bad"})')
        self.assertEqual(out[1], "")
        self.assertIn("Missing", out[2])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux MGOA bytecode app")
    def test_install_compiles_exec_repairs_and_keeps_user_disks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            import shlex
            runtime = bin_dir / "memingo"
            runtime.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + ' -m memingo "$@"\n')
            runtime.chmod(0o755)
            data = root / "data"
            env = {"MGOA_BIN_DIR":str(bin_dir), "XDG_DATA_HOME":str(data),
                   "PATH":str(bin_dir)+os.pathsep+os.environ.get("PATH",""),"PYTHONPATH":str(ROOT)}
            with patch.dict(os.environ,env):
                installed = mgoa.install_app(str(APP))
                cmd = bin_dir / "mingovm"
                self.assertIn("run-bytecode",cmd.read_text())
                compiled = data / "mgoa/apps/mingovm/0.1.0/.memingo/bytecode/mingovm.mgc"
                self.assertTrue(compiled.is_file())
                self.assertTrue(doctor_apps(["mingovm"])["healthy"])
                proc = subprocess.run([str(cmd),"--self-test"],cwd=root,text=True,capture_output=True,timeout=15)
                self.assertEqual(proc.returncode,0,proc.stderr)
                self.assertEqual(proc.stdout.strip(),"based")
                compiled.unlink()
                self.assertFalse(doctor_apps(["mingovm"])["healthy"])
                self.assertEqual(repair_apps(["mingovm"])[0]["status"],"repaired")
                self.assertTrue(compiled.exists())
                disk = data / "mingovm/test.qcow2"
                disk.parent.mkdir()
                disk.write_bytes(b"do-not-delete")
                self.assertTrue(installed["icons"])
                mgoa.remove_app("mingovm")
                self.assertEqual(disk.read_bytes(),b"do-not-delete")
                self.assertFalse(cmd.exists())

    def test_process_argv_no_shell_and_storage(self):
        args = [sys.executable,"-c","import sys; print(sys.argv[1])","a; echo injected"]
        self.assertEqual(run_process(args)["out"].strip(),"a; echo injected")
        if not sys.platform.startswith("linux"):
            return
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,{"XDG_DATA_HOME":td,"XDG_RUNTIME_DIR":td}):
            state = app_storage("test-manager")
            self.assertTrue(state["write"]("state.json", [{"name":"test"}])["ok"])
            self.assertEqual(state["read"]("state.json",[])["value"],[{"name":"test"}])
            self.assertFalse(state["write"]("../escape.json",{})["ok"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux QEMU")
    def test_real_qemu_headless_qmp_and_qcow2(self):
        qemu = shutil.which("qemu-system-x86_64")
        image = shutil.which("qemu-img")
        if not qemu or not image:
            self.skipTest("QEMU is not installed")
        with tempfile.TemporaryDirectory(prefix="mgvm-") as td:
            socket_path = str(Path(td) / "q.sock")
            disk = str(Path(td)/"disk.qcow2")
            create = run_process([image,"create","-f","qcow2",disk,"16M"])
            self.assertTrue(create["ok"],create)
            script = f'''
vibe p = new_profile("Smoke","012345abcdef")
p.display = "none"
p.ram = 128
p.disk = {json.dumps(disk)}
p.network = cringe
spill build_argv(p,{json.dumps(qemu)},"tcg",{json.dumps(socket_path)})
'''
            args = json.loads(code(script)[1])
            proc = subprocess.Popen(args+["-S"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic()+10
                while not Path(socket_path).exists() and proc.poll() is None and time.monotonic()<deadline:
                    time.sleep(.05)
                if proc.poll() is not None:
                    self.fail(proc.stderr.read().decode("utf-8","replace"))
                self.assertTrue(Path(socket_path).exists(),"QEMU socket missing")
                time.sleep(.15)
                command = lambda name: json.loads(code(f'spill qmp({json.dumps(socket_path)},{json.dumps(name)},{{}})')[1])
                r = command("query-status")
                self.assertTrue(r["ok"],r)
                self.assertIn(r["value"]["status"],("prelaunch","paused"))
                self.assertTrue(command("cont")["ok"])
                self.assertTrue(command("stop")["ok"])
                self.assertEqual(command("query-status")["value"]["status"],"paused")
                command("quit")
                proc.wait(timeout=10)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                proc.stderr.close()
            snapshot = run_process([image,"snapshot","-c","smoke",disk])
            self.assertTrue(snapshot["ok"],snapshot)
            listed = run_process([image,"snapshot","-l",disk])
            self.assertIn("smoke",listed["out"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux cross-architecture QEMU")
    def test_cross_architecture_engines_when_installed(self):
        available = [arch for arch in ("i386","aarch64","arm","riscv64","ppc64") if shutil.which("qemu-system-"+arch)]
        if not available:
            self.skipTest("Additional QEMU engines not installed")
        for arch in available:
            with self.subTest(arch=arch), tempfile.TemporaryDirectory(prefix="mgvm-") as td:
                socket_path = str(Path(td)/"q.sock")
                args = json.loads(code(f'''vibe p = new_profile("Smoke","012345abcdef")
p.arch = "{arch}"
p.display = "none"
p.ram = 512
p.network = cringe
spill build_argv(p,"qemu-system-{arch}","tcg",{json.dumps(socket_path)})
''')[1])
                proc = subprocess.Popen(args+["-S"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                try:
                    deadline = time.monotonic()+10
                    while not Path(socket_path).exists() and proc.poll() is None and time.monotonic()<deadline:
                        time.sleep(.1)
                    if proc.poll() is not None:
                        self.fail(proc.stderr.read().decode("utf-8","replace"))
                    self.assertTrue(Path(socket_path).exists(),arch)
                    time.sleep(.1)
                    reply = json.loads(code(f'spill qmp({json.dumps(socket_path)},"query-status",{{}})')[1])
                    self.assertTrue(reply["ok"],reply)
                    code(f'spill qmp({json.dumps(socket_path)},"quit",{{}})')
                    proc.wait(timeout=10)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=5)
                    proc.stderr.close()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux native GUI")
    def test_native_manager_builds_window_and_selects_profile(self):
        try:
            import tkinter as tk
        except ImportError:
            self.skipTest("Tk unavailable")
        try:
            probe = tk.Tk()
            probe.destroy()
        except tk.TclError:
            self.skipTest("Display unavailable")
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,{"XDG_DATA_HOME":td,"XDG_RUNTIME_DIR":td}):
            vm = VM(APP,program_arguments=["--self-test"])
            gui = vm.interpreter.global_environment.get("gui")
            original = gui["window"]
            inspected = []
            def window(*args):
                result = original(*args)
                root = tk._default_root
                def inspect():
                    try:
                        state = vm.interpreter.global_environment.get("ui")
                        inspected.extend([state["name"]["get"](),state["arch"]["get"](),
                                          state["ram"]["get"](),state["table"]["selected"]()])
                        screenshot = os.environ.get("MINGOVM_SCREENSHOT")
                        if screenshot:
                            import gi
                            gi.require_version("Gdk","3.0")
                            from gi.repository import Gdk
                            Gdk.init_check([])
                            root.update_idletasks()
                            img = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(),
                                root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height())
                            if img:
                                img.savev(screenshot,"png",[],[])
                    finally:
                        root.destroy()
                root.after(400,inspect)
                return result
            gui["window"] = window
            vm.run(SOURCE+'''
datastore = storage.app("mingovm-test")
profiles = [new_profile("Demo VM","012345abcdef")]
show_window()
''')
            self.assertEqual(inspected,["Demo VM","x86_64","1024",0])


if __name__ == "__main__":
    unittest.main()
