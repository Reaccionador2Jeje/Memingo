"""Bulk installation, upgrade, inspection and repair for MGOA commands.

Global installations are independent of project dependency locks. Bulk
operations preserve source provenance and never auto-replace local packages.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

from .mgoa import (
    PackageError, ResolvedPackage, CURATED_RAW_INDEX, DEFAULT_REGISTRY,
    _app_install_paths, _catalog, _install_resolved_app, _package_digest,
    _registry_url, _resolve_catalog_release, _validate_package_name,
    _validate_version, _owned_launcher, _load_toml, _icon_root, _icon_target, bytecode_executables,
)


def _read_record(data_root, name):
    name = _validate_package_name(name)
    root = data_root / name
    record_path = root / "installed.json"
    if root.is_symlink() or record_path.is_symlink():
        raise PackageError("Symbolic link in application record")
    if not record_path.is_file():
        raise PackageError(f"Application '{name}' is not installed")
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise PackageError(f"Invalid installation record for {name}: {exc}") from exc
    if (not isinstance(record, dict) or record.get("name") != name
            or not isinstance(record.get("commands"), dict)
            or not isinstance(record.get("entries"), dict)):
        raise PackageError(f"Invalid installation record for {name}")
    _validate_version(record.get("version"))
    for command in record["commands"]:
        _validate_package_name(command, "executable command")
    return record


def _selected_names(data_root, names=None):
    if names is not None:
        return list(dict.fromkeys(_validate_package_name(name) for name in names))
    if not data_root.is_dir():
        return []
    return sorted(p.name for p in data_root.iterdir()
                  if not p.name.startswith(".") and (p / "installed.json").exists())


def _payload(data_root, record):
    root = data_root / record["name"]
    payload = root / record["version"]
    if root.is_symlink() or payload.is_symlink() or not payload.is_dir():
        raise PackageError("Installed package payload is missing or is a symbolic link")
    for path in payload.rglob("*"):
        if path.is_symlink():
            raise PackageError("Installed package contains a symbolic link")
    return payload


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _provenance(record):
    value = record.get("source")
    return value if isinstance(value, dict) else {}


def _manifest(payload):
    path = payload / "memingo.toml"
    if not path.is_file():
        path = payload / "package.toml"
    return _load_toml(path)


def _check_one(data_root, bin_root, name, system):
    report = {"name": name, "version": "?", "kind": "?", "source": "legacy",
              "commands": [], "status": "ok", "issues": [], "notes": []}
    issues, notes = report["issues"], report["notes"]
    try:
        record = _read_record(data_root, name)
        report.update(version=record["version"], kind=record.get("kind", "application"),
                      commands=sorted(record["commands"]),
                      source=_provenance(record).get("source", "legacy"))
        payload = _payload(data_root, record)
        expected = record.get("sha256")
        if expected:
            if _package_digest(payload) != expected:
                issues.append("Package payload checksum mismatch; reinstall from a trusted source")
        else:
            notes.append("Legacy installation lacks payload checksum; use repair to migrate")
        meta = _manifest(payload)
        package = meta.get("package", {})
        if package.get("name") != name or package.get("version") != record["version"]:
            issues.append("Package manifest name/version mismatch")
        if not record["commands"]:
            issues.append("No registered executable commands")
        for command in report["commands"]:
            launcher = bin_root / command
            if record["commands"][command] != str(launcher):
                issues.append(f"{command}: recorded launcher path differs from configured bin directory")
            if not _owned_launcher(launcher, data_root / name, record):
                issues.append(f"{command}: launcher missing or not MGOA-owned")
            else:
                if not os.access(launcher, os.X_OK):
                    issues.append(f"{command}: launcher is not executable")
                hashes = record.get("launcher_sha256", {})
                digest = hashes.get(command) if isinstance(hashes, dict) else None
                if not isinstance(hashes, dict):
                    issues.append("Invalid launcher checksums in installation record")
                if digest and _sha(launcher) != digest:
                    issues.append(f"{command}: launcher checksum mismatch")
            target = record["entries"].get(command)
            target_path = (payload / target).resolve() if isinstance(target, str) else None
            if target_path is None or payload.resolve() not in target_path.parents or not target_path.is_file():
                issues.append(f"{command}: program entry is missing or unsafe")
            on_path = shutil.which(command)
            if on_path and Path(on_path).resolve() != launcher.resolve():
                issues.append(f"{command}: a different executable takes precedence in PATH")
        declared_bytecode = bytecode_executables(meta)
        if declared_bytecode:
            compiled = record.get("bytecode_sha256", {})
            if not isinstance(compiled, dict) or set(compiled) != set(declared_bytecode):
                issues.append("Compiled executable records missing; run mgoa repair")
            else:
                for command, digest in compiled.items():
                    _validate_package_name(command, "executable command")
                    bundle = payload / ".memingo/bytecode" / (command + ".mgc")
                    if not bundle.is_file() or _sha(bundle) != digest:
                        issues.append(f"Compiled bytecode missing or changed: {command}")
        if meta.get("desktop"):
            if not isinstance(meta["desktop"], dict):
                issues.append("Desktop metadata is invalid")
            else:
                desktop_dir = Path("/usr/local/share/applications") if system else data_root.parent.parent / "applications"
                desktop = desktop_dir / f"mgoa-{name}.desktop"
                if desktop.is_symlink() or not desktop.is_file():
                    issues.append("Desktop entry missing or unsafe")
                elif record.get("desktop_sha256") and _sha(desktop) != record["desktop_sha256"]:
                    issues.append("Desktop entry has been modified")
                if record.get("desktop") != str(desktop):
                    issues.append("Desktop entry path is not registered")
                from .icons import manifest_icon
                icon = manifest_icon(payload, meta)
                icon_root = _icon_root(data_root, system)
                managed = record.get("icons")
                if managed is None and icon:
                    notes.append("Legacy icon installation; run mgoa repair to register theme icons")
                elif managed is not None:
                    if not isinstance(managed, dict):
                        issues.append("Invalid managed icon checksums")
                    else:
                        for relative, digest in managed.items():
                            target = _icon_target(icon_root, name, relative)
                            if not target.is_file() or _sha(target) != digest:
                                issues.append(f"Installed icon missing or modified: {relative}")
                        if icon and not managed:
                            notes.append("Only source icon installed; optional PNG compiler unavailable")
                        if icon and managed and desktop.is_file():
                            if f"Icon=mgoa-{name}" not in desktop.read_text(encoding="utf-8").splitlines():
                                issues.append("Desktop entry does not reference its registered icon")
                if meta["desktop"].get("backend") == "gtk3-vte":
                    from .terminal import available, DEPENDENCIES
                    if not available():
                        notes.append("Native GTK/VTE dependencies missing: " + DEPENDENCIES)
        runtime = record.get("runtime")
        if runtime and (not isinstance(runtime, str) or not Path(runtime).is_file() or not os.access(runtime, os.X_OK)):
            issues.append("Recorded Memingo runtime missing; repair after reinstalling Memingo")
        elif runtime and shutil.which("memingo") and Path(runtime).resolve() != Path(shutil.which("memingo")).resolve():
            issues.append("Launcher uses a different Memingo runtime from PATH; run mgoa repair")
    except (PackageError, OSError, ValueError, TypeError) as exc:
        issues.append(str(exc))
    report["status"] = "broken" if issues else ("legacy" if report["source"] == "legacy" or any("Legacy" in n for n in notes) else "ok")
    return report


def doctor_apps(names=None, system=False):
    """Check store integrity, ownership, executable permission and desktop menu."""
    data_root, bin_root = _app_install_paths(system)
    runtime = shutil.which("memingo")
    path_dirs = {Path(p or ".").expanduser().resolve() for p in os.environ.get("PATH", "").split(os.pathsep)}
    env_issues = []
    if not runtime:
        env_issues.append("Memingo executable is missing from PATH")
    if bin_root.resolve() not in path_dirs:
        env_issues.append(f"Executable directory is not in PATH: {bin_root}")
    reports = [_check_one(data_root, bin_root, name, system) for name in _selected_names(data_root, names)]
    return {"runtime": runtime, "bin": str(bin_root), "store": str(data_root), "issues": env_issues,
            "packages": reports, "healthy": not env_issues and not any(r["issues"] for r in reports)}


def _success(result, action):
    return {"name": result["name"], "version": result["version"], "status": action,
            "commands": result["commands"], "warnings": result.get("warnings", [])}


def _failure(name, exc):
    return {"name": name, "version": "?", "status": "error", "message": str(exc), "commands": []}


def repair_apps(names=None, system=False):
    """Recreate launchers and menu integration from intact local payloads."""
    data_root, _ = _app_install_paths(system)
    results = []
    for name in _selected_names(data_root, names):
        try:
            record = _read_record(data_root, name)
            payload = _payload(data_root, record)
            if record.get("sha256") and _package_digest(payload) != record["sha256"]:
                raise PackageError("Package checksum mismatch; reinstall this version from its trusted source")
            result = _install_resolved_app(ResolvedPackage(
                path=payload, archive_sha256=record.get("archive_sha256", ""),
                release={"_resolved_name": name, "_resolved_version": record["version"]},
                source=_provenance(record), approved=record.get("approved") is True,
            ), system)
            results.append(_success(result, "repaired"))
        except (PackageError, ValueError, OSError, TypeError) as exc:
            results.append(_failure(name, exc))
    return results


def _catalog_snapshot(registry_url=None, curated=False):
    requested = _registry_url(registry_url)
    # The GitHub mirror is the version-controlled approved catalog. Bulk
    # install should not include arbitrary community uploads.
    if curated and requested == DEFAULT_REGISTRY:
        requested = CURATED_RAW_INDEX
    return _catalog(requested)


def _record_latest(name, catalog, approved_default, approved_only=False):
    _validate_package_name(name)
    record = catalog.get(name)
    if not isinstance(record, dict):
        raise PackageError("Package not found in registry")
    approved = record.get("approved", approved_default) is True
    if approved_only and not approved:
        raise PackageError("Package is not part of the approved catalog")
    latest = _validate_version(record.get("latest"))
    versions = record.get("versions")
    release = versions.get(latest, {}) if isinstance(versions, dict) else {}
    if not isinstance(release, dict) or not re.fullmatch(r"(?:sha256:)?[a-fA-F0-9]{64}", str(release.get("sha256") or release.get("integrity") or "")):
        raise PackageError("Bulk installation requires a valid registry SHA-256 checksum")
    return latest


def _version_order(value):
    """Order stable numeric versions and distinguish prerelease from stable."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-([^+]+))?(?:\+.+)?", value)
    if not match:
        return None
    return tuple(int(v) for v in match.groups()[:3]) + (0 if match.group(4) else 1,)


def _prevent_downgrade(current, latest):
    a, b = _version_order(current), _version_order(latest)
    if a is not None and b is not None and b < a:
        raise PackageError(f"Registry latest {latest} is older than installed {current}; refusing downgrade")


def install_catalog(registry_url=None, system=False):
    """Install only the approved catalog, preserving local and URL packages."""
    data_root, _ = _app_install_paths(system)
    url, catalog, approved_default = _catalog_snapshot(registry_url, curated=True)
    results = []
    for name, available in sorted(catalog.items()):
        if not isinstance(available, dict) or available.get("approved", approved_default) is not True:
            continue
        try:
            latest = _record_latest(name, catalog, approved_default, approved_only=True)
            previous = None
            if (data_root / name / "installed.json").exists():
                previous = _read_record(data_root, name)
                provenance = _provenance(previous)
                if provenance.get("source") in {"local", "url"}:
                    results.append({"name": name, "version": previous["version"], "commands": sorted(previous["commands"]),
                                    "status": "skipped", "message": "Local/URL installation preserved"})
                    continue
                _prevent_downgrade(previous["version"], latest)
            resolved = _resolve_catalog_release(name, latest, url, catalog, approved_default)
            if not resolved.approved:
                raise PackageError("Release is not approved")
            if previous and not _provenance(previous):
                if previous["version"] != latest or _package_digest(_payload(data_root, previous)) != _package_digest(resolved.path):
                    raise PackageError("Legacy installation differs from the approved release; install explicitly to switch source")
            result = _install_resolved_app(resolved, system)
            results.append(_success(result, "installed" if previous is None else "refreshed"))
        except (PackageError, ValueError, OSError, TypeError) as exc:
            results.append(_failure(name, exc))
    if not results:
        raise PackageError("No approved packages in this registry")
    return results


def upgrade_apps(names=None, registry_url=None, system=False):
    """Upgrade registry installations, loading each registry at most once."""
    data_root, _ = _app_install_paths(system)
    results, catalogs = [], {}
    for name in _selected_names(data_root, names):
        try:
            record = _read_record(data_root, name)
            source = _provenance(record)
            if source.get("source") != "registry":
                results.append({"name": name, "version": record["version"], "commands": sorted(record["commands"]),
                                "status": "skipped", "message": "Not a verified registry installation; install explicitly to switch source"})
                continue
            requested = registry_url or source.get("registry") or DEFAULT_REGISTRY
            if registry_url is None and requested == DEFAULT_REGISTRY and record.get("approved") is True:
                try:
                    if CURATED_RAW_INDEX not in catalogs:
                        catalogs[CURATED_RAW_INDEX] = _catalog_snapshot(CURATED_RAW_INDEX)
                    _, mirror, mirror_approved = catalogs[CURATED_RAW_INDEX]
                    candidate = mirror.get(name, {})
                    if (candidate.get("approved", mirror_approved) is True
                            and _version_order(candidate.get("latest", "")) is not None
                            and _version_order(record["version"]) is not None
                            and _version_order(candidate["latest"]) >= _version_order(record["version"])):
                        requested = CURATED_RAW_INDEX
                except (PackageError, TypeError, ValueError):
                    pass
            if requested not in catalogs:
                catalogs[requested] = _catalog_snapshot(requested)
            url, catalog, approved_default = catalogs[requested]
            latest = _record_latest(name, catalog, approved_default)
            _prevent_downgrade(record["version"], latest)
            if latest == record["version"]:
                results.append({"name": name, "version": latest, "commands": sorted(record["commands"]), "status": "up-to-date"})
                continue
            resolved = _resolve_catalog_release(name, latest, url, catalog, approved_default)
            if record.get("approved") is True and not resolved.approved:
                raise PackageError("Refusing to upgrade an approved package to an unapproved release")
            result = _install_resolved_app(resolved, system)
            results.append(_success(result, "upgraded"))
        except (PackageError, ValueError, OSError, TypeError) as exc:
            results.append(_failure(name, exc))
    return results
