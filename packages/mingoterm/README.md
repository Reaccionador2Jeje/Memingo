# MingoTerm

A desktop Linux terminal application written as a Memingo program with the native
GTK 3 / VTE terminal bridge in Memingo 1.0. Real PTY shells, ANSI colors, UTF-8,
interactive tools, tabs, nested split panes, clipboard, search, font scaling,
persistent font/theme/shell/scrollback preferences and a desktop launcher.

## AnduinOS / Ubuntu / Debian

Install the system libraries once:

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91
mgoa install mingoterm
mingoterm
```

From the applications menu, choose **MingoTerm**. It is installed to the user's
PATH, does not require sudo for MGOA installation, and uses an absolute menu
launcher. It requires the updated Memingo 1.0 runtime (v1-runtime branch).

```sh
mingoterm --working-directory ~/Projects
mingoterm --shell /bin/bash
mgoa apps
mgoa remove-app mingoterm
```

If the package registry has not refreshed, install a local checkout:
`mgoa install ./packages/mingoterm`.

Preferences are stored in `$XDG_CONFIG_HOME/mingoterm/settings.json` (or
`~/.config/mingoterm/settings.json`). No shell commands are sent to a server.
