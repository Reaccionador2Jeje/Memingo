import argparse
import json
import os
import sys

from . import __version__
from .cli import (
    banner, heading, key_value, success, info, table, error, panel, status_bar,
    tip, command_header, CYAN, GREEN, YELLOW,
)
from .completion import mgoa_completion
from .app_manager import doctor_apps, install_catalog, repair_apps, upgrade_apps
from .auth import AuthError, login as atdev_login, logout as atdev_logout, user_info
from .mgoa import (
    PackageError, add_package, install_project, list_installed, package_info,
    publish_package, publish_to_atdev, publish_to_mirror, remove_package, search_registry,
    install_app, list_apps, remove_app, audit_project, restore_offline, expose_project_packages,
)


def _show_batch(results):
    if not results:
        info("No installed applications to process")
        return 0
    table(["package", "version", "status", "commands"], [
        [row["name"], row["version"], row["status"], ", ".join(row.get("commands", []))]
        for row in results
    ])
    for row in results:
        if row.get("message"):
            (error if row["status"] == "error" else info)(f"{row['name']}: {row['message']}")
        for warning in row.get("warnings", []):
            info(f"{row['name']}: {warning}")
    failures = sum(row["status"] == "error" for row in results)
    success(f"{len(results) - failures} package(s) processed; {failures} error(s)")
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="mgoa",
        description="Package manager for Memingo",
    )
    parser.add_argument("--version", action="version", version=f"mgoa {__version__}")
    parser.add_argument("--registry", help="Package registry URL (defaults to the official registry)")
    subparsers = parser.add_subparsers(dest="command")

    search_parser = subparsers.add_parser("search", help="Search packages in a registry")
    search_parser.add_argument("query", nargs="?", default="")
    search_parser.add_argument("--registry", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    info_parser = subparsers.add_parser("info", help="Show package metadata from a registry")
    info_parser.add_argument("package")
    info_parser.add_argument("--registry", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    list_parser = subparsers.add_parser("list", help="List installed project packages")
    list_parser.add_argument("--project", default=".")

    add_parser = subparsers.add_parser("add", help="Install a package into a project and register its global command")
    add_parser.add_argument(
        "spec",
        help="name, name@version, local .mgo file or directory, HTTP(S) archive URL, or ZIP archive",
    )
    add_parser.add_argument("--project", default=".")
    add_parser.add_argument("--project-only", action="store_true", help="Install only the dependency, without a global command")
    add_parser.add_argument("--registry", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    expose_parser = subparsers.add_parser("expose", help="Create global commands for previously added packages without downloading again")
    expose_parser.add_argument("names", nargs="*", help="One or more already-installed package names")
    expose_parser.add_argument("--all", action="store_true", help="Expose every installed dependency of this project")
    expose_parser.add_argument("--project", default=".")

    install_parser = subparsers.add_parser("install", help="Install a package command globally, or project dependencies when no package is given")
    install_parser.add_argument("spec", nargs="?", help="Package name or name@version; omit to install project dependencies")
    install_parser.add_argument("--project", default=".", help="Project directory when no package is specified")
    install_parser.add_argument("--system", action="store_true", help="Install commands for all users under /usr/local (requires root)")
    install_parser.add_argument("--registry", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    install_parser.add_argument("--offline", action="store_true", help="Restore locked dependencies from local cache")
    install_parser.add_argument("--all", action="store_true", help="Install all approved catalog packages as commands")
    audit_parser = subparsers.add_parser("audit", help="Check installed package integrity")
    audit_parser.add_argument("--project", default=".")
    restore_parser = subparsers.add_parser("restore", help="Restore verified packages from cache")
    restore_parser.add_argument("--project", default=".")

    update_parser = subparsers.add_parser("update", help="Update project dependencies")
    update_parser.add_argument("directory", nargs="?", default=".")
    update_parser.add_argument("--registry", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    remove_parser = subparsers.add_parser("remove", help="Remove an installed package")
    remove_parser.add_argument("name")
    remove_parser.add_argument("--project", default=".")

    publish_parser = subparsers.add_parser(
        "publish", help="Publish a Memingo project or package to the GitHub Pages mirror"
    )
    publish_parser.add_argument("directory", nargs="?", default=".")
    publish_parser.add_argument("--output", default="dist", help="Local archive output directory")
    publish_parser.add_argument("--repository", help="Mirror repository (default: MGOA_PUBLISH_REPOSITORY)")
    publish_parser.add_argument("--branch", help="Mirror branch (default: MGOA_PUBLISH_BRANCH or main)")
    publish_parser.add_argument("--base-url", help="Public mirror base URL (default: GitHub Pages URL)")
    publish_parser.add_argument("--mirror", action="store_true", help="Publish to the legacy GitHub Pages mirror instead of AtDev Accounts")

    app_install_parser = subparsers.add_parser("install-app", help="Install a standalone executable package")
    app_install_parser.add_argument("spec", help="Package name or name@version")
    app_install_parser.add_argument("--system", action="store_true", help="Install globally under /usr/local (requires root)")
    app_install_parser.add_argument("--registry", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    app_update_parser = subparsers.add_parser("update-app", help="Install the latest version of a standalone application")
    app_update_parser.add_argument("spec", help="Installed package name or name@version")
    app_update_parser.add_argument("--system", action="store_true")
    app_update_parser.add_argument("--registry", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    app_remove_parser = subparsers.add_parser("remove-app", help="Remove a standalone executable package")
    app_remove_parser.add_argument("name")
    app_remove_parser.add_argument("--system", action="store_true")
    apps_parser = subparsers.add_parser("apps", help="List standalone applications installed by MGOA")
    apps_parser.add_argument("--system", action="store_true")

    apps_parser.add_argument("--json", action="store_true", help="Machine-readable installation records")

    upgrade_parser = subparsers.add_parser("upgrade", help="Upgrade installed registry commands")
    upgrade_parser.add_argument("names", nargs="*", help="Installed package names")
    upgrade_parser.add_argument("--all", action="store_true", help="Upgrade all registry applications")
    upgrade_parser.add_argument("--system", action="store_true")
    upgrade_parser.add_argument("--registry", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    repair_parser = subparsers.add_parser("repair", help="Rebuild missing launchers and desktop entries offline")
    repair_parser.add_argument("names", nargs="*", help="Installed package names")
    repair_parser.add_argument("--all", action="store_true", help="Repair every installed application")
    repair_parser.add_argument("--system", action="store_true")

    doctor_parser = subparsers.add_parser("doctor", help="Diagnose installed command paths, checksums and desktop entries")
    doctor_parser.add_argument("names", nargs="*", help="Installed package names; omit to inspect all")
    doctor_parser.add_argument("--system", action="store_true")
    doctor_parser.add_argument("--json", action="store_true", help="Machine-readable diagnosis")

    login_parser = subparsers.add_parser("login", help="Sign in with your AtDev Accounts")
    login_parser.add_argument("--no-browser", action="store_true", help="Print the sign-in URL instead of opening a browser")
    subparsers.add_parser("logout", help="Sign out from AtDev Accounts on this device")
    subparsers.add_parser("whoami", help="Show the signed-in AtDev Accounts identity")

    completion_parser = subparsers.add_parser("completion", help="Print shell completion scripts")
    completion_parser.add_argument("shell", choices=("bash", "zsh", "fish"))

    args = parser.parse_args(argv)

    try:
        if args.command not in {None, "completion"} and not getattr(args, "json", False):
            command_header("mgoa", args.command)
        if args.command is None:
            banner(__version__, "MEMINGO PACKAGE MANAGER")
            status_bar([
                ("Registry", "mgoa", CYAN),
                ("Packages", "ready", GREEN),
                ("Version", __version__, YELLOW),
            ])
            panel("Package console", [
                "mgoa login              Sign in with AtDev Accounts",
                "mgoa whoami             Show your AtDev identity",
                "mgoa logout             Remove the local AtDev session",
                "mgoa search <text>      Find packages",
                "mgoa add <package>      Install a library and its command",
                "mgoa expose --all      Register commands from existing project packages",
                "mgoa install <package>  Install package commands globally",
                "mgoa install --all      Install all approved catalog commands",
                "mgoa upgrade --all      Upgrade registry applications",
                "mgoa doctor             Diagnose installed applications",
                "mgoa repair --all       Restore command launchers offline",
                "mgoa install            Install project dependencies",
                "mgoa list               Inspect installed dependencies",
                "mgoa publish <dir>      Publish a package to AtDev Accounts",
            ])
            tip("Use mgoa --help for the complete command catalog.")
            return 0
        if args.command == "login":
            profile = atdev_login(open_browser=not args.no_browser)
            heading("Signed in with AtDev Accounts")
            key_value([
                ("Name", profile.get("name") or "AtDev user"),
                ("Email", profile.get("email") or "-"),
                ("AtDev ID", profile.get("sub") or "-"),
            ])
            success("Your MGOA CLI session is ready.")
            return 0
        if args.command == "logout":
            if atdev_logout():
                success("Signed out from AtDev Accounts on this device.")
            else:
                info("No saved AtDev Accounts session was found.")
            return 0
        if args.command == "whoami":
            profile = user_info()
            heading("AtDev Accounts identity")
            key_value([
                ("Name", profile.get("name") or "AtDev user"),
                ("Email", profile.get("email") or "-"),
                ("AtDev ID", profile.get("sub") or "-"),
            ])
            return 0
        if args.command == "completion":
            print(mgoa_completion(args.shell), end="")
            return 0
        if args.command == "search":
            matches = search_registry(args.query, args.registry)
            if not matches:
                info("No packages found")
                return 0
            table(
                ["package", "latest", "source", "description"],
                [
                    [
                        package["name"],
                        package["latest"],
                        package["source"],
                        package["description"],
                    ]
                    for package in matches
                ],
            )
            return 0
        if args.command == "info":
            details = package_info(args.package, args.registry)
            heading(f"Package {details['name']}", details["registry"])
            key_value([
                ("Latest", details["latest"] or "unknown"),
                ("Source", details["source"]),
                ("Approved", "yes" if details["approved"] else "no"),
                ("Description", details["description"] or "-"),
            ])
            if details["versions"]:
                table(
                    ["version", "sha256", "archive"],
                    [
                        [release["version"], release["sha256"] or "-", release["archive"] or "-"]
                        for release in details["versions"]
                    ],
                )
            return 0
        if args.command == "list":
            packages = list_installed(args.project)
            if not packages:
                info("No installed packages")
                return 0
            heading("Installed packages", args.project)
            table(
                ["package", "requested", "locked", "source", "approved", "installed"],
                [
                    [
                        package["name"],
                        str(package["requested"]),
                        str(package["version"]),
                        package["source"],
                        "yes" if package["approved"] else "no",
                        "yes" if package["installed"] else "no",
                    ]
                    for package in packages
                ],
            )
            return 0
        if args.command in {"install-app", "update-app"}:
            installed = install_app(args.spec, args.registry, system=args.system)
            heading("Application installed", f"{installed['name']}@{installed['version']}")
            for command in installed["commands"]:
                success(f"Command available: {command}")
            if installed.get("desktop"):
                success("Desktop application registered: " + installed["desktop"])
            if installed.get("icons"):
                success(f"Registered {len(installed['icons'])} application icon assets")
            for warning in installed.get("warnings", []):
                info(warning)
            if not args.system:
                info("If the command is not found, add ~/.local/bin to PATH.")
            return 0
        if args.command == "remove-app":
            remove_app(args.name, system=args.system)
            success(f"Removed standalone application {args.name}")
            return 0
        if args.command == "apps":
            applications = list_apps(system=args.system)
            if args.json:
                print(json.dumps(applications, ensure_ascii=False, indent=2))
                return 0
            if not applications:
                info("No standalone applications installed")
                return 0
            table(["package", "version", "type", "commands"], [
                [item.get("name", "?"), item.get("version", "?"), item.get("kind", "application"), ", ".join(item.get("commands", {}).keys())]
                for item in applications
            ])
            return 0
        if args.command == "doctor":
            report = doctor_apps(args.names or None, args.system)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                heading("MGOA application diagnostics")
                key_value([("Runtime", report["runtime"] or "missing"), ("Commands", report["bin"]), ("Store", report["store"])])
                for issue in report["issues"]:
                    error(issue)
                table(["package", "version", "status", "commands"], [
                    [p["name"], p["version"], p["status"], ", ".join(p["commands"])]
                    for p in report["packages"]
                ])
                for package in report["packages"]:
                    for issue in package["issues"]:
                        error(f"{package['name']}: {issue}")
                    for note in package["notes"]:
                        info(f"{package['name']}: {note}")
            return 0 if report["healthy"] else 1
        if args.command in {"upgrade", "repair"}:
            if bool(args.names) == args.all:
                raise PackageError(f"Use mgoa {args.command} --all or provide package names, not both")
            names = None if args.all else args.names
            results = (upgrade_apps(names, args.registry, args.system) if args.command == "upgrade"
                       else repair_apps(names, args.system))
            return _show_batch(results)
        if args.command in {"add", "expose"}:
            if args.command == "add":
                installed = add_package(args.project, args.spec, args.registry)
                heading("Package installed")
                success(f"{installed['name']}@{installed['version']}")
                if args.project_only:
                    return 0
                if os.name == "nt":
                    info("Global executable installation is currently available on Linux and macOS.")
                    return 0
                names = [installed["name"]]
            else:
                if args.all == bool(args.names):
                    raise PackageError("Use mgoa expose --all or provide package names, not both")
                names = None if args.all else args.names
            registered, failures = expose_project_packages(args.project, names)
            for package in registered:
                for command in package["commands"]:
                    success(f"Command available globally: {command}")
                if package.get("desktop"):
                    success("Desktop application registered: " + package["desktop"])
                for message in package.get("warnings", []):
                    info(message)
            for failure in failures:
                error(f"{failure['name']}: {failure['error']}")
            if registered:
                info("If the command is not found, add ~/.local/bin to PATH.")
            return 1 if failures else 0
        if args.command == "audit":
            results = audit_project(args.project)
            table(["package", "integrity"], [[r["name"], r["status"]] for r in results])
            return 1 if any(r["status"] != "ok" for r in results) else 0
        if args.command == "restore" or (args.command == "install" and args.offline):
            if args.command == "install" and (args.spec or args.system or args.all):
                raise PackageError("--offline is only supported for project dependencies")
            restored = restore_offline(args.project)
            success(f"{len(restored)} package(s) restored from cache")
            return 0
        if args.command == "install":
            if args.all:
                if args.spec:
                    raise PackageError("Use --all or a package name, not both")
                return _show_batch(install_catalog(args.registry, args.system))
            if args.spec:
                installed = install_app(args.spec, args.registry, system=args.system)
                heading("Application installed", f"{installed['name']}@{installed['version']}")
                for command in installed["commands"]:
                    success(f"Command available globally: {command}")
                if installed.get("desktop"):
                    success("Desktop application registered: " + installed["desktop"])
                if installed.get("icons"):
                    success(f"Registered {len(installed['icons'])} application icon assets")
                for warning in installed.get("warnings", []):
                    info(warning)
                if not args.system:
                    info("Ensure ~/.local/bin is in PATH to run the command from any directory.")
            else:
                if args.system:
                    raise PackageError("--system requires a package name; use 'mgoa install <package> --system'.")
                installed = install_project(args.project, args.registry)
                heading("Dependencies installed", str(len(installed)))
                success(f"{len(installed)} package(s) ready")
            return 0
        if args.command == "update":
            installed = install_project(args.directory, args.registry, frozen=False)
            heading("Dependencies updated", str(len(installed)))
            success(f"{len(installed)} package(s) ready")
            return 0
        if args.command == "remove":
            remove_package(args.project, args.name)
            success(f"Removed package {args.name}")
            return 0
        if args.command == "publish":
            if args.mirror:
                published = publish_to_mirror(
                    args.directory,
                    args.output,
                    repository=args.repository,
                    branch=args.branch,
                    base_url=args.base_url,
                )
                heading("Package published to GitHub Pages mirror")
                success(f"{published['name']}@{published['version']}")
                info(f"Archive: {published['archive_url']}")
                info(f"Registry: {published['registry_url']}")
                info(f"Commit: {published['commit']}")
            else:
                if args.repository or args.branch or args.base_url:
                    raise PackageError("--repository, --branch and --base-url require --mirror.")
                published = publish_to_atdev(args.directory, args.output)
                heading("Package published to AtDev MGOA Registry")
                success(f"{published['name']}@{published['version']}")
                info(f"Archive: {published['archive_url']}")
                info(f"SHA-256: {published['sha256']}")
            return 0
        banner(__version__, "MEMINGO PACKAGE MANAGER")
        parser.print_help()
        return 2
    except (PackageError, AuthError, FileNotFoundError, ValueError) as exception:
        error(f"mgoa: {exception}")
        return 1
    except KeyboardInterrupt:
        print("\nmgoa interrupted.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        return 0
    except Exception as exception:
        error(f"mgoa: unexpected error: {exception}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

