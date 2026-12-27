# MingoTerm 0.3.0

A classic native Linux terminal built with Memingo and GTK 3/VTE. Real PTYs,
ANSI colors, UTF-8 and interactive Linux programs, without Electron.

## New in 0.3.0

- Session navigator: inspect every tab and split pane, its local directory,
  profile, running/exited state, and PID. Focus and close sessions directly.
- Terminal profiles with separate font, color scheme, shell and start directory.
  Development and Retro profiles are included and can be edited or removed.
- Saved SSH connections (name, host, user and port). Uses the installed OpenSSH
  client; authentication and host-key verification are left to SSH. No passwords
  are saved and connections are opened only on explicit request.
- Command palette (Ctrl+Shift+P), searchable command library, custom snippets,
  and direct program execution (Ctrl+Shift+L). Commands are parsed into argv,
  not silently interpreted as shell scripts.
- Named workspace library, quick-save layouts, recent folders, bookmarks,
  and file-manager integration.
- Pane focus mode (Ctrl+Shift+U), next-pane navigation, per-profile theme
  selector, native dark interface option, and readable session information.
- Export visible terminal text and scrollback on request, confirmation for
  multiline clipboard pastes, process exit codes and system information.
- Previous features: ten ANSI themes, tab rename/reorder/duplicate, horizontal
  and vertical splits, search, zoom, fullscreen, and a desktop menu entry.

## AnduinOS / Ubuntu / Debian

Requires native GTK/VTE libraries (already present if 0.2.0 ran) and the Memingo
1.0 alpha 4 runtime or later. SSH sessions also require the system OpenSSH client.

```sh
memingo update-self
hash -r
mgoa install mingoterm@0.3.0
mingoterm
```

You can also open MingoTerm from the applications menu.

```sh
mingoterm --profile Retro
mingoterm --theme Amber --working-directory ~/Downloads
mingoterm --list-profiles
mingoterm --workspace "My workspace"
mingoterm --connect "My server"
mingoterm --execute git status
mingoterm --help
```

Use the Profiles menu to manage profiles, snippets and SSH connections and the
File menu to manage workspaces. Named profiles and workspaces must exist before
using them on the command line. Restored workspaces create local shells only;
they do not reconnect SSH, rerun programs or recover previous processes or
terminal output.

Preferences and the local library are stored in
`${XDG_CONFIG_HOME:-~/.config}/mingoterm/`. Terminal contents are not saved
unless you explicitly export text. Recent folders list records directories
opened in new local tabs. No terminal contents or credentials are transmitted
by MingoTerm.
