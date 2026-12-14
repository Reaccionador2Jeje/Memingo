"""Shared configuration defaults for Memingo and mgoa."""

from . import __version__


DEFAULT_REGISTRY = "https://atdev-accounts.cristopheriguaran-7.workers.dev/api/mgoa/registry"
DEFAULT_MANIFEST = "memingo.toml"
DEFAULT_LOCKFILE = "memingo.lock.json"
DEFAULT_ENTRY = "main.mgo"

DEFAULT_USER_CONFIG = f"""[memingo]
version = "{__version__}"
registry = "{DEFAULT_REGISTRY}"
auto_update = false
telemetry = false

[runtime]
color = true
editor = "vscode"
"""

DEFAULT_PROJECT_ENV_TEMPLATE = """# Local Memingo environment variables
# CONFIG_JSON={"mode":"dev"}
"""
