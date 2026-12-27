"""Headless, local-only MingoTerm profiles, connections and command library.

Nothing in this module starts a command or a network connection. The native
terminal explicitly launches validated argv when the user requests a session.
"""
import ipaddress
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import tempfile

DEFAULT_PROFILE = "Default"
MAX_ITEMS = 64
MAX_RECENT = 12
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()\-]{0,63}")
BUILTIN_PROFILES = {
    "Development": {"theme": "Ocean", "font": "Monospace 11", "shell": "", "cwd": ""},
    "Retro": {"theme": "Green", "font": "Monospace 12", "shell": "", "cwd": ""},
}
BUILTIN_SNIPPETS = {
    "Current directory": "pwd",
    "List files": "ls -lah",
    "Disk space": "df -h",
    "Memory usage": "free -h",
    "Git status": "git status --short",
    "Memingo version": "memingo --version",
    "Installed MGOA packages": "mgoa apps",
    "MGOA diagnostics": "mgoa doctor",
    "Memingo diagnostics": "memingo doctor",
    "Process monitor": "top",
    "System information": "uname -a",
}


def item_name(value):
    if not isinstance(value, str) or not NAME.fullmatch(value.strip()):
        raise ValueError("Name must be 1–64 letters, digits, spaces, dots, underscores or dashes")
    return value.strip()


def clean_text(value, *, maximum=4096, required=False):
    if not isinstance(value, str) or len(value) > maximum or any(c in value for c in "\x00\r\n"):
        raise ValueError("Invalid text field")
    if required and not value.strip():
        raise ValueError("A required field is empty")
    return value.strip()


def normalize_profile(value, themes):
    if not isinstance(value, dict):
        raise ValueError("Invalid terminal profile")
    theme = clean_text(value.get("theme", "Midnight"), maximum=64)
    if theme not in themes:
        raise ValueError("Unknown color scheme")
    return {
        "theme": theme,
        "font": clean_text(value.get("font", "Monospace 11"), maximum=128, required=True),
        "shell": clean_text(value.get("shell", "")),
        "cwd": clean_text(value.get("cwd", "")),
    }


def normalize_connection(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid SSH connection")
    host = clean_text(value.get("host", ""), maximum=253, required=True)
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    # Accept hostnames, local names, IPv4 and IPv6, but never SSH switches,
    # user@host syntax, ProxyCommands, paths or arbitrary arguments.
    if ":" in host:
        try:
            ipaddress.IPv6Address(host)
        except ValueError as exc:
            raise ValueError("Invalid IPv6 address") from exc
    elif not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9.])?", host) or ".." in host:
        raise ValueError("Invalid SSH hostname")
    user = clean_text(value.get("user", ""), maximum=64)
    if user and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", user):
        raise ValueError("Invalid SSH user")
    try:
        port = int(value.get("port", 22))
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid SSH port") from exc
    if not 1 <= port <= 65535:
        raise ValueError("SSH port must be between 1 and 65535")
    return {"host": host, "user": user, "port": port}


def ssh_argv(connection):
    c = normalize_connection(connection)
    target = f"{c['user']}@{c['host']}" if c["user"] else c["host"]
    return ["ssh", "-p", str(c["port"]), "--", target]


def command_argv(command):
    """Parse a one-line command as argv, without implicit shell evaluation."""
    command = clean_text(command, maximum=4096, required=True)
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        raise ValueError("Invalid command quoting") from exc
    if not argv or len(argv) > 128:
        raise ValueError("Invalid command argument list")
    return argv


def resolve_argv(argv, cwd, *, path=None):
    if not isinstance(argv, (list, tuple)) or not argv or len(argv) > 128:
        raise ValueError("Invalid executable argument list")
    if any(not isinstance(v, str) or "\x00" in v or len(v) > 16384 for v in argv):
        raise ValueError("Invalid executable arguments")
    executable = argv[0]
    if os.sep in executable:
        candidate = Path(executable).expanduser()
        if not candidate.is_absolute():
            candidate = Path(cwd) / candidate
        resolved = str(candidate.resolve())
        if not os.path.isfile(resolved) or not os.access(resolved, os.X_OK):
            raise ValueError(f"Executable not found: {executable}")
    else:
        resolved = shutil.which(executable, path=path or os.environ.get("PATH", os.defpath))
        if not resolved:
            raise ValueError(f"Executable not found: {executable}")
    return [resolved, *argv[1:]]


def library_path(app_id):
    if not isinstance(app_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", app_id):
        raise ValueError("Invalid application id")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config / app_id / "library.json"


def _defaults():
    return {"version": 1, "profiles": {name: dict(value) for name, value in BUILTIN_PROFILES.items()}, "connections": {},
            "snippets": dict(BUILTIN_SNIPPETS), "workspaces": {}, "recent": []}


def _workspace_geometry(value):
    """Retain only passive geometry and local profile references."""
    if not isinstance(value, dict) or value.get("version") != 1:
        raise ValueError("Invalid workspace")
    tabs = value.get("tabs")
    if not isinstance(tabs, list) or not 1 <= len(tabs) <= 16:
        raise ValueError("Invalid workspace tabs")
    count = 0
    def node(data, depth=0):
        nonlocal count
        if depth > 8 or not isinstance(data, dict):
            raise ValueError("Invalid workspace geometry")
        if data.get("type") == "terminal":
            count += 1
            if count > 32:
                raise ValueError("Too many workspace panes")
            cwd = data.get("cwd")
            if not isinstance(cwd, str) or not os.path.isabs(cwd) or "\x00" in cwd or len(cwd) > 4096:
                raise ValueError("Invalid workspace directory")
            clean = {"type": "terminal", "cwd": cwd}
            if data.get("profile") and data["profile"] != DEFAULT_PROFILE:
                clean["profile"] = item_name(data["profile"])
            return clean
        if data.get("type") == "split" and data.get("orientation") in ("horizontal", "vertical"):
            ratio = data.get("ratio", .5)
            if not isinstance(ratio, (int, float)) or not .1 <= ratio <= .9:
                ratio = .5
            return {"type": "split", "orientation": data["orientation"], "ratio": ratio,
                    "first": node(data.get("first"), depth+1), "second": node(data.get("second"), depth+1)}
        raise ValueError("Invalid workspace layout")
    cleaned = []
    for tab in tabs:
        if not isinstance(tab, dict):
            raise ValueError("Invalid workspace tab")
        name = tab.get("name", "")
        name = name.replace("\n", " ").replace("\r", " ").replace("\x00", "")[:80] if isinstance(name, str) else ""
        cleaned.append({"name": name, "layout": node(tab.get("layout"))})
    active = value.get("active", 0)
    active = max(0, min(len(cleaned)-1, active)) if isinstance(active, int) else 0
    return {"version": 1, "tabs": cleaned, "active": active}


def normalize_library(value, themes):
    """Drop invalid individual entries while preserving valid saved entries."""
    if not isinstance(value, dict) or value.get("version") != 1:
        return _defaults()
    state = {"version": 1, "profiles": {}, "connections": {}, "snippets": {}, "workspaces": {}, "recent": []}
    for key, validator in (
        ("profiles", lambda v: normalize_profile(v, themes)),
        ("connections", normalize_connection),
        ("snippets", lambda v: clean_text(v, maximum=4096, required=True)),
    ):
        raw = value.get(key)
        if not isinstance(raw, dict):
            raw = _defaults()[key]
        for name, record in list(raw.items())[:MAX_ITEMS]:
            try:
                name = item_name(name)
                if key == "profiles" and name.casefold() == DEFAULT_PROFILE.casefold():
                    continue
                state[key][name] = validator(record)
            except (ValueError, TypeError):
                continue
    # Workspace geometry is validated in the native terminal before spawning.
    raw = value.get("workspaces")
    if isinstance(raw, dict):
        for name, data in list(raw.items())[:MAX_ITEMS]:
            try:
                name = item_name(name)
                state["workspaces"][name] = _workspace_geometry(data)
            except (ValueError, TypeError, RecursionError):
                continue
    raw = value.get("recent")
    if isinstance(raw, list):
        for path in raw[:MAX_RECENT]:
            if isinstance(path, str) and os.path.isabs(path) and "\x00" not in path and len(path) <= 4096 and path not in state["recent"]:
                state["recent"].append(path)
    return state


def load_library(app_id, themes):
    try:
        path = library_path(app_id)
        if path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("Terminal library is too large")
        return normalize_library(json.loads(path.read_text(encoding="utf-8")), themes)
    except (OSError, ValueError, TypeError, RecursionError):
        return _defaults()


@contextmanager
def _library_lock(path):
    # Linux/native windows may share the same library. Atomic replacement
    # prevents partial reads; the lock serializes independent writers.
    if os.name != "posix":
        yield
        return
    import fcntl
    fd = os.open(path.with_name(".library.lock"), os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def save_library(app_id, state, themes, previous=None):
    path = library_path(app_id)
    payload = normalize_library(state, themes)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _library_lock(path):
        if previous is not None:
            baseline = normalize_library(previous, themes)
            current = load_library(app_id, themes)
            for key in ("profiles", "connections", "snippets", "workspaces"):
                # Apply only this window's edits to a fresh on-disk snapshot.
                for name in set(baseline[key]) | set(payload[key]):
                    if baseline[key].get(name) == payload[key].get(name):
                        continue
                    if name in payload[key]:
                        current[key][name] = payload[key][name]
                    else:
                        current[key].pop(name, None)
            if payload["recent"] != baseline["recent"]:
                current["recent"] = list(dict.fromkeys(payload["recent"] + current["recent"]))[:MAX_RECENT] if payload["recent"] else []
            payload = normalize_library(current, themes)
        fd, filename = tempfile.mkstemp(prefix=".mingoterm-library-", dir=path.parent)
        temporary = Path(filename)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return payload


def remember_directory(state, directory):
    if isinstance(directory, str) and os.path.isabs(directory) and os.path.isdir(directory):
        state["recent"] = [directory, *[p for p in state["recent"] if p != directory]][:MAX_RECENT]


def system_snapshot(cwd):
    """Small no-dependency system overview; no background polling."""
    mem = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            mem[key] = int(value.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        usage = shutil.disk_usage(cwd)
        disk = {"total": usage.total, "used": usage.used, "free": usage.free}
    except OSError:
        disk = {}
    try:
        load = os.getloadavg()
    except OSError:
        load = ()
    return {"cpus": os.cpu_count(), "load": load, "memory_total": mem.get("MemTotal"),
            "memory_available": mem.get("MemAvailable"), "disk": disk, "directory": cwd}
