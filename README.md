# Memingo

Memingo is a meme-inspired programming ecosystem for games, apps, servers, packages, the web and the VS Code editor. Version 0.2 includes the interpreter, objects and collections, JSON/HTTP helpers, projects, `mgoa`, a formatter, installers, a CLI, GitHub Pages website and VS Code support.

# Website
Please Visit https://reaccionador2Jeje.github.io/Memingo

## Ecosystem syntax

```mgo
# Vibes are variables
vibe name = "Memingo"
spill "Hello " + name

# When a condition is based, the ritual continues
when 8 > 3 {
    spill "this is based"
} nah {
    spill "that's cringe"
}

vibe i = 1
grind i <= 3 {
    spill i
    i = i + 1
}

# A ritual is a function
ritual factorial(n) {
    when n <= 1 {
        drop 1
    }
    drop n * factorial(n - 1)
}

spill factorial(5)
```

Memingo values are `whole`, `caption`, `party`, `based`, `cringe`, and `ghost`.
Theme keywords include `vibe`, `ritual`, `drop`, `when`, `nah`, `grind`, and `spill`.
Operators include arithmetic, comparison, equality, `&&`, `||`, and `!`.
Built-ins include `headcount()`, `whatkind()`, `json_parse()`, `json_stringify()`, `env()`, `range()`, `keys()`, `push()`, `append()`, `set_value()`, `delete_key()`, `random()`, `random_int()`, `http_get()`, and `http_post()`.
Lists and objects can span multiple lines, including trailing commas.

## MGOA package manager

MGOA installs packages from the AtDev Accounts-backed registry. Sign in with `mgoa login`, inspect your account with `mgoa whoami`, and publish a package with `mgoa publish .`. CLI publishing uses OAuth 2.0 Authorization Code + PKCE and ties each community package to its AtDev account owner. The website can also publish from [MGOA Registry](https://reaccionador2jeje.github.io/Memingo/mgoa/). The legacy GitHub Pages mirror remains available through `mgoa publish --mirror` for maintainers.

See [MGOA publishing documentation](docs/MGOA_PUBLISHING.md) and [AtDev Accounts integration](docs/MGOA_ATDEV_ACCOUNTS.md) for setup, security and registry details. For local `.mgo` dependencies, see [MGOA local modules](docs/MGOA_LOCAL_MODULES.md).

## Memingo Language Server

Memingo includes a dependency-free Language Server Protocol server. Start it with `memingo lsp --stdio` after installing the runtime. It provides parser diagnostics, keyword and standard-library completions, hover documentation, go-to-definition, references, safe local symbol rename and document symbols. See [docs/LANGUAGE_SERVER.md](docs/LANGUAGE_SERVER.md).

## Memingo IDE Web

Memingo can launch the browser edition of the IDE on your device with `memingo ide` (default: `http://127.0.0.1:3000`). Install/link the Memingo IDE Web command once from the [Memingo-IDE repository](https://github.com/Reaccionador2Jeje/Memingo-IDE) using `npm link` (the web server itself has no npm runtime dependencies), then run:

```bash
memingo ide
memingo ide --port 8080
```

The web server uses Node.js built-ins and binds only to localhost. For direct startup from the IDE repository, use `npm run web`. See [Memingo IDE Web documentation](https://github.com/Reaccionador2Jeje/Memingo-IDE/blob/main/docs/WEB.md).

## MemeCraft

Memingo includes an original playable voxel game inspired by block-building sandboxes. Play it at `site/game.html` or add the `.mgo` world configuration from [examples/minecraft.mgo](examples/minecraft.mgo).

## Memingo HTTP API

Memingo includes a native `.mgo` HTTP API and a Python application API. Define routes with `api_get`, `api_post`, `api_put`, `api_patch` and `api_delete`, add middleware with `api_use`, create explicit JSON/text/HTML responses with custom status codes, redirects and error responses, receive multipart forms and save uploaded files, then start them using `api_listen(app)`. Try `python3 -m memingo api examples/native_uploads.mgo`. Try `python3 -m memingo api examples/native_api.mgo` or `python3 -m memingo api examples/native_responses.mgo` for JSON, HTML, redirects and error responses. Python applications remain supported with `python3 -m memingo api examples/api.py`. See [docs/SERVER.md](docs/SERVER.md). The static-file command `memingo serve` remains available.


## Native AI training

Memingo scripts can create, train, evaluate, save and reload small dense neural networks through the built-in `ai` API. The first CPU training engine uses pure Python with no mandatory ML dependencies. See [LANGUAGE.md](LANGUAGE.md#built-in-ai-training) and [examples/ai/xor.mgo](examples/ai/xor.mgo) for a complete example. Python and external ML frameworks remain optional integrations; GPU and large language model training are not part of this initial engine.

## User guide (Spanish / English)

Read the [bilingual Memingo user guide](docs/GUIA_DE_USO.md) for installation, first programs, syntax, projects, packages, HTTP APIs, IDE, LSP and troubleshooting. The guide is available in Spanish and English.

## Launch and community kit

Help introduce Memingo with the [bilingual launch kit](docs/LAUNCH_KIT.md), including social posts, short-video scripts, a seven-day campaign, community guidelines and growth metrics.

## Language reference

See the complete syntax and standard library in [LANGUAGE.md](LANGUAGE.md).

## Core syntax

```mgo
vibe profile = {name: "Ana", role: "builder"}
vibe skills = ["Memingo", "web", "games"]
set_value(profile, "status", "based")

spill profile.name
spill profile["role"]
spill json_stringify(profile)

vibe config = json_parse(env("CONFIG_JSON", "{\\\"mode\\\":\\\"dev\\\"}"))
```

## Standard library highlights

```mgo
spill trim("  memingo  ")
spill join(split("web,games,packages", ","), " + ")
spill sort([3, 1, 2])

ritual double(n) {
    drop n * 2
}

spill map([1, 2, 3], double)
```

Memingo also includes `filter`, `reduce`, `sum`, `min`, `max`, `clamp`, `parse_int`, `parse_float`, `repeat`, `lines`, `unique`, `meme_case`, `shuffle`, `uuid`, `now`, `sleep`, the project-scoped file helpers `read_file`, `write_file`, `file_exists` and `list_files`, and the JSON, environment and HTTP helpers. Shell completions for Bash, Zsh and Fish are available through `memingo completion` and `mgoa completion`. See [LANGUAGE.md](LANGUAGE.md) for the full list.

Activate completions with:

```bash
# Bash: add to ~/.bashrc
source <(memingo completion bash)
source <(mgoa completion bash)

# Zsh: add to ~/.zshrc
source <(memingo completion zsh)
source <(mgoa completion zsh)

# Fish: write permanently
memingo completion fish > ~/.config/fish/completions/memingo.fish
mgoa completion fish > ~/.config/fish/completions/mgoa.fish
```

## Run

```bash
python3 -m memingo run examples/hello.mgo
python3 -m memingo run examples/functions.mgo
python3 -m memingo run examples/minecraft.mgo
python3 -m memingo repl
```

After installing the native command, replace `python3 -m memingo` with `memingo`.

## Test

```bash
python3 -m unittest discover -s tests -v
memingo test
```

## Install Memingo

No `pip` is required. The recommended Linux/macOS method is the one-line installer: it downloads the latest source from the public GitHub repository and runs the official installer. It creates native commands for both `memingo` and `mgoa`.

### Linux, macOS and Termux (Ubuntu/proot)

Using `curl`:

```bash
curl -fsSL https://raw.githubusercontent.com/Reaccionador2Jeje/Memingo/main/install.sh | sh
```

Or using `wget`:

```bash
wget -qO- https://raw.githubusercontent.com/Reaccionador2Jeje/Memingo/main/install.sh | sh
```

If the commands are not found in the current terminal, add the user-local bin directory to PATH:

```bash
export PATH="$HOME/.local/bin:$PATH"
memingo --version
mgoa --version
```

The bootstrap installer requires `tar`, Python 3.10 or newer, and either `curl` or `wget`. It installs into the current user's home directory; it does not require `sudo` or `pip`.

### Manual Linux/macOS installation

```bash
chmod +x scripts/install.sh scripts/uninstall.sh
./scripts/install.sh
export PATH="$HOME/.local/bin:$PATH"
memingo --version
mgoa --version
```

After downloading the public Linux/macOS installer from the website, run it with:

```bash
chmod +x install.sh
sh ./install.sh
export PATH="$HOME/.local/bin:$PATH"
memingo --version
mgoa --version
```

The default command location is `~/.local/bin`. Add that directory to `PATH` if the shell does not find `memingo`.

### Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install.ps1
# Open a new terminal, then run:
memingo --version
mgoa --version
```

The default install location is `%LOCALAPPDATA%\Memingo`. The installer adds its `bin` directory to the user PATH.

Python 3.10 or newer is required. The installer does not download or install packages through `pip`.

## Release archive

```bash
python3 scripts/build-release.py
```

This creates an all-platform source release in `dist/`. Linux/macOS users run `scripts/install.sh`; Windows users run `scripts/install.ps1`.

## Distribution packages

Build native packages for Debian/Ubuntu (`apt`) and Fedora/RHEL (`dnf`):

```bash
# Debian/Ubuntu (.deb)
python3 scripts/build-packages.py --only deb
# Fedora/RHEL (.rpm)
python3 scripts/build-packages.py --only rpm
# Both
python3 scripts/build-packages.py
```

Artifacts are written to `dist/` as `memingo_<version>_all.deb` and `memingo-<version>-1.noarch.rpm`. On Fedora/RHEL, the RPM release may include a distribution suffix such as `1.fc41`.

Building the `.deb` requires `dpkg-deb` (part of `dpkg`). Building the `.rpm` requires `rpmbuild`. Both packages install the shared runtime and expose both `memingo` and `mgoa` commands:

```bash
sudo apt install rpm        # Debian/Ubuntu
sudo dnf install rpm-build  # Fedora/RHEL
```

Install the generated packages:

```bash
# Debian/Ubuntu
sudo apt install ./dist/memingo_*_all.deb

# Fedora/RHEL
sudo dnf install ./dist/memingo-*.noarch.rpm
```

To create repository metadata locally:

```bash
python3 scripts/build-packages.py
python3 scripts/build-linux-repositories.py
```

Metadata is written to `site/linux/apt` and `site/linux/rpm`. The GitHub Pages release workflow signs and publishes it automatically when `MEMINGO_GPG_*` Actions secrets are configured. Full setup is documented in [DEPLOYMENT.md](DEPLOYMENT.md).

Both packages install the runtime under `/usr/lib/memingo`, the `memingo` and `mgoa` commands in `/usr/bin`, and documentation in `/usr/share/doc/memingo`. Python 3.10 or newer is required.

The CLI now uses an art-directed terminal interface for every interactive subcommand: compact `MEMINGO / COMMAND` headers frame project, package, build, formatting and diagnostic workflows. `run`, `eval`, `completion`, REPL and watcher output remain clean or intentionally interactive so they can be piped safely. mgoa uses the same visual language for package commands. Run `memingo status`, `memingo doctor`, or `mgoa` without arguments for a visual overview.

Project-aware commands create a missing `memingo.toml` automatically. Commands such as `run`, `build`, `info`, `deps`, `clean`, `stats`, `install`, `update`, `add`, `remove`, and the equivalent `mgoa` project commands also generate `main.mgo`, `.env`, `.gitignore`, and the dependencies table when needed.

## Ecosystem commands

```bash
memingo init my-app --name my-app
memingo run
memingo run my-app
memingo eval 'spill 2 + 2'
memingo check examples
memingo dev
memingo test
memingo build
memingo serve public
memingo install
memingo remove meme-core
memingo info
memingo deps
memingo clean
memingo manifest
memingo doctor
memingo update-self
memingo fmt examples
mgoa search
mgoa info hello-memes
mgoa list
mgoa add hello-memes
mgoa login
mgoa whoami
mgoa logout
mgoa install
mgoa update
```

`memingo install`, `memingo update`, `memingo add`, `mgoa install` (without a package name) and `mgoa add` create the project scaffolding and `memingo.toml` automatically when they are missing. An existing manifest is never overwritten. Use `memingo manifest` to create just the missing manifest for the current directory.

## Package manager (mgoa)

The default registry is the curated Memingo registry, but packages do not need to be approved to be installed. `mgoa` supports:

- package names from the configured registry (`mgoa add hello-memes`)
- any registry exposing either an `approved.packages` table or a plain `packages` table
- local directories and ZIP archives
- direct HTTP(S) package archive URLs, with optional `#sha256=<digest>` pinning

```bash
mgoa login
mgoa whoami
mgoa logout
mgoa search
mgoa info hello-memes
mgoa list
mgoa add hello-memes
mgoa install hello-command
mgoa install
mgoa update
mgoa remove hello-memes
mgoa publish ./mypackage
```

Use `mgoa login` to connect the CLI to AtDev Accounts through the system browser (OAuth 2.0 Authorization Code + PKCE). The short-lived session is stored privately in your user config directory, outside the project. Use `mgoa whoami` to inspect the connected identity and `mgoa logout` to remove the local session. Use `mgoa install <package>` to install its declared commands globally; `mgoa install` without a package name continues to install the current project's dependencies. See [AtDev Accounts integration](docs/MGOA_ATDEV_ACCOUNTS.md).

`mgoa info <package>` shows the registry metadata and every published version. `mgoa list` shows the packages recorded in `memingo.toml` and `memingo.lock.json`, including source, approval and install status.

Use `--registry <url>` or `MGOA_REGISTRY` to install from a different registry. The official registry remains the default.

`mgoa` records the package source (URL, registry, or local path) and its checksums in `memingo.lock.json`. `mgoa install` reuses that source, so installs stay reproducible whether or not the package is approved. Safe ZIP extraction, path traversal protection, and SHA-256 verification apply to every source.

### Registry catalog

The curated registry ships with real packages covering math, text, collections, files, validation, CLI output, tests, games and memes. Every package includes a `self_test()` ritual that returns `based` when its checks pass.

| Package | What it provides |
| --- | --- |
| `hello-memes` | Minimal greeting package and `borrow` example |
| `mathkit` | Primes, factorials, GCD/LCM, Fibonacci and digit helpers |
| `statkit` | Average, median, variance, standard deviation and percentiles |
| `stringkit` | Slugs, initials, padding, truncation and palindromes |
| `listkit` | Chunking, flattening, lookups, `pluck`, `zip` and list predicates |
| `jsonkit` | Safe paths, deep updates, merging, picking and omitting keys |
| `envkit` | Typed environment variables: text, int, bool, list and JSON |
| `filekit` | Read/write JSON, lines and text in the current project |
| `randomkit` | Picks, samples, dice, coin flips and random digits |
| `timekit` | Timestamps, durations, weekdays and weekend checks |
| `uuidkit` | Short ids, tokens and UUID validation |
| `validate` | Email, URL, integer, float, hex color and password validators |
| `template` | Tiny text templates, HTML escaping, indentation and wrapping |
| `color` | Hex/RGB conversion, luminance, contrast and lighten/darken |
| `markdown` | Headings, lists, links, quotes and code blocks |
| `csvkit` | Parse, build and query simple CSV data |
| `gamekit` | Health, damage, healing, XP levels and weighted loot |
| `clikit` | Terminal messages, progress bars, byte sizes and banners |
| `testing` | Expectation objects and pass/fail summaries |
| `memes` | Hype, roast, meme case and based-or-cringe helpers |

Package sources live in `packages/<name>/`. Regenerate the published ZIPs, SHA-256 checksums and `site/mgoa/index.json` after changing a package:

```bash
python3 scripts/build-registry.py
python3 scripts/build-registry.py --check
```

Use `--base-url` to preview a registry served from another location. `--check` validates the existing archives and checksums without rewriting them.

Packages can export rituals and vibes using `borrow`:

```mgo
borrow "hello-memes"
greet("Team")
```

## Next steps

The CLI, package manager, web-server launcher, tooling, and native runtime are tracked in [TODO.md](TODO.md).

### Debugging

Run `memingo debug path/to/main.mgo` to execute a source file and emit a JSON statement trace prefixed with `MEMINGO_DEBUG:`. Each event includes its source line, statement type and visible variable snapshot. Mark source lines with `--breakpoints 3,8` to flag matching trace events. The trace is capped at 10,000 statements to prevent unbounded memory use.

## Walletie compatibility

The language, interpreter, and core development workflow remain usable without Walletie. Optional community rewards may integrate through the Walletie HTTPS API after shared AtDev identity is available.

Walletie V1 currently accepts AtDev Cloud HS256 tokens only; other identity systems need the documented SSO bridge first. See the [Walletie integration matrix](https://github.com/Reaccionador2Jeje/Walletie/blob/main/docs/INTEGRATION_MATRIX.md).


## Memingo Desktop (Windows and macOS)

Memingo Desktop is a lightweight graphical editor for \`.mgo\` programs. It includes:
- A first-launch setup wizard to choose a projects folder and optionally create a starter project.
- Open, edit and save Memingo source files.
- Run programs with the bundled interpreter and view output and errors.
- Keyboard shortcuts: Ctrl/Cmd+N, Ctrl/Cmd+O, Ctrl/Cmd+S and F5.

The Windows build is distributed as an Inno Setup installer with a standard setup wizard, optional desktop shortcut and uninstall entry. The macOS build is distributed as a \`.dmg\` containing \`Memingo.app\` and an Applications shortcut. Initial builds are unsigned: Windows SmartScreen may show an unrecognized-app warning, and macOS may require approval in Privacy & Security.

Test builds are published as artifacts by the **Memingo Desktop Apps** GitHub Actions workflow. The app bundles the interpreter and does not require a separate Python installation.



### Native graphical applications and bytecode packages

Memingo 1.0 alpha 6 includes a general native process/storage/Unix socket
API and composable Tk widgets for graphical applications. MGOA can compile
declared executable entries to validated portable bytecode on install:

```toml
[package]
name = "example-app"
version = "0.1.0"
type = "application"
runtime = "bytecode"
entry = "main.mgo"

[executables]
example-app = "main.mgo"
```

`memingo compile main.mgo -o app.mgc` produces a portable bytecode bundle.
`memingo run-bytecode --project . app.mgc -- arguments` executes it with
program arguments. The bundle is not an OS-native ELF binary; MGOA installs
an executable launcher referencing the installed Memingo runtime. Packages
remain user-trusted code; launching an app can execute local processes.

**MingoVM** is a native Memingo/bytecode virtual machine manager for six
QEMU guest architectures. See [MingoVM documentation](packages/mingovm/README.md).

### Experimental Memingo Native

<img src="branding/mingo-shiba.svg" width="128" alt="Mingo, the Shiba Inu mascot">

The opt-in native compiler turns typed Memingo into OS executables using a C11
backend and a compatible C toolchain. It supports bounded integers, booleans,
finite floating-point numbers, UTF-8 captions, and reference-counted integer lists.
Use `--verify-heap` to check managed allocations at normal exit.
It does not replace bytecode or the MGOA ecosystem. Try
`memingo compile examples/native/prime.mgo --native --optimize -o prime` or
`memingo benchmark`. See [Native compiler guide](docs/NATIVE.md) for supported
syntax and current limitations.
