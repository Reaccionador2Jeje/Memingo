# MGOA public package publishing

MGOA uses the Memingo GitHub Pages site as its public package mirror:

- Registry index: `https://reaccionador2jeje.github.io/Memingo/mgoa/index.json`
- Package archives: `https://reaccionador2jeje.github.io/Memingo/mgoa/packages/`
- Repository source directory: `site/mgoa/`

The official package catalog remains in the curated `approved.packages` section. Community publications are added to the separate top-level `packages` table and are **not automatically approved**. Publishing cannot overwrite an official package name.

## Publish a project or package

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
mgoa publish .
```

MGOA also accepts:

- `MGOA_PUBLISH_REPOSITORY` (default: `Reaccionador2Jeje/Memingo`)
- `MGOA_PUBLISH_BRANCH` (default: `main`)
- `MGOA_PUBLISH_BASE_URL` (optional public mirror base URL; defaults to the GitHub Pages URL derived from the repository)

Or pass `--repository owner/name`, `--branch branch-name` and `--base-url https://example.github.io/project/mgoa` to the publish command. The token is never stored in the project manifest, package archive, lockfile, or repository.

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

This is distinct from `mgoa add`, which installs a library into the current project's `.memingo/packages/`. A package without an `[executables]` table remains a project dependency, not a terminal command. MGOA refuses to overwrite an existing command that it does not already own.
