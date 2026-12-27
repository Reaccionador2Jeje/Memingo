import sys
import base64
from contextlib import contextmanager
import hashlib
import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

from .config import DEFAULT_LOCKFILE, DEFAULT_MANIFEST, DEFAULT_REGISTRY


LOCKFILE = DEFAULT_LOCKFILE
MANIFEST = DEFAULT_MANIFEST
CURATED_RAW_INDEX = "https://raw.githubusercontent.com/Reaccionador2Jeje/Memingo/main/site/mgoa/index.json"
CURATED_PAGES_PACKAGES = "https://reaccionador2jeje.github.io/Memingo/mgoa/packages/"

_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
_URL_PATTERN = re.compile(r"^https?://", re.IGNORECASE)
_IGNORED_PARTS = {".git", ".memingo", "__pycache__", "node_modules", ".venv", "dist", ".env"}


class PackageError(Exception):
    pass


@dataclass
class ResolvedPackage:
    path: Path
    archive_sha256: str = ""
    release: dict = None
    local: bool = False
    source: dict = None
    approved: bool = False


def _validate_package_name(name, kind="package name"):
    if not isinstance(name, str) or not _NAME_PATTERN.fullmatch(name):
        raise PackageError(
            f"Invalid {kind} '{name}'. Use letters, digits, dots, dashes or underscores."
        )
    return name


def _validate_version(version):
    if not isinstance(version, str) or not _VERSION_PATTERN.fullmatch(version):
        raise PackageError(
            f"Invalid package version '{version}'. Use a version such as 1.2.3 or 1.2.3-beta.1."
        )
    return version


def cache_root():
    base = os.environ.get("MGOA_CACHE")
    if base:
        return Path(base)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "mgoa/cache"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "mgoa"


def read_manifest(directory):
    from .packages import read_manifest as read_simple_manifest
    return read_simple_manifest(directory)


def _ensure_project(directory):
    from .packages import ensure_project
    return ensure_project(directory)


def _load_toml(path):
    path = Path(path)
    try:
        import tomllib
    except ImportError:
        from .packages import _read_simple_toml
        try:
            return _read_simple_toml(path)
        except Exception as error:
            raise PackageError(f"Could not read manifest {path}: {error}")

    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except Exception as error:
        raise PackageError(f"Could not read manifest {path}: {error}")


def _read_lock(path):
    if not path.exists():
        return {"dependencies": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"dependencies": {}}
    if not isinstance(data, dict):
        return {"dependencies": {}}
    data.setdefault("dependencies", {})
    if not isinstance(data["dependencies"], dict):
        data["dependencies"] = {}
    return data


def _write_lock(path, lock):
    path.write_text(json.dumps(lock, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _looks_like_path(spec):
    return spec.startswith(("./", "../", "/", "~")) or spec in (".", "..") or Path(spec).exists()


def _is_url(spec):
    return bool(_URL_PATTERN.match(spec))


def _split_url_checksum(url):
    """Return the archive URL and an optional sha256 checksum from its fragment."""
    if "#" not in url:
        return url, None
    base, fragment = url.split("#", 1)
    if fragment.lower().startswith("sha256="):
        return base, fragment[len("sha256="):]
    return url, None


def parse_spec(spec):
    spec = spec.strip()
    if not spec:
        raise PackageError("Package name cannot be empty")
    if _is_url(spec):
        return spec, "*"
    if _looks_like_path(spec):
        return spec, "*"
    if "@" in spec:
        name, version = spec.rsplit("@", 1)
    else:
        name, version = spec, "*"
    version = version or "*"
    _validate_package_name(name)
    if version != "*":
        _validate_version(version)
    return name, version


def _download(url, destination):
    request = urllib.request.Request(url, headers={"User-Agent": "mgoa/0.3.0"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read()
    except Exception as error:
        raise PackageError(f"Could not download package archive {url}: {error}")
    destination.write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


def _safe_extract(zip_path, destination):
    destination.mkdir(parents=True, exist_ok=True)
    root = Path(destination).resolve()
    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as error:
        raise PackageError(f"Invalid package archive {zip_path}: {error}") from error
    with archive:
        for member in archive.infolist():
            raw_name = member.filename.replace("\\", "/")
            member_path = Path(raw_name)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise PackageError(f"Unsafe package path: {member.filename}")
            target = (root / raw_name).resolve()
            if root != target and root not in target.parents:
                raise PackageError(f"Unsafe package path: {member.filename}")
            mode = (member.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise PackageError(f"Package archive contains a symbolic link: {member.filename}")
        archive.extractall(root)


def _find_package_root(directory, package_name=None):
    directory = Path(directory)
    if not directory.exists():
        raise PackageError("Package source does not exist")

    candidates = [directory]
    candidates.extend(sorted(path.parent for path in directory.rglob("memingo.toml")))
    candidates.extend(sorted(path.parent for path in directory.rglob("package.toml")))

    seen = set()
    for candidate in candidates:
        if candidate.is_file():
            candidate = candidate.parent
        if candidate in seen:
            continue
        seen.add(candidate)
        manifest = candidate / MANIFEST
        if not manifest.exists():
            manifest = candidate / "package.toml"
        if not manifest.exists():
            continue
        if package_name is None:
            return candidate
        metadata = _load_toml(manifest)
        package_info = metadata.get("package")
        if isinstance(package_info, dict) and package_info.get("name") == package_name:
            return candidate
    raise PackageError("Package archive does not contain memingo.toml or package.toml")


def _registry_url(registry_url=None):
    return registry_url or os.environ.get("MGOA_REGISTRY") or DEFAULT_REGISTRY


def _load_registry(registry_url=None):
    url = _registry_url(registry_url)
    request = urllib.request.Request(url, headers={"User-Agent": "mgoa/0.3.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as error:
        raise PackageError(f"Could not access package registry {url}: {error}")
    if not isinstance(data, dict):
        raise PackageError(f"Package registry returned an invalid document: {url}")
    if url == CURATED_RAW_INDEX:
        approved = data.get("approved", {}).get("packages", {})
        for name, record in approved.items():
            for version, release in record.get("versions", {}).items():
                filename = f"{name}-{version}.zip"
                if (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*\.zip", filename)
                        and release.get("archive") == CURATED_PAGES_PACKAGES + filename):
                    release["archive"] = urljoin(CURATED_RAW_INDEX, "packages/" + filename)
    return data


def _registry_packages(registry):
    """Merge curated and community packages without losing approval metadata."""
    approved = registry.get("approved")
    approved_packages = (
        approved.get("packages", {}) if isinstance(approved, dict) else {}
    )
    community_packages = registry.get("packages", {})
    if not isinstance(approved_packages, dict):
        approved_packages = {}
    if not isinstance(community_packages, dict):
        community_packages = {}
    if not approved_packages and not community_packages:
        raise PackageError("Registry must contain an 'approved.packages' or 'packages' table")

    if approved_packages and community_packages:
        merged = {
            name: {**record, "approved": False}
            for name, record in community_packages.items()
            if isinstance(record, dict)
        }
        merged.update({
            name: {**record, "approved": True}
            for name, record in approved_packages.items()
            if isinstance(record, dict)
        })
        return merged, False
    if approved_packages:
        return approved_packages, True
    return community_packages, False


def _catalog(registry_url=None, name=None):
    """Use the official version-controlled curated catalog if Pages is stale."""
    url = _registry_url(registry_url)
    try:
        packages, approved = _registry_packages(_load_registry(url))
    except PackageError:
        if url != DEFAULT_REGISTRY:
            raise
        url = CURATED_RAW_INDEX
        packages, approved = _registry_packages(_load_registry(url))
    if name and url == DEFAULT_REGISTRY:
        primary = packages.get(name)
        # The account API can lag the curated catalog after a release. For
        # approved packages, prefer the newest stable version; a mirror outage
        # must not break an existing primary-registry package.
        if primary is None or (isinstance(primary, dict) and primary.get("approved", approved) is True):
            try:
                mirror, mirror_approved = _registry_packages(_load_registry(CURATED_RAW_INDEX))
            except PackageError:
                if primary is None:
                    raise
            else:
                candidate = mirror.get(name)
                if isinstance(candidate, dict) and candidate.get("approved", mirror_approved) is True:
                    current, latest = (primary or {}).get("latest"), candidate.get("latest")
                    stable = lambda value: tuple(map(int, value.split("."))) if isinstance(value, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value) else None
                    a, b = stable(current), stable(latest)
                    if primary is None or current == latest or (a is not None and b is not None and b > a):
                        return CURATED_RAW_INDEX, mirror, mirror_approved
    return url, packages, approved


def _verify_archive_digest(expected, actual, label):
    if not expected:
        return
    normalized = str(expected).strip().lower()
    if normalized.startswith("sha256:"):
        normalized = normalized[len("sha256:"):]
    if normalized != actual:
        raise PackageError(
            f"Checksum mismatch for {label}: expected {normalized}, got {actual}"
        )


def _resolve_archive_url(url):
    archive_url, expected = _split_url_checksum(url)
    temporary = Path(tempfile.mkdtemp(prefix="mgoa-"))
    archive = temporary / "package.zip"
    digest = _download(archive_url, archive)
    _verify_archive_digest(expected, digest, archive_url)
    _safe_extract(archive, temporary / "extracted")
    return ResolvedPackage(
        path=_find_package_root(temporary / "extracted"),
        archive_sha256=digest,
        release={"archive": archive_url},
        source={"source": "url", "url": url},
        approved=False,
    )


def _resolve_local_mgo_file(source_file):
    """Wrap one local .mgo source file as an installable, project-local module."""
    source_file = source_file.resolve()
    if not source_file.is_file() or source_file.suffix.lower() != ".mgo":
        raise PackageError("Local source dependencies must be existing .mgo files")
    raw_name = re.sub(r"[^A-Za-z0-9._-]+", "-", source_file.stem).strip(".-_")
    if not raw_name:
        raw_name = "local-module"
    if not raw_name[0].isalnum():
        raw_name = "module-" + raw_name
    name = _validate_package_name(raw_name)
    temporary = Path(tempfile.mkdtemp(prefix="mgoa-local-module-"))
    package_root = temporary / name
    package_root.mkdir()
    entry_name = "main.mgo"
    shutil.copy2(source_file, package_root / entry_name)
    (package_root / MANIFEST).write_text(
        "[package]\n"
        f'name = "{name}"\n'
        'version = "0.0.0-local"\n'
        f'entry = "{entry_name}"\n'
        'description = "Local Memingo source module"\n',
        encoding="utf-8",
    )
    return ResolvedPackage(
        path=package_root,
        local=True,
        source={"source": "local", "path": str(source_file)},
        approved=False,
    )


def resolve_package(spec, registry_url=None):
    local = Path(spec).expanduser()
    if local.exists():
        if local.is_file() and local.suffix.lower() == ".mgo":
            return _resolve_local_mgo_file(local)
        if local.is_file() and local.suffix.lower() == ".zip":
            temporary = Path(tempfile.mkdtemp(prefix="mgoa-"))
            digest = hashlib.sha256(local.read_bytes()).hexdigest()
            _safe_extract(local, temporary / "extracted")
            return ResolvedPackage(
                path=_find_package_root(temporary / "extracted"),
                archive_sha256=digest,
                release={},
                local=True,
                source={"source": "local", "path": str(local.resolve())},
            )
        return ResolvedPackage(
            path=_find_package_root(local),
            local=True,
            source={"source": "local", "path": str(local.resolve())},
        )

    package_name, requested = parse_spec(spec)
    if _is_url(package_name):
        return _resolve_archive_url(package_name)

    registry_url, packages, approved_registry = _catalog(registry_url, package_name)
    return _resolve_catalog_release(package_name, requested, registry_url, packages, approved_registry)


def _resolve_catalog_release(package_name, requested, registry_url, packages, approved_registry):
    """Resolve a release against a single already-loaded catalog snapshot."""
    _validate_package_name(package_name)
    if package_name not in packages:
        raise PackageError(f"Package '{package_name}' is not available in {registry_url}")
    package_record = packages[package_name]
    if not isinstance(package_record, dict):
        raise PackageError(f"Package '{package_name}' has an invalid registry record")

    versions = package_record.get("versions", {})
    if not isinstance(versions, dict):
        raise PackageError(f"Package '{package_name}' has no valid versions")
    if requested == "*":
        requested = package_record.get("latest")
    if not requested:
        raise PackageError(f"Package '{package_name}' has no latest version")
    _validate_version(requested)
    if requested not in versions:
        raise PackageError(f"Version '{requested}' is not available for package '{package_name}'")

    release = versions[requested]
    if not isinstance(release, dict):
        raise PackageError(f"Package '{package_name}@{requested}' has an invalid release record")
    release = dict(release)
    release["_resolved_version"] = requested
    release["_resolved_name"] = package_name
    if "executables" not in release and isinstance(package_record.get("executables"), dict):
        release["executables"] = package_record["executables"]
    archive_url = release.get("archive")
    if not archive_url:
        raise PackageError(f"Package '{package_name}@{requested}' has no archive URL")
    archive_url = urljoin(registry_url, str(archive_url))

    temporary = Path(tempfile.mkdtemp(prefix="mgoa-"))
    archive = temporary / "package.zip"
    try:
        digest = _download(archive_url, archive)
        _verify_archive_digest(
            release.get("sha256") or release.get("integrity"),
            digest,
            f"{package_name}@{requested}",
        )
    except PackageError:
        if (registry_url == DEFAULT_REGISTRY and archive_url.startswith(CURATED_PAGES_PACKAGES)
                and package_record.get("approved", approved_registry) is True):
            shutil.rmtree(temporary, ignore_errors=True)
            return resolve_package(f"{package_name}@{requested}", CURATED_RAW_INDEX)
        raise
    _safe_extract(archive, temporary / "extracted")
    approval = release.get("approved", package_record.get("approved", approved_registry))
    return ResolvedPackage(
        path=_find_package_root(temporary / "extracted", package_name=package_name),
        archive_sha256=digest,
        release=release,
        source={"source": "registry", "registry": registry_url},
        approved=approval is True,
    )


def _package_digest(source):
    digest = hashlib.sha256()
    for path in sorted(Path(source).rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        if set(relative.parts) & _IGNORED_PARTS:
            continue
        digest.update(relative.as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _copy_package(source, destination):
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns(*_IGNORED_PARTS))


def install_package(project_directory=".", spec="", registry_url=None, expected_sha256=None):
    project = Path(project_directory).resolve()
    resolved = resolve_package(spec, registry_url)
    source = resolved.path

    manifest_path = source / MANIFEST
    if not manifest_path.exists():
        manifest_path = source / "package.toml"
    if not manifest_path.exists():
        raise PackageError("Package is missing memingo.toml or package.toml")

    metadata = _load_toml(manifest_path)
    package = metadata.get("package")
    if not isinstance(package, dict):
        raise PackageError(f"Manifest is missing a [package] section: {manifest_path}")
    name = _validate_package_name(package.get("name"))
    version = _validate_version(package.get("version"))
    expected_version = (resolved.release or {}).get("_resolved_version")
    if expected_version and version != expected_version:
        raise PackageError("Package archive version does not match registry")
    entry = package.get("entry", "main.mgo")
    if not isinstance(entry, str) or not entry:
        raise PackageError("Package manifest requires a non-empty entry file")

    source_root = source.resolve()
    entry_path = (source / entry).resolve()
    if entry_path != source_root and source_root not in entry_path.parents:
        raise PackageError(f"Package entry escapes the package directory: {entry}")
    if not entry_path.exists():
        raise PackageError(f"Package entry file does not exist: {entry}")

    digest = _package_digest(source)
    if expected_sha256 and expected_sha256 != digest:
        raise PackageError(
            f"Lockfile checksum mismatch for {name}@{version}. "
            "Run 'mgoa update' if you intentionally changed the package."
        )

    cache = cache_root() / name / version
    if cache.exists():
        shutil.rmtree(cache)
    cache.parent.mkdir(parents=True, exist_ok=True)
    _copy_package(source, cache)

    destination = project / ".memingo" / "packages" / name
    same_location = source.resolve() == destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        shutil.rmtree(destination)
    _copy_package(cache if same_location else source, destination)

    lock_path = project / LOCKFILE
    lock = _read_lock(lock_path)
    record = {
        "version": version,
        "entry": entry,
        "sha256": digest,
        "archive_sha256": resolved.archive_sha256,
        "approved": bool(resolved.approved),
    }
    if resolved.source:
        record.update(resolved.source)
    lock["dependencies"][name] = record
    _write_lock(lock_path, lock)

    return {
        "name": name,
        "version": version,
        "entry": entry,
        "sha256": digest,
        "archive_sha256": resolved.archive_sha256,
        "source": resolved.source or {},
        "approved": bool(resolved.approved),
    }


def add_package(project_directory=".", spec="", registry_url=None):
    _ensure_project(project_directory)
    project = Path(project_directory).resolve()
    installed = install_package(project, spec, registry_url)
    from .packages import _write_simple_toml
    manifest = read_manifest(project)
    dependencies = manifest.setdefault("dependencies", {})
    dependencies[installed["name"]] = installed["version"]
    _write_simple_toml(project / MANIFEST, manifest)

    # Store local sources relative to the project so the project can be moved.
    source = installed.get("source") or {}
    if source.get("source") == "local" and source.get("path"):
        source_path = Path(source["path"]).resolve()
        relative_path = os.path.relpath(source_path, project)
        lock = _read_lock(project / LOCKFILE)
        record = lock.get("dependencies", {}).get(installed["name"])
        if isinstance(record, dict):
            record["path"] = relative_path
            _write_lock(project / LOCKFILE, lock)
        installed["source"] = {**source, "path": relative_path}
    return installed


def remove_package(project_directory=".", name=""):
    name = _validate_package_name(name)
    project = Path(project_directory).resolve()
    destination = project / ".memingo" / "packages" / name
    if destination.exists():
        shutil.rmtree(destination)

    lock_path = project / LOCKFILE
    if lock_path.exists():
        lock = _read_lock(lock_path)
        lock["dependencies"].pop(name, None)
        _write_lock(lock_path, lock)

    from .packages import _write_simple_toml
    manifest = read_manifest(project)
    manifest.setdefault("dependencies", {}).pop(name, None)
    _write_simple_toml(project / MANIFEST, manifest)
    return True


def install_project(project_directory=".", registry_url=None, frozen=True):
    project = Path(project_directory).resolve()
    _ensure_project(project)
    data = read_manifest(project)
    dependencies = data.get("dependencies", {})
    if not isinstance(dependencies, dict):
        raise PackageError("[dependencies] must be a table in memingo.toml")
    (project / ".memingo" / "packages").mkdir(parents=True, exist_ok=True)
    lock = _read_lock(project / LOCKFILE)
    locked = lock.get("dependencies", {})
    installed = []
    if dependencies and not any(isinstance(locked.get(n), dict) and (locked[n].get("path") or locked[n].get("url")) or isinstance(v,str) and _is_url(v) for n,v in dependencies.items()):
        if not frozen or not all(isinstance(locked.get(n),dict) and locked[n].get("sha256") for n in dependencies):
            return install_registry_graph(project, dependencies, registry_url)
        if lock.get("graph_version") == 1:
            dependencies = {n:r["version"] for n,r in locked.items()}
    for name, version in dependencies.items():
        _validate_package_name(name)
        if version not in (None, "", "*") and not isinstance(version, str):
            raise PackageError(f"Dependency '{name}' must use a version string")
        record = locked.get(name)
        if not isinstance(record, dict):
            record = {}
        expected = record.get("sha256") if frozen else None
        package_registry = registry_url or record.get("registry")
        if record.get("url"):
            spec = record["url"]
        elif record.get("path"):
            local_path = Path(record["path"]).expanduser()
            if not local_path.is_absolute():
                local_path = project / local_path
            spec = str(local_path)
        elif isinstance(version, str) and _is_url(version):
            spec = version
        else:
            spec = name if version in (None, "", "*") else f"{name}@{record.get('version', version) if frozen and record.get('sha256') else version}"
        installed.append(
            install_package(project, spec, package_registry, expected_sha256=expected)
        )
    return installed


def _app_install_paths(system=False):
    """Return the data and executable directories for standalone MGOA apps."""
    if os.name == "nt":
        raise PackageError("Standalone MGOA applications are currently supported on Linux and macOS.")
    if system:
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            raise PackageError("System installation requires administrator privileges. Re-run with sudo.")
        return Path("/usr/local/lib/mgoa/apps"), Path("/usr/local/bin")
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share").expanduser().resolve()
    prefix = os.environ.get("PREFIX", "")
    default_bin = Path(prefix) / "bin" if "com.termux" in prefix else Path.home() / ".local/bin"
    bin_home = Path(os.environ.get("MGOA_BIN_DIR", default_bin)).expanduser().resolve()
    return data_home / "mgoa/apps", bin_home


@contextmanager
def _app_lock(data_root):
    import fcntl
    data_root.mkdir(parents=True, exist_ok=True)
    lock_file = data_root / ".mgoa-install.lock"
    fd = os.open(lock_file, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def _atomic_file(path, content, mode=0o644):
    """Write a launcher or metadata file atomically in its own directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".mgoa-", dir=path.parent)
    temporary = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _owned_launcher(wrapper, package_root, previous):
    if wrapper.is_symlink() or not wrapper.is_file():
        return False
    if wrapper.name not in previous.get("commands", {}):
        return False
    content = wrapper.read_text(encoding="utf-8", errors="replace")
    return content.startswith("#!/bin/sh\n") and str(package_root) in content


def _icon_root(data_root, system):
    return Path("/usr/local/share/icons") if system else data_root.parent.parent / "icons"


def _icon_target(root, name, relative):
    from .icons import theme_paths
    if relative not in theme_paths(name):
        raise PackageError("Invalid managed icon path")
    target = root / relative
    if any(p.is_symlink() for p in (target, *target.parents)
           if p == root or root in p.parents):
        raise PackageError(f"Symbolic link in icon installation path: {target}")
    return target


def _refresh_icon_theme(root):
    theme = root / "hicolor"
    if not theme.is_dir() or theme.is_symlink():
        return
    # A local hicolor directory inherits the installed system index.theme.
    # Touch its root so desktop icon loaders invalidate stale lookups.
    import subprocess
    try:
        os.utime(theme, None)
        cache = shutil.which("gtk-update-icon-cache")
        if cache:
            subprocess.run([cache, "-f", "-t", str(theme)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def install_app(spec, registry_url=None, system=False):
    """Install declared commands or generate a CLI for a library package."""
    return _install_resolved_app(resolve_package(spec, registry_url), system)


def _install_resolved_app(resolved, system=False):
    data_root, bin_root = _app_install_paths(system)
    with _app_lock(data_root):
        return _install_resolved_app_locked(resolved, system, data_root, bin_root)


def bytecode_executables(metadata):
    package = metadata.get("package", {})
    engine = package.get("runtime", "source")
    if engine not in ("source", "bytecode"):
        raise PackageError("Package runtime must be source or bytecode")
    if engine == "source":
        return {}
    executables = metadata.get("executables")
    if not isinstance(executables, dict) or not executables:
        raise PackageError("Bytecode packages require declared [executables]")
    return executables


def compile_executables(root, metadata, output):
    from .bundle import build
    root = Path(root).resolve()
    output = Path(output)
    bundles = {}
    for command, relative in bytecode_executables(metadata).items():
        _validate_package_name(command, "executable command")
        if not isinstance(relative, str):
            raise PackageError("Bytecode executable entry must be a .mgo path")
        source = (root / relative).resolve()
        if root not in source.parents or source.suffix != ".mgo" or not source.is_file():
            raise PackageError("Invalid bytecode executable entry")
        output.mkdir(parents=True, exist_ok=True)
        target = output / (command + ".mgc")
        try:
            build(source.read_text(encoding="utf-8"), target)
        except Exception as exc:
            raise PackageError(f"Could not compile {command}: {exc}") from exc
        bundles[command] = hashlib.sha256(target.read_bytes()).hexdigest()
    return bundles


def _install_resolved_app_locked(resolved, system, data_root, bin_root):
    source = resolved.path
    manifest_path = source / MANIFEST
    if not manifest_path.is_file():
        manifest_path = source / "package.toml"
    metadata = _load_toml(manifest_path)
    package = metadata.get("package")
    if not isinstance(package, dict):
        raise PackageError("Package is missing a [package] section")
    name = _validate_package_name(package.get("name"))
    version = _validate_version(package.get("version"))
    expected_name = (resolved.release or {}).get("_resolved_name")
    if expected_name and name != expected_name:
        raise PackageError(f"Package archive name mismatch: expected {expected_name}, got {name}")
    expected_version = (resolved.release or {}).get("_resolved_version")
    if expected_version and version != expected_version:
        raise PackageError(f"Package archive version mismatch: registry requested {expected_version}, archive contains {version}")
    executables = metadata.get("executables", {})
    if not isinstance(executables, dict):
        raise PackageError("[executables] must be a table")
    generated = not executables
    if generated and package.get("type", "library") != "library":
        raise PackageError(f"Application or tool '{name}' must declare [executables]")
    published_executables = (resolved.release or {}).get("executables")
    if isinstance(published_executables, dict) and published_executables != executables:
        raise PackageError("Executable commands in the archive do not match the registry metadata")
    if generated:
        executables = {name: package.get("entry", "main.mgo")}
    commands = {}
    for command, relative in executables.items():
        _validate_package_name(command, "executable command")
        if not isinstance(relative, str) or not relative:
            raise PackageError(f"Executable '{command}' must point to a .mgo file")
        entry = (source / relative).resolve()
        source_root = source.resolve()
        if entry.suffix.lower() != ".mgo" or (entry != source_root and source_root not in entry.parents):
            raise PackageError(f"Executable '{command}' has an unsafe entry path: {relative}")
        if not entry.is_file():
            raise PackageError(f"Executable entry does not exist: {relative}")
        commands[command] = relative

    bytecode_commands = bytecode_executables(metadata)
    desktop = metadata.get("desktop")
    desktop_text = None
    desktop_path = None
    warnings = []
    icon_assets = {}
    icon_root = _icon_root(data_root, system)
    if desktop is not None:
        if generated:
            raise PackageError("Graphical applications must declare [executables]")
        if not isinstance(desktop, dict) or desktop.get("exec") not in commands:
            raise PackageError("[desktop] must declare an installed executable in exec")
        if not sys.platform.startswith("linux"):
            raise PackageError("Desktop menu integration currently requires Linux")
        title = desktop.get("name", name)
        category = desktop.get("category", "Utility")
        if not isinstance(title, str) or any(c in title for c in "\r\n") or category not in ("Utility", "Development", "Game", "Graphics", "Office", "Education", "Network", "AudioVideo", "System"):
            raise PackageError("Invalid desktop name or category")
        desktop_root = Path("/usr/local/share/applications") if system else data_root.parent.parent / "applications"
        desktop_path = desktop_root / ("mgoa-" + name + ".desktop")
        executable = str(bin_root / desktop["exec"])
        if any(c in executable for c in '\n\r"%$\x60\\'):
            raise PackageError("Unsupported character in desktop executable path")
        desktop_text = f'[Desktop Entry]\nType=Application\nName={title}\nExec="{executable}"\nTerminal=false\nCategories={category};\n'
        comment = desktop.get("comment")
        if comment:
            if not isinstance(comment, str) or any(c in comment for c in "\r\n\x00\\"):
                raise PackageError("Invalid desktop comment")
            desktop_text += f"Comment={comment}\n"
        backend = desktop.get("backend")
        if backend == "gtk3-vte":
            from .terminal import available, DEPENDENCIES
            if not available():
                warnings.append("GTK/VTE is not installed. Before launching, run: " + DEPENDENCIES)
            desktop_text = desktop_text.replace(f"Categories={category};", f"Categories={category};TerminalEmulator;")
        elif backend == "tk":
            try:
                import tkinter
            except ImportError:
                warnings.append("Tkinter is not installed. Before launching, run: sudo apt install python3-tk")
        elif backend is not None:
            raise PackageError(f"Unknown desktop backend: {backend}")
        from .icons import manifest_icon, compile_icon
        try:
            icon = manifest_icon(source, metadata)
            if icon:
                icon_assets, note = compile_icon(name, icon)
                if note:
                    warnings.append(note)
                icon_value = "mgoa-" + name if icon_assets else str(data_root / name / version / icon.path.relative_to(source.resolve()))
                if any(c in icon_value for c in "\r\n\x00\\"):
                    raise ValueError("Unsupported characters in icon path")
                desktop_text += f"Icon={icon_value}\n"
            desktop_text += f"StartupWMClass=mgoa-{name}\n"
        except (ValueError, OSError) as exc:
            raise PackageError(f"Invalid application icon: {exc}") from exc
    package_root = data_root / name
    destination = package_root / version
    if package_root.is_symlink() or destination.is_symlink():
        raise PackageError("Refusing a symbolic link in the application store")
    if any(p.is_symlink() for p in source.rglob("*") if not (set(p.relative_to(source).parts) & _IGNORED_PARTS)):
        raise PackageError("Application packages may not contain symbolic links")
    bin_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)
    owner_file = package_root / "installed.json"
    previous = {}
    if owner_file.is_symlink():
        raise PackageError("Refusing a symbolic link in the application record")
    if owner_file.is_file():
        try:
            previous = json.loads(owner_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PackageError(f"Cannot read existing installation record: {exc}") from exc
        if not isinstance(previous, dict) or previous.get("name") != name:
            raise PackageError("Invalid existing installation record")
    runtime = shutil.which("memingo")
    if not runtime:
        raise PackageError("Memingo runtime not found in PATH; install Memingo first")
    runtime = str(Path(runtime).absolute())
    # Refuse to overwrite or shadow unrelated executables.
    def command_conflict(command):
        wrapper = bin_root / command
        owned = _owned_launcher(wrapper, package_root, previous)
        existing = shutil.which(command)
        if wrapper.is_symlink() or (wrapper.exists() and not owned):
            return True
        return bool(existing and Path(existing).absolute() != wrapper.absolute() and not owned)

    if generated and command_conflict(name):
        alias = "mgoa-" + name
        if command_conflict(alias):
            raise PackageError(f"Both '{name}' and '{alias}' are already used by other programs")
        commands = {alias: commands[name]}
        warnings.append(f"'{name}' already belongs to another program; using '{alias}' instead.")
    for command in commands:
        if command_conflict(command):
            raise PackageError(f"Command '{command}' already exists: refusing to overwrite or shadow it")
    # Stage and verify the payload before touching the currently installed
    # version, including when repairing directly from that same version.
    package_root.mkdir(parents=True, exist_ok=True)
    if desktop_path is not None:
        if desktop_path.is_symlink() or (desktop_path.exists() and previous.get("desktop") != str(desktop_path)):
            raise PackageError(f"Desktop entry already belongs to another program: {desktop_path}")
    import shlex
    wrappers, commands_content, command_hashes = [], {}, {}
    for command, relative in commands.items():
        wrapper = bin_root / command
        entry_path = destination / relative
        invocation = (
            f"package-cli {shlex.quote(str(entry_path))} {shlex.quote(command)} --" if generated
            else f"run {shlex.quote(str(entry_path))}"
        )
        if command in bytecode_commands:
            compiled = destination / ".memingo/bytecode" / (command + ".mgc")
            invocation = f"run-bytecode --project {shlex.quote(str(destination))} {shlex.quote(str(compiled))}"
        script = ("#!/bin/sh\n" + f"exec {shlex.quote(runtime)} {invocation} \"$@\"\n").encode("utf-8")
        commands_content[wrapper] = script
        command_hashes[command] = hashlib.sha256(script).hexdigest()
        wrappers.append(str(wrapper))

    # Do not trust paths read from mutable metadata: derive old launcher paths.
    old_wrappers = []
    for old_command in set(previous.get("commands", {})) - set(commands):
        _validate_package_name(old_command, "executable command")
        old = bin_root / old_command
        if _owned_launcher(old, package_root, previous):
            old_wrappers.append(old)
    old_desktop = None
    canonical_desktop = (Path("/usr/local/share/applications") if system else data_root.parent.parent / "applications") / ("mgoa-" + name + ".desktop")
    if previous.get("desktop") == str(canonical_desktop) and desktop_path is None:
        if canonical_desktop.is_file() and not canonical_desktop.is_symlink():
            old_desktop = canonical_desktop

    previous_icons = previous.get("icons", {})
    if not isinstance(previous_icons, dict):
        raise PackageError("Invalid icon installation record")
    icon_files = {}
    for relative, content in icon_assets.items():
        target = _icon_target(icon_root, name, relative)
        if target.exists() and relative not in previous_icons:
            raise PackageError(f"Icon already belongs to another program: {target}")
        icon_files[target] = content
    stale_icons = []
    for relative in set(previous_icons) - set(icon_assets):
        target = _icon_target(icon_root, name, relative)
        if target.is_file():
            stale_icons.append(target)

    written_paths = [*commands_content, *old_wrappers, *icon_files, *stale_icons, owner_file]
    if desktop_path is not None:
        written_paths.append(desktop_path)
    if old_desktop is not None:
        written_paths.append(old_desktop)
    snapshots = {}
    for path in written_paths:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise PackageError(f"Unsafe installation target: {path}")
        snapshots[path] = (path.read_bytes(), path.stat().st_mode & 0o777) if path.is_file() else None

    with tempfile.TemporaryDirectory(prefix=".mgoa-stage-", dir=package_root) as temp:
        staging = Path(temp) / "payload"
        backup = Path(temp) / "previous"
        _copy_package(source, staging)
        compiled_hashes = compile_executables(staging, metadata, staging / ".memingo/bytecode")
        payload_sha = _package_digest(staging)
        record = {
            "name": name, "version": version, "scope": "system" if system else "user",
            "commands": {command: str(bin_root / command) for command in commands},
            "entries": commands, "kind": "library-cli" if generated else "application",
            "source": resolved.source or {}, "approved": bool(resolved.approved),
            "sha256": payload_sha, "archive_sha256": resolved.archive_sha256,
            "launcher_sha256": command_hashes, "runtime": runtime,
            "installed_at": datetime.now(timezone.utc).isoformat(),
        }
        if compiled_hashes:
            record["bytecode_sha256"] = compiled_hashes
        if desktop_path is not None:
            record["icons"] = {relative: hashlib.sha256(content).hexdigest()
                               for relative, content in icon_assets.items()}
            record["desktop"] = str(desktop_path)
            record["desktop_sha256"] = hashlib.sha256(desktop_text.encode("utf-8")).hexdigest()
        displaced = False
        switched = False
        try:
            if destination.exists():
                destination.rename(backup)
                displaced = True
            staging.rename(destination)
            switched = True
            for path, content in commands_content.items():
                _atomic_file(path, content, 0o755)
            for old in old_wrappers:
                old.unlink()
            for path, content in icon_files.items():
                _atomic_file(path, content)
            for path in stale_icons:
                path.unlink()
            if desktop_path is not None:
                _atomic_file(desktop_path, desktop_text.encode("utf-8"))
            if old_desktop is not None:
                old_desktop.unlink()
            _atomic_file(owner_file, (json.dumps(record, indent=2) + "\n").encode("utf-8"))
        except (OSError, ValueError) as exc:
            # Roll back the payload and the exact launcher files we touched.
            if switched and destination.exists():
                shutil.rmtree(destination)
            if displaced:
                backup.rename(destination)
            for path, snapshot in snapshots.items():
                if snapshot is None:
                    if path.is_file() and not path.is_symlink():
                        path.unlink()
                else:
                    _atomic_file(path, snapshot[0], snapshot[1])
            raise PackageError(f"Installation rolled back: {exc}") from exc
    if icon_files or stale_icons:
        _refresh_icon_theme(icon_root)
    return {"name": name, "version": version, "commands": sorted(commands), "wrappers": wrappers,
            "icons": [str(path) for path in icon_files],
            "desktop": str(desktop_path) if desktop_path else None, "warnings": warnings,
            "source": record["source"], "approved": record["approved"], "kind": record["kind"]}


def expose_project_packages(project_directory=".", names=None):
    """Register existing project dependencies as independent global commands."""
    project = Path(project_directory).resolve()
    lock = _read_lock(project / LOCKFILE).get("dependencies", {})
    available = sorted(lock)
    selected = list(dict.fromkeys(names)) if names else available
    if not selected:
        raise PackageError("No packages found in this project; run mgoa add first")
    results, failures = [], []
    package_root = (project / ".memingo" / "packages").resolve()
    for name in selected:
        try:
            _validate_package_name(name)
            record = lock.get(name)
            source = (package_root / name).resolve()
            if not isinstance(record, dict) or package_root not in source.parents or not source.is_dir():
                raise PackageError(f"Package '{name}' is not installed in the project")
            if record.get("sha256") and _package_digest(source) != record["sha256"]:
                raise PackageError(f"Package '{name}' has changed; reinstall it before exposing")
            provenance = {key: record[key] for key in ("source", "registry", "url", "path") if key in record}
            if provenance.get("source") == "local" and provenance.get("path"):
                provenance["path"] = str((project / provenance["path"]).resolve())
            results.append(_install_resolved_app(ResolvedPackage(
                path=source, archive_sha256=record.get("archive_sha256", ""),
                release={"_resolved_name": name, "_resolved_version": record["version"]},
                source=provenance, approved=record.get("approved") is True,
            )))
        except (OSError, ValueError, PackageError) as exc:
            failures.append({"name": name, "error": str(exc)})
    return results, failures


def list_apps(system=False):
    data_root, _ = _app_install_paths(system)
    results = []
    if not data_root.is_dir():
        return results
    for record_path in sorted(data_root.glob("*/installed.json")):
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(record, dict):
            results.append(record)
    return results


def remove_app(name, system=False):
    name = _validate_package_name(name)
    data_root, bin_root = _app_install_paths(system)
    with _app_lock(data_root):
        return _remove_app_locked(name, system, data_root, bin_root)


def _remove_app_locked(name, system, data_root, bin_root):
    package_root = data_root / name
    record_path = package_root / "installed.json"
    if package_root.is_symlink() or record_path.is_symlink():
        raise PackageError("Refusing a symbolic link in the application store")
    if not record_path.is_file():
        raise PackageError(f"Standalone application '{name}' is not installed in this scope")
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PackageError(f"Cannot read installation record for '{name}': {error}")
    if not isinstance(record, dict) or record.get("name") != name:
        raise PackageError("Invalid application record")
    icon_root = _icon_root(data_root, system)
    managed = record.get("icons", {})
    if not isinstance(managed, dict):
        raise PackageError("Invalid icon installation record")
    icon_files = [_icon_target(icon_root, name, relative) for relative in managed]
    for command in record.get("commands", {}):
        _validate_package_name(command, "executable command")
        wrapper = bin_root / command
        if _owned_launcher(wrapper, package_root, record):
            wrapper.unlink()
    if record.get("desktop"):
        desktop_root = Path("/usr/local/share/applications") if system else data_root.parent.parent / "applications"
        desktop_path = desktop_root / ("mgoa-" + name + ".desktop")
        if desktop_path.is_file() and not desktop_path.is_symlink():
            desktop_path.unlink()
    for path in icon_files:
        if path.is_file():
            path.unlink()
    if icon_files:
        _refresh_icon_theme(icon_root)
    shutil.rmtree(package_root)
    return True


def search_registry(query="", registry_url=None):
    registry_url, packages, approved_registry = _catalog(registry_url)
    query = query.lower()
    matches = []
    for name, record in packages.items():
        if not isinstance(record, dict):
            continue
        name = str(name)
        description = record.get("description") or ""
        text = f"{name} {description}".lower()
        if query and query not in text:
            continue
        approval = record.get("approved", approved_registry)
        matches.append({
            "name": name,
            "latest": record.get("latest"),
            "description": description,
            "approved": approval is True,
            "source": "approved" if approval is True else "community",
        })
    if query and not matches and registry_url == DEFAULT_REGISTRY:
        return search_registry(query, CURATED_RAW_INDEX)
    return matches


def package_info(name, registry_url=None):
    name = _validate_package_name(name)
    registry_url, packages, approved_registry = _catalog(registry_url, name)
    if name not in packages:
        raise PackageError(f"Package '{name}' is not available in {registry_url}")
    record = packages[name]
    if not isinstance(record, dict):
        raise PackageError(f"Package '{name}' has an invalid registry record")
    versions = record.get("versions", {})
    if not isinstance(versions, dict):
        versions = {}
    releases = []
    for version in sorted(versions, key=str):
        release = versions[version]
        if not isinstance(release, dict):
            continue
        releases.append({
            "version": str(version),
            "archive": str(release.get("archive") or ""),
            "sha256": str(release.get("sha256") or release.get("integrity") or ""),
        })
    approval = record.get("approved", approved_registry)
    return {
        "name": name,
        "latest": record.get("latest"),
        "description": record.get("description") or "",
        "approved": approval is True,
        "source": "approved" if approval is True else "community",
        "versions": releases,
        "registry": registry_url,
    }


def list_installed(project_directory="."):
    project = Path(project_directory).resolve()
    data = read_manifest(project)
    dependencies = data.get("dependencies", {})
    if not isinstance(dependencies, dict):
        raise PackageError("[dependencies] must be a table in memingo.toml")
    lock = _read_lock(project / LOCKFILE)
    records = lock.get("dependencies", {})
    if not isinstance(records, dict):
        records = {}
    installed = []
    for name in sorted(dependencies):
        _validate_package_name(name)
        requested = dependencies[name]
        record = records.get(name)
        if not isinstance(record, dict):
            record = {}
        source = record.get("source")
        if not source:
            if record.get("url"):
                source = "url"
            elif record.get("path"):
                source = "local"
            elif record.get("registry"):
                source = "registry"
            else:
                source = "manifest"
        installed.append({
            "name": name,
            "requested": requested,
            "version": record.get("version", requested),
            "source": source,
            "approved": record.get("approved") is True,
            "installed": (project / ".memingo" / "packages" / name).is_dir(),
            "sha256": str(record.get("sha256") or ""),
        })
    return installed


def publish_package(directory=".", output="dist"):
    root = Path(directory).resolve()
    manifest_path = root / MANIFEST
    if not manifest_path.exists():
        manifest_path = root / "package.toml"
    if not manifest_path.exists():
        raise PackageError("Missing memingo.toml or package.toml")

    metadata = _load_toml(manifest_path)
    package = metadata.get("package")
    if not isinstance(package, dict):
        raise PackageError(f"Manifest is missing a [package] section: {manifest_path}")
    from .icons import manifest_icon
    try:
        manifest_icon(root, metadata)
    except (ValueError, OSError) as exc:
        raise PackageError(f"Invalid application icon: {exc}") from exc
    name = _validate_package_name(package.get("name"))
    version = _validate_version(package.get("version"))
    entry = package.get("entry", "main.mgo")
    if not isinstance(entry, str) or not entry:
        raise PackageError("Package manifest requires a non-empty entry file")
    entry_path = (root / entry).resolve()
    if root not in entry_path.parents and entry_path != root:
        raise PackageError(f"Package entry escapes the package directory: {entry}")
    if not entry_path.exists():
        raise PackageError("Package entry file does not exist")

    if bytecode_executables(metadata):
        with tempfile.TemporaryDirectory(prefix="mgoa-compile-") as temporary:
            compile_executables(root, metadata, temporary)
    output_dir = Path(output).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    archive = output_dir / f"{name}-{version}.zip"
    checksum = archive.with_suffix(archive.suffix + ".sha256")
    ignored = set(_IGNORED_PARTS)
    ignored.add(output_dir.name)

    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for source in sorted(root.rglob("*")):
            if not source.is_file() or source.is_symlink():
                continue
            relative = source.relative_to(root)
            if set(relative.parts) & ignored:
                continue
            if source.resolve() in (archive.resolve(), checksum.resolve()):
                continue
            bundle.write(source, relative.as_posix())

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    checksum.write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    return archive


def _github_api_request(method, endpoint, token, payload=None):
    """Make an authenticated GitHub REST request without external dependencies."""
    url = endpoint if endpoint.startswith("https://") else f"https://api.github.com{endpoint}"
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method=method.upper(),
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "mgoa-package-manager",
            **({"Content-Type": "application/json"} if body is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise PackageError(
            f"GitHub API rejected the publish request ({error.code}): {detail[:500]}"
        ) from error
    except Exception as error:
        raise PackageError(f"Could not reach GitHub while publishing: {error}") from error
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise PackageError("GitHub returned an invalid JSON response") from error


def _github_create_blob(repository, token, content, encoding="utf-8"):
    if encoding == "base64":
        encoded = base64.b64encode(content).decode("ascii")
        payload = {"content": encoded, "encoding": "base64"}
    else:
        payload = {"content": content, "encoding": "utf-8"}
    result = _github_api_request(
        "POST", f"/repos/{repository}/git/blobs", token, payload
    )
    sha = result.get("sha")
    if not sha:
        raise PackageError("GitHub did not return a blob SHA while publishing")
    return sha


def _read_github_registry(repository, branch, token):
    endpoint = (
        f"/repos/{repository}/contents/site/mgoa/index.json"
        f"?ref={urllib.parse.quote(branch, safe='')}"
    )
    try:
        result = _github_api_request("GET", endpoint, token)
    except PackageError as error:
        if "404" in str(error):
            return {
                "schema": "memingo-registry/v1",
                "approved": {"packages": {}},
                "packages": {},
            }
        raise
    try:
        encoded = result["content"].replace("\n", "")
        registry = json.loads(base64.b64decode(encoded).decode("utf-8"))
    except (KeyError, ValueError, UnicodeError, json.JSONDecodeError) as error:
        raise PackageError("The current GitHub Pages package index is invalid") from error
    if not isinstance(registry, dict):
        raise PackageError("The current GitHub Pages package index must be a JSON object")
    registry.setdefault("packages", {})
    if not isinstance(registry["packages"], dict):
        raise PackageError("The community package index must be an object")
    return registry


def publish_to_atdev(directory=".", output="dist"):
    """Publish a package to the AtDev Accounts registry using the saved CLI session."""
    from .auth import load_access_token

    token = load_access_token()
    root = Path(directory).resolve()
    manifest_path = root / MANIFEST
    if not manifest_path.is_file():
        manifest_path = root / "package.toml"
    if not manifest_path.is_file():
        raise PackageError("Missing memingo.toml or package.toml")

    manifest = _load_toml(manifest_path)
    package = manifest.get("package")
    if not isinstance(package, dict):
        raise PackageError("Manifest is missing a [package] section")
    name = _validate_package_name(package.get("name"))
    version = _validate_version(package.get("version"))
    executables = manifest.get("executables", {})
    if not isinstance(executables, dict):
        raise PackageError("[executables] must be a table")
    package_type = str(package.get("type") or ("tool" if executables else "library"))
    if package_type not in ("library", "tool", "application"):
        raise PackageError("Package type must be library, tool or application")

    archive = publish_package(root, output)
    archive_bytes = archive.read_bytes()
    if len(archive_bytes) > 8 * 1024 * 1024:
        raise PackageError("AtDev Accounts accepts package archives up to 8 MiB")
    metadata = {
        "name": name,
        "version": version,
        "description": str(package.get("description") or ""),
        "type": package_type,
        "license": str(package.get("license") or ""),
        "homepage": str(package.get("homepage") or ""),
        "executables": executables,
    }
    boundary = "----mgoa-" + os.urandom(18).hex()
    metadata_bytes = json.dumps(metadata, ensure_ascii=False).encode("utf-8")
    body = b"".join([
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"metadata\"\r\nContent-Type: application/json; charset=utf-8\r\n\r\n".encode("utf-8"),
        metadata_bytes,
        f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"archive\"; filename=\"{archive.name}\"\r\nContent-Type: application/zip\r\n\r\n".encode("utf-8"),
        archive_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ])
    request = urllib.request.Request(
        "https://atdev-accounts.cristopheriguaran-7.workers.dev/api/mgoa/packages",
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "multipart/form-data; boundary=" + boundary,
            "Accept": "application/json",
            "User-Agent": "mgoa-package-manager",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read().decode("utf-8"))
            message = detail.get("detail") or detail.get("error")
        except (UnicodeError, json.JSONDecodeError):
            message = None
        if error.code == 401:
            raise PackageError("AtDev session expired. Run 'mgoa login' again.") from error
        raise PackageError(message or f"AtDev Accounts rejected the package ({error.code})") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise PackageError(f"Could not reach AtDev Accounts: {error}") from error
    return result


def publish_to_mirror(
    directory=".",
    output="dist",
    token=None,
    repository=None,
    branch=None,
    base_url=None,
):
    """Build a package and atomically publish it to the Memingo GitHub Pages mirror.

    The token must have Contents: write permission on the target repository.
    """
    token = token or os.environ.get("MGOA_PUBLISH_TOKEN")
    if not token:
        raise PackageError(
            "Publishing requires MGOA_PUBLISH_TOKEN with Contents: write permission"
        )
    repository = repository or os.environ.get(
        "MGOA_PUBLISH_REPOSITORY", "Reaccionador2Jeje/Memingo"
    )
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise PackageError("Invalid GitHub repository. Expected owner/name.")
    branch = branch or os.environ.get("MGOA_PUBLISH_BRANCH", "main")
    if not branch or branch.startswith("-"):
        raise PackageError("Invalid Git branch for package publishing")

    root = Path(directory).resolve()
    archive = publish_package(root, output)
    manifest_path = root / MANIFEST
    if not manifest_path.exists():
        manifest_path = root / "package.toml"
    metadata = _load_toml(manifest_path).get("package", {})
    name = _validate_package_name(metadata.get("name"))
    version = _validate_version(metadata.get("version"))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    description = str(metadata.get("description") or "")
    homepage = str(metadata.get("homepage") or "https://github.com/Reaccionador2Jeje/Memingo")
    license_name = str(metadata.get("license") or "")

    registry = _read_github_registry(repository, branch, token)
    approved_table = registry.get("approved", {})
    approved_names = (
        approved_table.get("packages", {})
        if isinstance(approved_table, dict) else {}
    )
    if isinstance(approved_names, dict) and name in approved_names:
        raise PackageError(
            f"'{name}' is an official package name; community publishing cannot replace it"
        )
    community = registry.setdefault("packages", {})
    record = community.get(name, {})
    if not isinstance(record, dict):
        raise PackageError(f"Registry entry for '{name}' is invalid")
    versions = record.setdefault("versions", {})
    if not isinstance(versions, dict):
        raise PackageError(f"Version table for '{name}' is invalid")
    previous = versions.get(version)
    if isinstance(previous, dict) and previous.get("sha256") not in (None, digest):
        raise PackageError(
            f"{name}@{version} already exists with a different checksum; publish a new version"
        )

    public_base = base_url or os.environ.get("MGOA_PUBLISH_BASE_URL")
    if public_base:
        if not _URL_PATTERN.match(public_base):
            raise PackageError("MGOA_PUBLISH_BASE_URL must be an HTTP(S) URL")
        public_base = public_base.rstrip("/")
    elif repository == "Reaccionador2Jeje/Memingo":
        public_base = DEFAULT_REGISTRY.rsplit("/", 1)[0]
    else:
        owner, repository_name = repository.split("/", 1)
        public_base = f"https://{owner.lower()}.github.io/{repository_name}/mgoa"
    archive_name = archive.name
    archive_url = f"{public_base}/packages/{archive_name}"
    versions[version] = {
        "archive": archive_url,
        "sha256": digest,
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    record.update({
        "description": description,
        "latest": version,
        "versions": versions,
        "approved": False,
        "homepage": homepage,
    })
    if license_name:
        record["license"] = license_name
    community[name] = record

    index_content = json.dumps(
        registry, indent=2, ensure_ascii=False, sort_keys=True
    ) + "\n"
    checksum_content = f"{digest}  {archive_name}\n"

    ref = _github_api_request(
        "GET",
        f"/repos/{repository}/git/ref/heads/{urllib.parse.quote(branch, safe='/')}",
        token,
    )
    parent_sha = ref.get("object", {}).get("sha")
    if not parent_sha:
        raise PackageError(f"Could not resolve GitHub branch '{branch}'")
    parent = _github_api_request(
        "GET", f"/repos/{repository}/git/commits/{parent_sha}", token
    )
    base_tree = parent.get("tree", {}).get("sha")
    if not base_tree:
        raise PackageError("Could not resolve the GitHub mirror base tree")

    archive_blob = _github_create_blob(
        repository, token, archive.read_bytes(), encoding="base64"
    )
    checksum_blob = _github_create_blob(
        repository, token, checksum_content, encoding="utf-8"
    )
    index_blob = _github_create_blob(
        repository, token, index_content, encoding="utf-8"
    )
    tree = _github_api_request(
        "POST",
        f"/repos/{repository}/git/trees",
        token,
        {
            "base_tree": base_tree,
            "tree": [
                {
                    "path": f"site/mgoa/packages/{archive_name}",
                    "mode": "100644",
                    "type": "blob",
                    "sha": archive_blob,
                },
                {
                    "path": f"site/mgoa/packages/{archive_name}.sha256",
                    "mode": "100644",
                    "type": "blob",
                    "sha": checksum_blob,
                },
                {
                    "path": "site/mgoa/index.json",
                    "mode": "100644",
                    "type": "blob",
                    "sha": index_blob,
                },
            ],
        },
    )
    tree_sha = tree.get("sha")
    if not tree_sha:
        raise PackageError("GitHub did not create the package mirror tree")
    commit = _github_api_request(
        "POST",
        f"/repos/{repository}/git/commits",
        token,
        {
            "message": f"Publish MGOA package {name}@{version}",
            "tree": tree_sha,
            "parents": [parent_sha],
        },
    )
    commit_sha = commit.get("sha")
    if not commit_sha:
        raise PackageError("GitHub did not create the package publication commit")
    _github_api_request(
        "PATCH",
        f"/repos/{repository}/git/refs/heads/{urllib.parse.quote(branch, safe='/')}",
        token,
        {"sha": commit_sha, "force": False},
    )
    return {
        "name": name,
        "version": version,
        "archive": archive,
        "archive_url": archive_url,
        "sha256": digest,
        "registry_url": f"{public_base}/index.json",
        "commit": commit_sha,
        "repository": repository,
        "branch": branch,
    }

def install_registry_graph(project, requirements, registry_url=None):
    """Resolve registry metadata before installing exact package releases."""
    from .resolver import resolve, version
    packages, _ = _registry_packages(_load_registry(registry_url))
    catalog = {}
    for name, record in packages.items():
        releases = {}
        for tag, metadata in record.get("versions", {}).items():
            try:
                version(tag)
            except ValueError:
                continue
            if isinstance(metadata, dict):
                releases[tag] = metadata
        catalog[name] = releases
    try:
        graph = resolve({n:v or "*" for n,v in requirements.items()}, catalog)
    except (ValueError, TypeError) as exc:
        raise PackageError(str(exc)) from exc
    installed = []
    for name, record in graph.items():
        installed.append(install_package(project, name+"@"+record["version"], registry_url))
    lock_path = Path(project) / LOCKFILE
    lock = _read_lock(lock_path)
    lock["graph_version"] = 1
    lock["requirements"] = dict(requirements)
    for name, record in graph.items():
        lock["dependencies"][name]["requires"] = record.get("dependencies", {})
    _write_lock(lock_path, lock)
    return installed

def audit_project(project_directory="."):
    """Check installed package integrity against the lockfile, without executing code."""
    project = Path(project_directory).resolve()
    records = _read_lock(project / LOCKFILE)["dependencies"]
    results = []
    for name, record in sorted(records.items()):
        _validate_package_name(name)
        location = project / ".memingo" / "packages" / name
        expected = record.get("sha256") if isinstance(record, dict) else None
        status = "missing" if not location.is_dir() else (
            "unverified" if not expected else
            "ok" if _package_digest(location) == expected else "modified")
        results.append({"name":name,"status":status})
    return results

def restore_offline(project_directory="."):
    """Restore exact locked packages from verified local cache."""
    project = Path(project_directory).resolve()
    records = _read_lock(project / LOCKFILE)["dependencies"]
    sources = {}
    for name, record in records.items():
        _validate_package_name(name)
        version = _validate_version(record.get("version"))
        source = cache_root() / name / version
        if not source.is_dir() or not record.get("sha256") or _package_digest(source) != record["sha256"]:
            raise PackageError(f"Missing or corrupt cached package: {name}@{version}")
        sources[name] = source
    root = project / ".memingo"
    root.mkdir(parents=True, exist_ok=True)
    destination = root / "packages"
    with tempfile.TemporaryDirectory(prefix="restore-", dir=root) as temporary:
        stage = Path(temporary) / "packages"
        stage.mkdir()
        for name, source in sources.items():
            _copy_package(source, stage / name)
        backup = Path(temporary) / "previous"
        if destination.exists():
            destination.rename(backup)
        try:
            stage.rename(destination)
        except BaseException:
            if backup.exists():
                backup.rename(destination)
            raise
    return sorted(sources)

