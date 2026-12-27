# MGOA public package publishing

MGOA's primary registry is served by AtDev Accounts. Community package ownership is tied to the immutable AtDev account ID, and public installation does not require signing in. The GitHub Pages catalog remains the curated official catalog and legacy publishing mirror.

## Publish to AtDev Accounts from the CLI

Sign in once:

```bash
mgoa login
mgoa whoami
```

A publishable directory contains `memingo.toml` (or `package.toml`) with a `[package]` section, a valid name and version, and an existing entry file:

```toml
[package]
name = "cool-kit"
version = "1.2.0"
entry = "main.mgo"
description = "A useful Memingo package"
license = "MIT"
```

Then publish using the saved AtDev session:

```bash
mgoa publish .
```

For a command package, also declare its launchers:

```toml
[executables]
cool-tool = "main.mgo"
```

The CLI builds a ZIP, calculates its SHA-256 digest, and uploads the package metadata and archive directly to the AtDev Accounts API. The API enforces ownership, official-name protection, immutable versions and an 8 MiB archive limit. The CLI never needs a GitHub token for this flow.

The session is stored outside the project in the user's private configuration directory. Run `mgoa login` again after the short-lived access token expires, or `mgoa logout` to remove it.

## Publish to the legacy GitHub Pages mirror

The GitHub Pages mirror remains available for maintainers who need direct GitHub publication. Its registry index and package archives are stored in:

- Registry index: `https://reaccionador2jeje.github.io/Memingo/mgoa/index.json`
- Package archives: `https://reaccionador2jeje.github.io/Memingo/mgoa/packages/`
- Repository source directory: `site/mgoa/`

The official package catalog remains in the curated `approved.packages` section. Community publications are added to the separate top-level `packages` table and are **not automatically approved**. Publishing cannot overwrite an official package name.

## Publish a project or package to the mirror

A publishable directory contains `memingo.toml` (or `package.toml`) with a `[package]` section, a valid name and version, and an existing entry file:

```toml
[package]
name = "cool-kit"
version = "1.2.0"
entry = "main.mgo"
description = "A useful Memingo package"
license = "MIT"
```

Create a GitHub token with **Contents: read and write** permission for `Reaccionador2Jeje/Memingo`. Keep it private and expose it only in the publishing shell:

```bash
export MGOA_PUBLISH_TOKEN="YOUR_GITHUB_TOKEN"
mgoa publish --mirror .
```

MGOA also accepts:

- `MGOA_PUBLISH_REPOSITORY` (default: `Reaccionador2Jeje/Memingo`)
- `MGOA_PUBLISH_BRANCH` (default: `main`)
- `MGOA_PUBLISH_BASE_URL` (optional public mirror base URL; defaults to the GitHub Pages URL derived from the repository)

Or pass `--repository owner/name`, `--branch branch-name` and `--base-url https://example.github.io/project/mgoa` together with `--mirror` to the publish command. The token is never stored in the project manifest, package archive, lockfile, or repository.

## What publication does

1. Validates the project manifest and entry point.
2. Builds a ZIP archive and SHA-256 checksum locally.
3. Reads the current Pages index from the configured repository branch.
4. Adds the release to the community package table, preserving the curated catalog.
5. Creates one Git commit containing the archive, checksum and updated index.
6. Advances the configured branch without force-pushing.

The files are committed under `site/mgoa/packages/` and `site/mgoa/index.json`. The repository's GitHub Pages deployment must publish the `site/` directory for the new release to become public. The package manager never claims a release is live merely because the Git commit was created; the Pages deployment is a separate GitHub Actions step.

A version is immutable: attempting to publish the same name and version with a different archive checksum is rejected. Publish a new version instead.

## Install

After a release is public in the registry, install a library into a project with:

```bash
mgoa add cool-kit
```

Install a package that declares `[executables]` as a global command with:

```bash
mgoa install hello-command
```

This installs package files under `~/.local/share/mgoa/apps/` and command launchers under `~/.local/bin/`. Ensure `~/.local/bin` is in your `PATH`. For a system-wide installation, use `sudo mgoa install hello-command --system`; package data goes under `/usr/local/lib/mgoa/apps/` and launchers under `/usr/local/bin/`.

Running `mgoa install` without a package name still installs the current project's dependencies. Use `mgoa install --project ./path/to/project` to select another project.

The installer verifies the archive SHA-256, package name and version, executable paths, and that the commands declared by the archive match the registry metadata. It refuses to overwrite a command already owned by another program.

## Sign in to AtDev Accounts from the CLI

The CLI supports the same AtDev developer identity as the registry website:

```bash
mgoa login
mgoa whoami
mgoa logout
```

`mgoa login` opens AtDev Accounts in the system browser and completes an OAuth 2.0 Authorization Code + PKCE flow through a temporary localhost callback. On Termux installations where automatic browser launching is unavailable, use `mgoa login --no-browser` and open the printed URL. The CLI stores its short-lived access token in the private user config directory, not in the project. Re-run `mgoa login` after the token expires.

## Publish from the website with AtDev Accounts

Open the [MGOA Registry](https://reaccionador2jeje.github.io/Memingo/mgoa/), sign in with AtDev Accounts, complete the package metadata, and upload a ZIP containing `memingo.toml` (or `package.toml`) and the package files. The current website upload limit is 8 MiB.

For a command-line application, declare commands in the package manifest:

```toml
[executables]
hello-command = "main.mgo"
```

Then enter the same mapping in the website's **Comandos globales (JSON)** field:

```json
{"hello-command":"main.mgo"}
```

The AtDev Accounts API records the immutable AtDev user ID as the package owner. Only that account can publish later versions or update its package metadata. Versions cannot be overwritten; publish a new version instead.


## Standalone applications (Linux and macOS)

Packages may optionally declare executable commands in their manifest:

```toml
[package]
name = "hello-command"
version = "0.1.0"
entry = "main.mgo"

[executables]
hello-command = "main.mgo"
```

Install a command-line application globally (the command is available from any working directory):

```bash
mgoa install hello-command
```

By default, MGOA installs the package under `~/.local/share/mgoa/apps/` and creates command launchers under `~/.local/bin/`. Add `~/.local/bin` to your `PATH` if needed. The launcher runs the declared Memingo source file through the installed `memingo` command.

For a machine-wide installation, use `sudo mgoa install hello-command --system`. System applications are stored under `/usr/local/lib/mgoa/apps/` and launchers under `/usr/local/bin/`.

Manage standalone applications with:

```bash
mgoa apps
mgoa remove-app hello-command
```

By default, `mgoa add` installs a library into the current project's `.memingo/packages/` and exposes its global command. Use `--project-only` to keep dependencies private. A package without an `[executables]` table gets an automatically generated command for its public rituals. MGOA refuses to overwrite an existing command that it does not already own.


## Native graphical applications on Linux

For a Memingo desktop application, declare an executable and desktop integration:

```toml
[package]
name = "example-app"
version = "0.1.0"
type = "application"
entry = "main.mgo"

[executables]
example-app = "main.mgo"

[desktop]
name = "Example App"
exec = "example-app"
category = "Utility"
icon = "icon.svg"
comment = "Example desktop application"
```

MGOA creates executable wrappers in `~/.local/bin` (or the configured
`MGOA_BIN_DIR`) and a desktop entry in
`${XDG_DATA_HOME:-~/.local/share}/applications`. The menu entry uses the absolute
wrapper path. The package can be installed without sudo, run from any directory
and removed by `mgoa remove-app example-app`. Use `mgoa update-app example-app`
to reinstall the latest registry version. Shell startup files are configured by
Memingo's installer; open a fresh terminal after initial runtime installation.

The interpreter exposes `program_args()` for command arguments (including
flags and spaces), `program_is_entry()` to distinguish direct execution from
imports, and `borrow "./helper.mgo" as helper` for local project-relative
modules. Relative module imports are restricted to the project directory.

### Application icon compiler (Memingo 1.0 alpha 5)

Declare `icon = "assets/icon.svg"` (or a PNG) in `[desktop]`. Icons must
be regular, package-relative files, not symbolic links, URLs or paths outside
the project. SVG supports static, self-contained artwork with shapes, text,
gradients, masks and local references; scripts, external references, DTDs,
embedded images and style sheets are rejected. PNG files are limited to
4096 × 4096 pixels and both source formats to 8 MiB.

```sh
# Optional Linux rasterizer (already available on many GTK desktops)
sudo apt install python3-gi gir1.2-gdkpixbuf-2.0 librsvg2-common
memingo icon check .
memingo icon build . --output dist/icons
memingo build .
mgoa install .
```

The icon compiler generates transparent, aspect-preserving PNGs at 16, 24,
32, 48, 64, 96, 128, 256 and 512 pixels and preserves the original scalable SVG.
`memingo build` compiles the assets into the build directory alongside the
project archive; the archive always includes the source icon. MGOA validates it
during publication and compiles it again offline during installation. All
registered icons live under `${XDG_DATA_HOME:-~/.local/share}/icons/hicolor`
(or `/usr/local/share/icons/hicolor` for a system install). The menu's
`Icon=mgoa-example-app` uses this stable name across upgrades, and
`StartupWMClass` identifies the matching native window. If the optional
rasterizer is missing, MGOA keeps the SVG or original PNG and reports a warning.

The manifest icon is applied automatically by `gui.window` (Tk) and
`gui.terminal` (GTK/VTE). For Tk you can also set a package-relative icon
explicitly: `gui.window("Example", 640, 480, "assets/icon.png")` or
`window.set_icon("assets/other.png")`. `gui.app_icon()` returns the resolved
manifest asset path or an empty string. Tk requires the optional renderer for
SVG window icons. Manual launches with `memingo run .` select the declared
desktop executable. Dock/taskbar presentation depends on the desktop shell.

Use `mgoa doctor example-app` to detect missing or modified icon assets,
`mgoa repair example-app` to rebuild them locally, and
`mgoa remove-app example-app` to unregister them. Previously installed
applications can gain icon integration using repair without republishing their
unchanged packages.

### MingoTerm and VTE

MingoTerm configures its native terminal through `gui.terminal(profile, args)`.
It uses GTK 3 and VTE's PTY engine rather than a text widget. A graphical session and
the distribution's PyGObject packages are required. For Debian, Ubuntu and AnduinOS:

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91
mgoa install mingoterm
mingoterm
```

The optional manifest setting `backend = "gtk3-vte"` lets MGOA report the
required native libraries without attempting privileged package installation.

## Executable commands for libraries and existing installations

Starting with the updated Memingo 1.0 runtime, an explicit package install
also creates a global command even if the package is a library without
an `[executables]` table. The library remains importable from Memingo.
Declared application commands and graphical desktop entries still take
priority.

```sh
mgoa add randomkit          # project dependency + executable on PATH
randomkit                   # available rituals and usage
randomkit roll 6            # invoke an exported ritual
randomkit roll_many 6 4
randomkit pick '["Linux","Memingo","AnduinOS"]'
mgoa install mathkit         # standalone command without requiring a project
mathkit factorial 5
```

Parameters accept JSON numbers, booleans, arrays, objects, and ordinary shell
strings. To pass text that looks like JSON, use `--text VALUE` or a
JSON-quoted string. Run the command with `--help` to see signatures.
The library CLI only invokes declared public rituals (explicit exports when
present). `--get NAME` retrieves public values; `--run` explicitly runs
the entry file. Script-friendly output has no extra banner.

To create commands for packages installed with an older version of MGOA:

```sh
cd /path/to/your/project
mgoa expose --all
# or:
mgoa expose randomkit mathkit
```

This uses the project's existing lockfile and package files, verifies their
integrity, and installs independent copies in the MGOA application store.
No network download is required. If a library's name is already used by an
unrelated executable, MGOA uses `mgoa-<name>` rather than overwriting or
shadowing the existing command. `mgoa add --project-only <package>` opts out
of global installation.

Global library CLI file operations are scoped to the user's working
directory. Runtime-created command wrappers are installed on Linux and
macOS; on Windows project dependency installation remains available.
Only packages declaring a graphical desktop entry appear in the desktop
application menu.

## Install, diagnose and repair the approved catalog

On Linux and macOS, install the Memingo 1.0 runtime first (the official
installer selects the `v1-runtime` branch). MingoTerm requires the Linux
GTK/VTE backend and Memingo 1.0's local module imports. If an older runtime
reports `Invalid package name './main.mgo'`, update the runtime and reinstall
the application:

```sh
curl -fsSL https://raw.githubusercontent.com/Reaccionador2Jeje/Memingo/main/install.sh -o /tmp/memingo-install.sh
sh /tmp/memingo-install.sh
export PATH="$HOME/.local/bin:$PATH"
hash -r
mgoa install-app mingoterm
mingoterm --help
```

The following commands manage standalone applications and library commands
without changing project dependencies:

```sh
mgoa install --all     # approved catalog only; verify SHA-256
mgoa apps --json       # installation records
mgoa doctor            # paths, permissions, checksums and menu integration
mgoa repair --all      # recreate launchers and menu entries from local payloads
mgoa upgrade --all     # update registry packages, preserving local/URL installs
```

Use a package name instead of `--all` for targeted repair/upgrade, and
`mgoa doctor mingoterm --json` for machine-readable diagnostics. The full
catalog includes Linux-only MingoTerm; on other platforms install compatible
packages individually. Repair works offline and refuses payloads whose recorded
checksum no longer matches; reinstall those from their trusted source. Legacy
installations without provenance can be adopted by `mgoa install --all` if
their payload matches the approved version, or explicitly reinstalled by name.
Updates stage the new package and restore the previous version on a write
failure. Graphical dependencies are reported rather than automatically
installed with administrative privileges.
