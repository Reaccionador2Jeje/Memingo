# MingoTerm 0.2.0

A classic native Linux terminal written as a Memingo program with GTK 3 and VTE.
It uses real PTY shells (not a simulated console or embedded website).

## Features

- Classic menu and compact toolbar for new tabs, folder selection, pane splits,
  search and preferences.
- Places and bookmarks sidebar; double-click a directory to open a shell there.
- Command shortcuts copy useful commands to the clipboard; they never run
  automatically.
- Ten color schemes with ANSI palettes, cursor shape, optional blinking,
  font selection, scrollback and resizable panes.
- Tabs with editable names, reordering and duplication. Split left/right or
  top/bottom, close each pane, and restart a shell after it exits.
- Search with case-sensitive and regular-expression modes.
- Save and reopen workspace layouts, tab names and directories. Reopening a
  workspace starts new shells; prior processes, commands and output are not
  recorded or recovered.
- Current directory, shell status and terminal size displayed in the footer.

## AnduinOS / Ubuntu / Debian

Install dependencies once and update Memingo from the official installer.

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91
memingo update-self
mgoa install mingoterm
mingoterm
```

The application also appears in the desktop applications menu.

```sh
mingoterm --working-directory ~/Projects
mingoterm --shell /bin/bash --theme Amber
mingoterm --restore-workspace
mingoterm --help
```

MingoTerm 0.2.0's expanded interface requires Memingo 1.0 alpha 3 or later.
Preferences and workspace layouts are saved in
`${XDG_CONFIG_HOME:-~/.config}/mingoterm/`. No terminal contents or shell
commands are sent to a server.
