"""Native OS capabilities for explicitly executed desktop applications.

These are general-purpose APIs, not QEMU bindings. Programs installed from
untrusted sources must not be executed: process access is user-level access.
"""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import tempfile

MAX_TEXT = 2 * 1024 * 1024


def _argv(args):
    if not isinstance(args, list) or not args or len(args) > 256 or not all(
            isinstance(x, str) and "\x00" not in x and len(x) <= 32768 for x in args):
        raise ValueError("Expected a nonempty argv list of strings")
    return args


def _result(ok, error="", **fields):
    return {"ok": ok, "error": error, **fields}


def run(args, timeout=20):
    try:
        argv = _argv(args)
        timeout = float(timeout)
        if not 0.1 <= timeout <= 120:
            raise ValueError("Process timeout must be 0.1 to 120 seconds")
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                               timeout=timeout, shell=False)
            out.seek(0)
            err.seek(0)
            stdout = out.read(MAX_TEXT).decode("utf-8", "replace")
            stderr = err.read(MAX_TEXT).decode("utf-8", "replace")
        return _result(p.returncode == 0, stderr if p.returncode else "", code=p.returncode, out=stdout, err=stderr)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return _result(False, str(exc), code=-1, out="", err="")


def start(args, log=""):
    try:
        argv = _argv(args)
        if log and not isinstance(log, str):
            raise ValueError("Log path must be text")
        # Explicitly selected log file, never a shell string. Redirect both
        # streams so an unattended program cannot deadlock on a full pipe.
        with open(log, "ab") if log else open(os.devnull, "wb") as output:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                 shell=False, start_new_session=True)
        def stop(force=False):
            if p.poll() is None:
                try:
                    p.kill() if force else p.terminate()
                except ProcessLookupError:
                    pass
            return True
        return _result(True, pid=p.pid, poll=p.poll, running=lambda: p.poll() is None,
                       terminate=lambda: stop(), kill=lambda: stop(True))
    except (OSError, ValueError) as exc:
        return _result(False, str(exc), pid=0)


def _private_dir(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Unsafe application directory")
    if hasattr(os, "getuid"):
        st = path.stat()
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError(f"Application directory must be private (mode 0700): {path}")
    return path


def app_storage(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", name):
        raise ValueError("Invalid application storage name")
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share").expanduser().resolve()
    root = _private_dir(data / name)
    runtime_home = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_home:
        runtime = _private_dir(Path(runtime_home) / name)
    else:
        base = _private_dir(Path(tempfile.gettempdir()) / ("memingo-" + str(os.getuid() if hasattr(os, "getuid") else os.getpid())))
        runtime = _private_dir(base / name)

    def target(base, relative):
        if not isinstance(relative, str) or not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
            raise ValueError("Application storage paths must be relative")
        candidate = base / relative
        if base not in candidate.resolve().parents or any(
                p.is_symlink() for p in (candidate, *candidate.parents) if base in p.parents):
            raise ValueError("Unsafe application storage path")
        return candidate

    def read_json(relative, default):
        try:
            path = target(root, relative)
            if not path.exists():
                return _result(True, value=default)
            with path.open("rb") as stream:
                content = stream.read(MAX_TEXT + 1)
            if len(content) > MAX_TEXT:
                raise ValueError("Application JSON exceeds size limit")
            return _result(True, value=json.loads(content))
        except (OSError, ValueError) as exc:
            return _result(False, str(exc), value=default)

    def write_json(relative, value):
        tmp = None
        try:
            path = target(root, relative)
            content = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2).encode()
            if len(content) > MAX_TEXT:
                raise ValueError("Application JSON exceeds size limit")
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, filename = tempfile.mkstemp(prefix=".memingo-", dir=path.parent)
            tmp = Path(filename)
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
            tmp.replace(path)
            return _result(True)
        except (OSError, ValueError, TypeError) as exc:
            return _result(False, str(exc))
        finally:
            if tmp and tmp.exists():
                tmp.unlink()

    def tail(relative, limit=65536):
        try:
            limit = max(1, min(int(limit), MAX_TEXT))
            path = target(root, relative)
            with path.open("rb") as stream:
                stream.seek(max(0, path.stat().st_size - limit))
                return stream.read(limit).decode("utf-8", "replace")
        except (OSError, ValueError):
            return ""

    # Lifetime lock. The descriptor remains owned by this handle and is
    # automatically released by the OS on application exit.
    lock_handle = None
    def lock():
        nonlocal lock_handle
        if lock_handle is not None:
            return True
        try:
            import fcntl
            fd = os.open(target(root, ".lock"), os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                return False
            lock_handle = os.fdopen(fd, "rb")
            return True
        except (OSError, ImportError):
            return False

    def clear_socket(relative):
        import errno
        import stat
        try:
            path = target(runtime, relative)
            if not path.exists():
                return True
            info = path.lstat()
            if not stat.S_ISSOCK(info.st_mode):
                return False
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(0.3)
                try:
                    conn.connect(str(path))
                    return False
                except OSError as exc:
                    if exc.errno != errno.ECONNREFUSED:
                        return False
            if path.lstat().st_ino == info.st_ino:
                path.unlink()
                return True
        except OSError:
            return False
        return False

    return {"path": lambda relative: str(target(root, relative)),
            "runtime": lambda relative: str(target(runtime, relative)),
            "read": read_json, "write": write_json, "tail": tail, "lock": lock, "clear_socket": clear_socket,
            "root": str(root)}


def unix_connect(path, timeout=1):
    connection = None
    try:
        if not isinstance(path, str) or not Path(path).is_absolute() or "\x00" in path:
            raise ValueError("Expected an absolute Unix socket path")
        if not 0.1 <= float(timeout) <= 10:
            raise ValueError("Invalid socket timeout")
        connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        connection.settimeout(float(timeout))
        connection.connect(path)
        stream = connection.makefile("rb")
        def receive():
            try:
                data = stream.readline(MAX_TEXT+1)
                if not data or len(data) > MAX_TEXT:
                    return _result(False, "Socket closed or line too long", text="")
                return _result(True, text=data.decode("utf-8"))
            except (OSError, UnicodeError, ValueError) as exc:
                return _result(False, str(exc), text="")
        def send(text):
            try:
                if not isinstance(text, str) or "\n" in text or "\r" in text or len(text.encode()) > MAX_TEXT:
                    raise ValueError("Expected a single line")
                connection.sendall(text.encode("utf-8") + b"\r\n")
                return _result(True)
            except (OSError, ValueError) as exc:
                return _result(False, str(exc))
        def close():
            stream.close()
            connection.close()
            return True
        return _result(True, read=receive, send=send, close=close)
    except (OSError, ValueError, AttributeError) as exc:
        if connection is not None:
            connection.close()
        return _result(False, str(exc))


def namespaces():
    return {
        "process": {"which": lambda name: shutil.which(name) or "", "run": run, "start": start},
        "storage": {"app": app_storage},
        "ipc": {"unix": unix_connect},
        "host": {"arch": platform.machine, "cpus": lambda: os.cpu_count() or 1,
                 "is_file": lambda path: Path(path).is_file(), "exists": lambda path: Path(path).exists(),
                 "read_write": lambda path: os.access(path, os.R_OK | os.W_OK),
                 "home": lambda: str(Path.home())},
    }
