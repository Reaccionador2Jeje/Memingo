"""GTK 3/VTE bridge for Memingo applications; no GUI dependency at import time."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

DEPENDENCIES = "sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91"
# Foreground/background and 16 ANSI colors. These are independent of GTK's
# desktop theme; the surrounding controls continue to follow the native theme.
THEMES = {
    "Dark": ("#e6e9ed", "#20252b"),
    "Light": ("#24272b", "#f5f4ef"),
    "Green": ("#9cdda7", "#132219"),
    "Solarized": ("#839496", "#002b36"),
    "Midnight": ("#d3e0f7", "#111827"),
    "Amber": ("#ffce81", "#241c12"),
    "Ocean": ("#c9e9ea", "#122c36"),
    "Paper": ("#35302a", "#f8efd9"),
    "Plum": ("#eddcf0", "#2e2136"),
    "Classic": ("#c7c7c7", "#000000"),
}
ANSI_DARK = (
    "#21252b", "#e06c75", "#98c379", "#e5c07b",
    "#61afef", "#c678dd", "#56b6c2", "#abb2bf",
    "#626a76", "#ff858e", "#b5e890", "#ffdc96",
    "#8bc5ff", "#dfa0f3", "#86d9df", "#f5f7fa",
)
ANSI_LIGHT = (
    "#30343b", "#ab2430", "#287331", "#8a590d",
    "#2459ae", "#8c3a9b", "#186c75", "#74767d",
    "#565a60", "#be3548", "#367c3d", "#a16518",
    "#3167c0", "#a14cae", "#20828b", "#3f444b",
)
ANSI_SOLARIZED = (
    "#073642", "#dc322f", "#859900", "#b58900",
    "#268bd2", "#d33682", "#2aa198", "#eee8d5",
    "#002b36", "#cb4b16", "#586e75", "#657b83",
    "#839496", "#6c71c4", "#93a1a1", "#fdf6e3",
)
ANSI_CLASSIC = (
    "#000000", "#aa0000", "#00aa00", "#aa5500", "#0000aa", "#aa00aa", "#00aaaa", "#aaaaaa",
    "#555555", "#ff5555", "#55ff55", "#ffff55", "#5555ff", "#ff55ff", "#55ffff", "#ffffff",
)
CURSORS = ("Block", "I-beam", "Underline")
SHORTCUTS = (
    ("Current directory", "pwd"),
    ("List files", "ls -lah"),
    ("Disk space", "df -h"),
    ("Memory usage", "free -h"),
    ("Git status", "git status --short"),
    ("Memingo version", "memingo --version"),
    ("Installed MGOA packages", "mgoa apps"),
)
PERSISTED_KEYS = ("font", "theme", "scrollback", "shell", "sidebar", "toolbar",
                  "scrollbar", "cursor", "cursor_blink", "bookmarks", "width", "height")
MAX_BOOKMARKS = 64
MAX_TABS = 16
MAX_PANES = 32


def theme_palette(name):
    fg, bg = THEMES[name]
    colors = ANSI_SOLARIZED if name == "Solarized" else ANSI_CLASSIC if name == "Classic" else ANSI_LIGHT if name in ("Light", "Paper") else ANSI_DARK
    return fg, bg, colors


def clean_bookmarks(value):
    if not isinstance(value, list):
        return []
    result = []
    for path in value[:MAX_BOOKMARKS]:
        if isinstance(path, str) and os.path.isabs(path) and "\x00" not in path and len(path) <= 4096 and path not in result:
            result.append(path)
    return result


def normalize_options(options):
    if not isinstance(options, dict):
        raise ValueError("terminal options must be a map")
    app_id = str(options.get("id", "memingo-terminal"))
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", app_id):
        raise ValueError("invalid terminal application id")
    settings = {
        "id": app_id, "title": str(options.get("title", "Memingo Terminal")),
        "width": int(options.get("width", 900)), "height": int(options.get("height", 580)),
        "font": str(options.get("font", "Monospace 11")),
        "theme": str(options.get("theme", "Dark")),
        "scrollback": int(options.get("scrollback", 10000)),
        "shell": str(options.get("shell", "")),
        "cwd": str(options.get("cwd", "")),
        "cursor": str(options.get("cursor", "I-beam")),
        "bookmarks": clean_bookmarks(options.get("bookmarks", [])),
    }
    for key, default in (("sidebar", True), ("toolbar", True), ("scrollbar", True), ("cursor_blink", False)):
        value = options.get(key, default)
        settings[key] = value if isinstance(value, bool) else default
    if settings["theme"] not in THEMES:
        raise ValueError("unknown terminal theme")
    if settings["cursor"] not in CURSORS:
        raise ValueError("unknown terminal cursor")
    if not 320 <= settings["width"] <= 4096 or not 240 <= settings["height"] <= 2160:
        raise ValueError("invalid terminal window size")
    if not 100 <= settings["scrollback"] <= 200000:
        raise ValueError("scrollback must be between 100 and 200000 lines")
    for key in ("title", "font", "shell", "cwd"):
        if "\x00" in settings[key]:
            raise ValueError("invalid terminal setting")
    return settings


def _python():
    # Distribution GI bindings are built for the distribution's Python.
    return "/usr/bin/python3" if Path("/usr/bin/python3").is_file() else sys.executable


def available():
    if not sys.platform.startswith("linux"):
        return False
    try:
        p = subprocess.run([_python(), "-I", str(Path(__file__).resolve()), "--probe"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        return p.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def launch(options, arguments=None):
    """Run a GTK terminal application with configuration supplied by Memingo."""
    if not sys.platform.startswith("linux"):
        raise ValueError("the GTK/VTE terminal backend currently supports desktop Linux")
    settings = normalize_options(options)
    args = list(arguments or [])
    if not all(isinstance(arg, str) for arg in args):
        raise ValueError("terminal arguments must be strings")
    result = subprocess.run([_python(), "-I", str(Path(__file__).resolve()),
                             "--settings", json.dumps(settings), "--", *args])
    if result.returncode:
        raise ValueError(f"terminal backend exited with status {result.returncode}. "
                         f"On AnduinOS install: {DEPENDENCIES}")
    return True


def _gtk():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Vte", "2.91")
    from gi.repository import Gtk, Gdk, GLib, Vte, Pango
    return Gtk, Gdk, GLib, Vte, Pango


def resolve_shell(requested=""):
    shell = requested or os.environ.get("SHELL", "")
    resolved = shutil.which(shell) if shell else None
    if requested and not resolved:
        raise ValueError(f"shell not found: {requested}")
    return resolved or shutil.which("bash") or "/bin/sh"


def settings_path(app_id):
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config / app_id / "settings.json"


def load_settings(defaults):
    settings = dict(defaults)
    try:
        saved = json.loads(settings_path(defaults["id"]).read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            for key in PERSISTED_KEYS:
                if key in saved:
                    settings[key] = saved[key]
        return normalize_options(settings)
    except (OSError, ValueError, TypeError):
        return normalize_options(defaults)


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(prefix=".mingoterm-", dir=path.parent)
    temporary = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def save_settings(settings):
    settings = normalize_options(settings)
    _write_json(settings_path(settings["id"]), {k: settings[k] for k in PERSISTED_KEYS})


def workspace_path(app_id):
    return settings_path(app_id).with_name("workspace.json")


def validate_workspace(value, fallback):
    """Workspace files contain directories and geometry only, never commands."""
    if not isinstance(value, dict) or value.get("version") != 1 or not isinstance(value.get("tabs"), list):
        raise ValueError("Invalid workspace file")
    tabs = value["tabs"]
    if not tabs or len(tabs) > MAX_TABS:
        raise ValueError("Workspace has an invalid number of tabs")
    count = 0

    def node(data, depth=0):
        nonlocal count
        if depth > 8 or not isinstance(data, dict):
            raise ValueError("Invalid workspace layout")
        if data.get("type") == "terminal":
            count += 1
            if count > MAX_PANES:
                raise ValueError("Workspace contains too many panes")
            cwd = data.get("cwd")
            if not isinstance(cwd, str) or "\x00" in cwd or not os.path.isabs(cwd) or not os.path.isdir(cwd):
                cwd = fallback
            return {"type": "terminal", "cwd": cwd}
        if data.get("type") == "split" and data.get("orientation") in ("horizontal", "vertical"):
            ratio = data.get("ratio", 0.5)
            if not isinstance(ratio, (int, float)) or not 0.1 <= ratio <= 0.9:
                ratio = 0.5
            return {"type": "split", "orientation": data["orientation"], "ratio": ratio,
                    "first": node(data.get("first"), depth + 1), "second": node(data.get("second"), depth + 1)}
        raise ValueError("Invalid workspace pane")

    cleaned = []
    for tab in tabs:
        if not isinstance(tab, dict):
            raise ValueError("Invalid workspace tab")
        name = tab.get("name", "")
        if not isinstance(name, str):
            name = ""
        cleaned.append({"name": name.replace("\n", " ").replace("\r", " ")[:80],
                        "layout": node(tab.get("layout"))})
    active = value.get("active", 0)
    if not isinstance(active, int):
        active = 0
    return {"version": 1, "tabs": cleaned, "active": max(0, min(len(cleaned)-1, active))}


def create_application(defaults, initial_cwd=None, shell_override=None, theme_override=None, restore=False):
    Gtk, Gdk, GLib, Vte, Pango = _gtk()
    settings = load_settings(defaults)
    if shell_override:
        settings["shell"] = shell_override
    if theme_override:
        settings["theme"] = theme_override
    resolve_shell(settings["shell"])
    base_cwd = os.path.abspath(os.path.expanduser(initial_cwd or settings["cwd"] or os.getcwd()))
    if not os.path.isdir(base_cwd):
        raise ValueError(f"working directory not found: {base_cwd}")

    def icon(name, size=Gtk.IconSize.MENU):
        return Gtk.Image.new_from_icon_name(name, size)

    def button(label, symbol, callback, tooltip=None):
        widget = Gtk.Button()
        contents = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        if symbol:
            contents.pack_start(icon(symbol), False, False, 0)
        if label:
            contents.pack_start(Gtk.Label(label=label), False, False, 0)
        widget.add(contents)
        widget.set_tooltip_text(tooltip or label)
        widget.connect("clicked", lambda *_: callback())
        return widget

    class TerminalWindow:
        def __init__(self):
            self.settings = settings
            self.window = Gtk.Window(title=settings["title"])
            self.window.set_default_size(settings["width"], settings["height"])
            self.window.set_icon_name("utilities-terminal")
            self.window.connect("delete-event", self.on_close)
            self.window.connect("destroy", self.on_destroy)
            self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.window.add(self.root)
            self.accels = Gtk.AccelGroup()
            self.window.add_accel_group(self.accels)
            self.panes = {}
            self.tab_names = {}
            self.tab_labels = {}
            self.focus = None
            self.timer = None

            self.menu = Gtk.MenuBar()
            self.root.pack_start(self.menu, False, False, 0)

            # Compact, native toolbar; icon + text deliberately mirrors a
            # traditional desktop utility rather than a web dashboard.
            self.toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4, margin=4)
            for label, symbol, action, tip in (
                ("New tab", "tab-new-symbolic", self.new_tab, "New tab (Ctrl+Shift+T)"),
                ("Folder", "folder-open-symbolic", self.open_folder, "Open folder in a new tab"),
                ("Split right", "view-dual-symbolic", lambda: self.split(Gtk.Orientation.HORIZONTAL), "Split left/right (Ctrl+Shift+D)"),
                ("Split down", "go-down-symbolic", lambda: self.split(Gtk.Orientation.VERTICAL), "Split top/bottom (Ctrl+Shift+E)"),
                ("Find", "edit-find-symbolic", self.show_search, "Find in terminal (Ctrl+Shift+F)"),
            ):
                self.toolbar.pack_start(button(label, symbol, action, tip), False, False, 0)
            self.toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 3)
            self.toolbar.pack_start(button("", "sidebar-show-symbolic", self.toggle_sidebar, "Show or hide the sidebar"), False, False, 0)
            self.theme_select = Gtk.ComboBoxText()
            for value in THEMES:
                self.theme_select.append_text(value)
            self.theme_select.set_active(list(THEMES).index(settings["theme"]))
            self.theme_select.set_tooltip_text("Terminal color scheme")
            self.theme_select.connect("changed", self.change_theme)
            self.toolbar.pack_end(button("", "preferences-system-symbolic", self.preferences, "Preferences"), False, False, 0)
            self.toolbar.pack_end(self.theme_select, False, False, 0)
            self.root.pack_start(self.toolbar, False, False, 0)

            self.body = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
            self.body.set_wide_handle(True)
            self.root.pack_start(self.body, True, True, 0)
            self.sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=6)
            self.sidebar.set_size_request(178, -1)
            self.body.pack1(self.sidebar, False, False)
            self.build_sidebar()
            self.body.set_position(205)

            self.work_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.body.pack2(self.work_area, True, False)
            self.notebook = Gtk.Notebook()
            self.notebook.set_scrollable(True)
            self.notebook.set_show_border(False)
            self.notebook.connect("switch-page", self.on_switch)
            self.work_area.pack_start(self.notebook, True, True, 0)

            self.searchbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5, margin=5)
            self.query = Gtk.SearchEntry()
            self.query.set_placeholder_text("Find in terminal")
            self.query.connect("activate", lambda *_: self.find(False))
            self.searchbar.pack_start(self.query, True, True, 0)
            self.match_case = Gtk.ToggleButton(label="Aa")
            self.match_case.set_tooltip_text("Match case")
            self.regex_search = Gtk.ToggleButton(label=".*")
            self.regex_search.set_tooltip_text("Regular expression")
            self.searchbar.pack_start(self.match_case, False, False, 0)
            self.searchbar.pack_start(self.regex_search, False, False, 0)
            for symbol, action, tip in (
                ("go-up-symbolic", lambda: self.find(True), "Previous match"),
                ("go-down-symbolic", lambda: self.find(False), "Next match"),
                ("window-close-symbolic", self.hide_search, "Close search"),
            ):
                self.searchbar.pack_start(button("", symbol, action, tip), False, False, 0)
            self.work_area.pack_start(self.searchbar, False, False, 0)

            footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, margin=5)
            footer.pack_start(icon("folder-symbolic"), False, False, 0)
            self.path_label = Gtk.Label(label="")
            self.path_label.set_xalign(0)
            self.path_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            footer.pack_start(self.path_label, True, True, 0)
            self.message = Gtk.Label(label="")
            self.message.set_ellipsize(Pango.EllipsizeMode.END)
            self.message.set_max_width_chars(38)
            footer.pack_start(self.message, False, False, 0)
            self.status = Gtk.Label(label="Ready")
            footer.pack_end(self.status, False, False, 0)
            footer.pack_end(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)
            self.root.pack_end(footer, False, False, 0)

            self.add_menu("File", [
                ("New tab", "<Ctrl><Shift>T", self.new_tab),
                ("New window", "<Ctrl><Shift>N", self.new_window),
                ("Open folder…", "<Ctrl><Shift>O", self.open_folder),
                (None, None, None),
                ("Save workspace", "<Ctrl><Shift>S", self.save_workspace),
                ("Open saved workspace", None, self.restore_workspace),
                (None, None, None),
                ("Close pane", "<Ctrl><Shift>W", self.close_active),
                ("Quit", "<Ctrl><Shift>Q", self.window.close),
            ])
            self.add_menu("Edit", [
                ("Copy", "<Ctrl><Shift>C", self.copy),
                ("Paste", "<Ctrl><Shift>V", self.paste),
                ("Select all", None, lambda: self.with_term(lambda t: t.select_all())),
                ("Find", "<Ctrl><Shift>F", self.show_search),
                ("Preferences", None, self.preferences),
            ])
            self.add_menu("View", [
                ("Sidebar", "<Ctrl><Shift>B", self.toggle_sidebar),
                ("Toolbar", None, self.toggle_toolbar),
                (None, None, None),
                ("Zoom in", "<Ctrl>plus", lambda: self.zoom(1)),
                ("Zoom out", "<Ctrl>minus", lambda: self.zoom(-1)),
                ("Reset zoom", "<Ctrl>0", lambda: self.with_term(lambda t: t.set_font_scale(1.0))),
                ("Fullscreen", "F11", self.fullscreen),
            ])
            theme_menu = Gtk.Menu()
            theme_top = Gtk.MenuItem(label="Colors")
            theme_top.set_submenu(theme_menu)
            for name in THEMES:
                item = Gtk.MenuItem(label=name)
                item.connect("activate", lambda _w, n=name: self.set_theme(n))
                theme_menu.append(item)
            self.menu.append(theme_top)
            self.add_menu("Terminal", [
                ("Split left/right", "<Ctrl><Shift>D", lambda: self.split(Gtk.Orientation.HORIZONTAL)),
                ("Split top/bottom", "<Ctrl><Shift>E", lambda: self.split(Gtk.Orientation.VERTICAL)),
                ("Rename tab", "<Ctrl><Shift>R", self.rename_tab),
                ("Duplicate tab", None, self.duplicate_tab),
                ("Restart exited shell", None, self.restart_shell),
                (None, None, None),
                ("Next tab", "<Ctrl>Page_Down", self.notebook.next_page),
                ("Previous tab", "<Ctrl>Page_Up", self.notebook.prev_page),
                ("Reset and clear", None, lambda: self.with_term(lambda t: t.reset(True, True))),
            ])
            self.add_menu("Help", [("About", None, self.about)])
            if restore:
                self.restore_workspace()
            if not self.notebook.get_n_pages():
                self.new_tab()
            self.window.show_all()
            self.apply_visibility()
            self.hide_search()
            if self.focus:
                self.focus.grab_focus()
            self.timer = GLib.timeout_add_seconds(1, self.tick)

        def add_menu(self, name, items):
            top = Gtk.MenuItem(label=name)
            menu = Gtk.Menu()
            top.set_submenu(menu)
            self.menu.append(top)
            for label, shortcut, fn in items:
                if label is None:
                    menu.append(Gtk.SeparatorMenuItem())
                    continue
                item = Gtk.MenuItem(label=label)
                item.connect("activate", lambda _w, cb=fn: cb())
                if shortcut:
                    key, mods = Gtk.accelerator_parse(shortcut)
                    item.add_accelerator("activate", self.accels, key, mods, Gtk.AccelFlags.VISIBLE)
                menu.append(item)

        def build_sidebar(self):
            sections = Gtk.Notebook()
            sections.set_show_border(False)
            places = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.places = Gtk.ListBox()
            self.places.set_selection_mode(Gtk.SelectionMode.SINGLE)
            self.places.set_activate_on_single_click(False)
            self.places.connect("row-activated", lambda _list, row: self.new_tab(row.directory))
            scroller.add(self.places)
            places.pack_start(scroller, True, True, 0)
            bookmark_tools = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
            bookmark_tools.pack_start(button("", "list-add-symbolic", self.add_bookmark, "Bookmark current directory"), False, False, 0)
            bookmark_tools.pack_start(button("", "list-remove-symbolic", self.remove_bookmark, "Remove selected bookmark"), False, False, 0)
            bookmark_tools.pack_end(button("Open", "folder-open-symbolic", self.open_selected_place), False, False, 0)
            places.pack_end(bookmark_tools, False, False, 3)
            sections.append_page(places, Gtk.Label(label="Places"))

            snippets = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            hint = Gtk.Label(label="Copy a command to paste in a shell.")
            hint.set_line_wrap(True)
            hint.set_xalign(0)
            snippets.pack_start(hint, False, False, 4)
            snippet_scroll = Gtk.ScrolledWindow()
            snippet_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            commands = Gtk.ListBox()
            commands.set_selection_mode(Gtk.SelectionMode.NONE)
            for title, command in SHORTCUTS:
                row = Gtk.ListBoxRow()
                row.set_activatable(False)
                b = button(title, "edit-copy-symbolic", lambda c=command: self.copy_command(c), command)
                b.set_relief(Gtk.ReliefStyle.NONE)
                row.add(b)
                commands.add(row)
            snippet_scroll.add(commands)
            snippets.pack_start(snippet_scroll, True, True, 0)
            sections.append_page(snippets, Gtk.Label(label="Commands"))
            self.sidebar.pack_start(sections, True, True, 0)
            self.sidebar_sections = sections
            self.refresh_places()

        def refresh_places(self):
            for row in self.places.get_children():
                self.places.remove(row)
            home = str(Path.home())
            choices = [("Home", home, "user-home-symbolic")]
            for name, directory, symbol in (
                ("Desktop", GLib.UserDirectory.DIRECTORY_DESKTOP, "user-desktop-symbolic"),
                ("Documents", GLib.UserDirectory.DIRECTORY_DOCUMENTS, "folder-documents-symbolic"),
                ("Downloads", GLib.UserDirectory.DIRECTORY_DOWNLOAD, "folder-download-symbolic"),
            ):
                path = GLib.get_user_special_dir(directory)
                if path and path != home and os.path.isdir(path):
                    choices.append((name, path, symbol))
            projects = os.path.join(home, "Projects")
            if os.path.isdir(projects):
                choices.append(("Projects", projects, "folder-symbolic"))
            choices.append(("Filesystem", "/", "drive-harddisk-symbolic"))
            for label, directory, symbol, bookmark in [
                *( (label, directory, symbol, False) for label, directory, symbol in choices ),
                *( (os.path.basename(path) or path, path, "user-bookmarks-symbolic", True) for path in settings["bookmarks"] ),
            ]:
                row = Gtk.ListBoxRow()
                row.directory, row.bookmark = directory, bookmark
                line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, margin=6)
                line.pack_start(icon(symbol), False, False, 0)
                text = Gtk.Label(label=label, xalign=0)
                text.set_ellipsize(Pango.EllipsizeMode.END)
                line.pack_start(text, True, True, 0)
                row.add(line)
                row.set_tooltip_text(directory)
                self.places.add(row)
            self.places.show_all()

        def open_selected_place(self):
            row = self.places.get_selected_row()
            if row:
                self.new_tab(row.directory)

        def add_bookmark(self):
            path = self.cwd()
            if path not in settings["bookmarks"] and len(settings["bookmarks"]) < MAX_BOOKMARKS:
                settings["bookmarks"].append(path)
                self.persist()
                self.refresh_places()
            self.notify("Bookmarked " + path)

        def remove_bookmark(self):
            row = self.places.get_selected_row()
            if row and row.bookmark:
                settings["bookmarks"].remove(row.directory)
                self.persist()
                self.refresh_places()
            else:
                self.notify("Select a saved bookmark to remove.")

        def copy_command(self, command):
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(command, -1)
            self.notify("Copied: " + command)

        def open_folder(self):
            dialog = Gtk.FileChooserDialog(title="Open folder in new tab", transient_for=self.window,
                                           action=Gtk.FileChooserAction.SELECT_FOLDER)
            dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK)
            dialog.set_current_folder(self.cwd())
            filename = dialog.get_filename() if dialog.run() == Gtk.ResponseType.OK else None
            dialog.destroy()
            if filename:
                self.new_tab(filename)

        def notify(self, text):
            self.message.set_text(text)
            self.message.set_tooltip_text(text)

        def persist(self):
            try:
                save_settings(settings)
            except (OSError, ValueError, TypeError) as exc:
                self.notify("Settings: " + str(exc))

        def apply_visibility(self):
            for widget, key in ((self.sidebar, "sidebar"), (self.toolbar, "toolbar")):
                widget.set_no_show_all(not settings[key])
                widget.set_visible(settings[key])
            for info in self.panes.values():
                scroll = info["scroll"]
                scroll.set_no_show_all(not settings["scrollbar"])
                scroll.set_visible(settings["scrollbar"])

        def toggle_sidebar(self):
            settings["sidebar"] = not settings["sidebar"]
            self.apply_visibility()
            self.persist()

        def toggle_toolbar(self):
            settings["toolbar"] = not settings["toolbar"]
            self.apply_visibility()
            self.persist()

        def set_theme(self, name):
            if name in THEMES:
                self.theme_select.set_active(list(THEMES).index(name))

        def change_theme(self, combo):
            name = combo.get_active_text()
            if name in THEMES and name != settings["theme"]:
                settings["theme"] = name
                for term in self.panes:
                    self.apply(term)
                self.persist()

        def active(self):
            index = self.notebook.get_current_page()
            page = self.notebook.get_nth_page(index) if index >= 0 else None
            if page is None:
                return None
            entries = [t for t, p in self.panes.items() if p["page"] == page]
            return self.focus if self.focus in entries else (entries[0] if entries else None)

        def with_term(self, action):
            term = self.active()
            if term is not None:
                return action(term)

        def term_directory(self, term):
            if term in self.panes:
                info = self.panes[term]
                uri = term.get_current_directory_uri()
                if uri:
                    try:
                        path, host = GLib.filename_from_uri(uri)
                        if host in (None, "", "localhost") and os.path.isdir(path):
                            return path
                    except (ValueError, GLib.Error):
                        pass
                # Bash and other shells often omit OSC 7. Linux exposes the
                # working directory of our own PTY child without injecting
                # any commands into the user's shell.
                pid = info.get("pid")
                if info["alive"] and pid:
                    try:
                        path = os.readlink(f"/proc/{pid}/cwd")
                        if os.path.isdir(path):
                            return path
                    except OSError:
                        pass
                return info["cwd"]
            return base_cwd

        def cwd(self):
            return self.term_directory(self.active())

        def apply(self, terminal):
            def rgba(color):
                result = Gdk.RGBA()
                result.parse(color)
                return result
            foreground, background, palette = theme_palette(settings["theme"])
            terminal.set_colors(rgba(foreground), rgba(background), [rgba(color) for color in palette])
            terminal.set_color_cursor(rgba(foreground))
            terminal.set_font(Pango.FontDescription.from_string(settings["font"]))
            terminal.set_scrollback_lines(settings["scrollback"])
            terminal.set_scroll_on_output(False)
            terminal.set_scroll_on_keystroke(True)
            terminal.set_audible_bell(False)
            terminal.set_allow_hyperlink(True)
            terminal.set_cursor_shape({"Block": Vte.CursorShape.BLOCK, "I-beam": Vte.CursorShape.IBEAM,
                                       "Underline": Vte.CursorShape.UNDERLINE}[settings["cursor"]])
            terminal.set_cursor_blink_mode(Vte.CursorBlinkMode.ON if settings["cursor_blink"] else Vte.CursorBlinkMode.OFF)

        def spawn_shell(self, term, cwd):
            info = self.panes[term]
            shell = info["shell"]
            env = os.environ.copy()
            local_bin = str(Path.home() / ".local/bin")
            env["PATH"] = os.pathsep.join([local_bin, env.get("PATH", os.defpath)])
            env["TERM"] = "xterm-256color"
            env["COLORTERM"] = "truecolor"
            info["cwd"], info["pid"], info["alive"] = cwd, None, False
            try:
                ok, pid = term.spawn_sync(Vte.PtyFlags.DEFAULT, cwd, [shell],
                                          [f"{k}={v}" for k, v in env.items()],
                                          GLib.SpawnFlags.DEFAULT, None, None, None)
                info["alive"] = bool(ok and pid > 0)
                info["pid"] = pid if info["alive"] else None
            except GLib.Error as exc:
                term.feed(("Unable to start shell: " + str(exc) + "\r\n").encode())

        def make_pane(self, page, cwd):
            shell = resolve_shell(settings["shell"])
            term = Vte.Terminal()
            self.apply(term)
            scroll = Gtk.Scrollbar(orientation=Gtk.Orientation.VERTICAL, adjustment=term.get_vadjustment())
            scroll.set_no_show_all(not settings["scrollbar"])
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            box.pack_start(term, True, True, 0)
            box.pack_end(scroll, False, False, 0)
            self.panes[term] = {"box": box, "page": page, "scroll": scroll, "alive": False, "shell": shell, "cwd": cwd, "pid": None}
            term.connect("focus-in-event", self.on_focus)
            term.connect("window-title-changed", self.refresh_title)
            term.connect("size-allocate", lambda t, *_: self.update_status(t))
            term.connect("child-exited", self.on_exit)
            term.connect("button-press-event", self.context_menu)
            self.spawn_shell(term, cwd)
            return term, box

        def set_split_ratio(self, pane, ratio):
            def size_ready(widget, allocation):
                size = allocation.width if widget.get_orientation() == Gtk.Orientation.HORIZONTAL else allocation.height
                if size > 10:
                    widget.set_position(int(size * ratio))
                    widget.disconnect(handler)
            handler = pane.connect("size-allocate", size_ready)

        def layout_widget(self, page, data):
            if data["type"] == "terminal":
                return self.make_pane(page, data["cwd"])[1]
            direction = Gtk.Orientation.HORIZONTAL if data["orientation"] == "horizontal" else Gtk.Orientation.VERTICAL
            pane = Gtk.Paned(orientation=direction)
            pane.set_wide_handle(True)
            pane.pack1(self.layout_widget(page, data["first"]), True, False)
            pane.pack2(self.layout_widget(page, data["second"]), True, False)
            self.set_split_ratio(pane, data["ratio"])
            return pane

        def new_tab(self, cwd=None, name="", layout=None):
            if self.notebook.get_n_pages() >= MAX_TABS or len(self.panes) >= MAX_PANES:
                self.notify("Tab or pane limit reached.")
                return
            cwd = cwd or self.cwd()
            if not os.path.isdir(cwd):
                self.notify("Folder does not exist: " + cwd)
                return
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            if layout is None:
                term, content = self.make_pane(page, cwd)
            else:
                content = self.layout_widget(page, layout)
                term = next(t for t, p in self.panes.items() if p["page"] == page)
            page.pack_start(content, True, True, 0)
            label = Gtk.Label(label=name or os.path.basename(self.panes[term]["shell"]))
            label.set_width_chars(10)
            label.set_max_width_chars(24)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            self.tab_names[page], self.tab_labels[page] = name, label
            tab = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            tab.pack_start(icon("utilities-terminal-symbolic"), False, False, 0)
            event = Gtk.EventBox()
            event.add(label)
            event.connect("button-press-event", lambda _w, e: self.tab_menu(page, e))
            tab.pack_start(event, True, True, 0)
            close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
            close.set_relief(Gtk.ReliefStyle.NONE)
            close.set_tooltip_text("Close tab")
            close.connect("clicked", lambda *_: self.close_tab(page))
            tab.pack_end(close, False, False, 0)
            self.notebook.append_page(page, tab)
            self.notebook.set_tab_reorderable(page, True)
            page.show_all()
            tab.show_all()
            self.notebook.set_current_page(self.notebook.page_num(page))
            self.focus = term
            term.grab_focus()
            self.refresh_title(term)
            self.apply_visibility()

        def tab_menu(self, page, event):
            if event.button != 3:
                return False
            self.notebook.set_current_page(self.notebook.page_num(page))
            menu = Gtk.Menu()
            for title, action in (("Rename tab", self.rename_tab), ("Duplicate tab", self.duplicate_tab),
                                  ("Close tab", lambda: self.close_tab(page))):
                item = Gtk.MenuItem(label=title)
                item.connect("activate", lambda _w, cb=action: cb())
                menu.append(item)
            menu.show_all()
            menu.popup_at_pointer(event)
            return True

        def rename_tab(self, name=None):
            term = self.active()
            if not term:
                return
            page = self.panes[term]["page"]
            if name is None:
                dialog = Gtk.Dialog(title="Rename tab", transient_for=self.window, modal=True)
                dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Rename", Gtk.ResponseType.OK)
                entry = Gtk.Entry(text=self.tab_names.get(page, ""), margin=12)
                entry.set_placeholder_text("Leave empty to use automatic title")
                entry.set_max_length(80)
                entry.connect("activate", lambda *_: dialog.response(Gtk.ResponseType.OK))
                dialog.get_content_area().add(entry)
                dialog.show_all()
                name = entry.get_text() if dialog.run() == Gtk.ResponseType.OK else None
                dialog.destroy()
            if isinstance(name, str):
                self.tab_names[page] = name.strip().replace("\n", " ")[:80]
                self.refresh_title(term)

        def duplicate_tab(self):
            term = self.active()
            if term:
                self.new_tab(self.cwd(), self.tab_names.get(self.panes[term]["page"], ""))

        def new_window(self):
            subprocess.Popen([_python(), "-I", str(Path(__file__).resolve()),
                              "--settings", json.dumps(settings), "--",
                              "--working-directory", self.cwd(), "--shell", resolve_shell(settings["shell"])],
                             start_new_session=True)

        def split(self, orientation):
            term = self.active()
            if not term or len(self.panes) >= MAX_PANES:
                self.notify("Pane limit reached or no active terminal.")
                return
            info = self.panes[term]
            old = info["box"]
            parent = old.get_parent()
            slot = parent.get_child1() == old if isinstance(parent, Gtk.Paned) else None
            new, box = self.make_pane(info["page"], self.cwd())
            parent.remove(old)
            pane = Gtk.Paned(orientation=orientation)
            pane.set_wide_handle(True)
            pane.pack1(old, True, False)
            pane.pack2(box, True, False)
            if isinstance(parent, Gtk.Paned):
                (parent.pack1 if slot else parent.pack2)(pane, True, False)
            else:
                parent.pack_start(pane, True, True, 0)
            self.set_split_ratio(pane, 0.5)
            pane.show_all()
            self.focus = new
            new.grab_focus()
            self.refresh_title(new)
            self.apply_visibility()

        def serialize_layout(self, widget):
            if isinstance(widget, Gtk.Paned):
                direction = widget.get_orientation()
                size = widget.get_allocated_width() if direction == Gtk.Orientation.HORIZONTAL else widget.get_allocated_height()
                ratio = max(0.1, min(0.9, widget.get_position() / size)) if size > 10 else 0.5
                return {"type": "split", "orientation": "horizontal" if direction == Gtk.Orientation.HORIZONTAL else "vertical",
                        "ratio": ratio, "first": self.serialize_layout(widget.get_child1()),
                        "second": self.serialize_layout(widget.get_child2())}
            term = next(t for t, info in self.panes.items() if info["box"] == widget)
            return {"type": "terminal", "cwd": self.term_directory(term)}

        def snapshot_workspace(self):
            tabs = []
            for index in range(self.notebook.get_n_pages()):
                page = self.notebook.get_nth_page(index)
                tabs.append({"name": self.tab_names.get(page, ""), "layout": self.serialize_layout(page.get_children()[0])})
            return validate_workspace({"version": 1, "tabs": tabs, "active": self.notebook.get_current_page()}, base_cwd)

        def save_workspace(self):
            try:
                _write_json(workspace_path(settings["id"]), self.snapshot_workspace())
                self.notify("Workspace saved (directories and layout).")
            except (OSError, ValueError, TypeError) as exc:
                self.notify("Workspace: " + str(exc))

        def restore_workspace(self):
            try:
                saved = validate_workspace(json.loads(workspace_path(settings["id"]).read_text(encoding="utf-8")), base_cwd)
                def count(node):
                    return 1 if node["type"] == "terminal" else count(node["first"]) + count(node["second"])
                initial = self.notebook.get_n_pages()
                if initial + len(saved["tabs"]) > MAX_TABS or len(self.panes) + sum(count(t["layout"]) for t in saved["tabs"]) > MAX_PANES:
                    raise ValueError("Close some tabs before opening this workspace")
                for tab in saved["tabs"]:
                    self.new_tab(base_cwd, tab["name"], tab["layout"])
                self.notebook.set_current_page(initial + saved["active"])
                self.notify("Workspace opened; previous shell processes are not restored.")
            except (OSError, ValueError, TypeError) as exc:
                self.notify("Workspace: " + str(exc))

        def restart_shell(self):
            term = self.active()
            if term and not self.panes[term]["alive"]:
                self.spawn_shell(term, self.term_directory(term))
                self.refresh_title(term)
                term.grab_focus()
            elif term:
                self.notify("This shell is still running.")

        def close_active(self):
            term = self.active()
            if not term:
                return
            info = self.panes[term]
            box, page = info["box"], info["page"]
            parent = box.get_parent()
            if not isinstance(parent, Gtk.Paned):
                self.close_tab(page)
                return
            if info["alive"] and not self.confirm("Close this running shell?"):
                return
            other = parent.get_child2() if parent.get_child1() == box else parent.get_child1()
            grand = parent.get_parent()
            first = grand.get_child1() == parent if isinstance(grand, Gtk.Paned) else None
            parent.remove(other)
            grand.remove(parent)
            del self.panes[term]
            parent.destroy()
            if isinstance(grand, Gtk.Paned):
                (grand.pack1 if first else grand.pack2)(other, True, False)
            else:
                grand.pack_start(other, True, True, 0)
            other.show_all()
            self.focus = self.active()
            if self.focus:
                self.focus.grab_focus()
                self.refresh_title(self.focus)
            self.apply_visibility()

        def close_tab(self, page):
            targets = [t for t, p in self.panes.items() if p["page"] == page]
            if any(self.panes[t]["alive"] for t in targets) and not self.confirm("Close the running shells in this tab?"):
                return
            for term in targets:
                del self.panes[term]
            self.tab_names.pop(page, None)
            self.tab_labels.pop(page, None)
            index = self.notebook.page_num(page)
            if index >= 0:
                self.notebook.remove_page(index)
                page.destroy()
            if self.notebook.get_n_pages() == 0:
                self.window.destroy()

        def confirm(self, message):
            dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                                       message_type=Gtk.MessageType.QUESTION,
                                       buttons=Gtk.ButtonsType.OK_CANCEL, text=message)
            result = dialog.run() == Gtk.ResponseType.OK
            dialog.destroy()
            return result

        def on_close(self, *_):
            return any(p["alive"] for p in self.panes.values()) and not self.confirm("Close all running shells?")

        def on_destroy(self, *_):
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = None
            # Save only settings, not shell history or terminal contents.
            self.persist()
            if Gtk.main_level():
                Gtk.main_quit()

        def on_exit(self, term, status):
            if term in self.panes:
                info = self.panes[term]
                info["cwd"] = self.term_directory(term)
                info["alive"], info["pid"] = False, None
                term.feed(("\r\n[Shell exited. Use Terminal > Restart exited shell, or close the pane.]\r\n").encode())
                self.update_status(term)

        def on_focus(self, term, _event):
            self.focus = term
            self.refresh_title(term)
            return False

        def on_switch(self, _nb, page, _index):
            self.focus = next((t for t, p in self.panes.items() if p["page"] == page), None)
            if self.focus:
                self.refresh_title(self.focus)

        def refresh_title(self, term):
            if term not in self.panes:
                return
            info = self.panes[term]
            custom = self.tab_names.get(info["page"], "")
            title = (custom or term.get_window_title() or os.path.basename(self.term_directory(term)) or "/").replace("\n", " ")[:80]
            label = self.tab_labels.get(info["page"])
            if label:
                label.set_text(title)
            if self.active() == term:
                self.window.set_title(f"{title} — {settings['title']}")
            self.update_status(term)

        def update_status(self, term):
            if term == self.active() and term in self.panes:
                info = self.panes[term]
                state = os.path.basename(info["shell"]) if info["alive"] else "Exited"
                self.status.set_text(f"{state}  |  {term.get_column_count()} × {term.get_row_count()}  |  UTF-8")
                path = self.term_directory(term)
                home = str(Path.home())
                short = "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path
                self.path_label.set_text(short)
                self.path_label.set_tooltip_text(path)

        def tick(self):
            term = self.active()
            if term:
                self.refresh_title(term)
            window = self.window.get_window()
            if window and not window.get_state() & (Gdk.WindowState.MAXIMIZED | Gdk.WindowState.FULLSCREEN):
                width, height = self.window.get_size()
                if 320 <= width <= 4096 and 240 <= height <= 2160:
                    settings["width"], settings["height"] = width, height
            return True

        def copy(self):
            self.with_term(lambda t: t.copy_clipboard_format(Vte.Format.TEXT))

        def paste(self):
            self.with_term(lambda t: t.paste_clipboard())

        def context_menu(self, term, event):
            if event.button != 3:
                return False
            self.focus = term
            menu = Gtk.Menu()
            for label, action in (("Copy", self.copy), ("Paste", self.paste),
                                  ("Find", self.show_search), ("New tab here", self.new_tab),
                                  ("Bookmark directory", self.add_bookmark),
                                  ("Split left/right", lambda: self.split(Gtk.Orientation.HORIZONTAL)),
                                  ("Restart exited shell", self.restart_shell), ("Close pane", self.close_active)):
                item = Gtk.MenuItem(label=label)
                item.connect("activate", lambda _w, cb=action: cb())
                menu.append(item)
            menu.show_all()
            menu.popup_at_pointer(event)
            return True

        def show_search(self):
            self.searchbar.set_no_show_all(False)
            self.searchbar.show_all()
            self.query.grab_focus()

        def hide_search(self):
            self.searchbar.hide()
            self.searchbar.set_no_show_all(True)
            if self.active():
                self.active().grab_focus()

        def find(self, previous):
            term = self.active()
            query = self.query.get_text()
            if term and query:
                try:
                    pattern = query if self.regex_search.get_active() else re.escape(query)
                    flags = 0x400 | (0 if self.match_case.get_active() else 0x8)
                    regex = Vte.Regex.new_for_search(pattern, -1, flags)
                    term.search_set_regex(regex, 0)
                    term.search_set_wrap_around(True)
                    found = term.search_find_previous() if previous else term.search_find_next()
                    self.notify("Match found" if found else "No matches")
                except GLib.Error as exc:
                    self.notify("Invalid search: " + str(exc))

        def zoom(self, delta):
            self.with_term(lambda t: t.set_font_scale(max(.5, min(3, t.get_font_scale() + delta * .1))))

        def fullscreen(self):
            if self.window.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
                self.window.unfullscreen()
            else:
                self.window.fullscreen()

        def preferences(self):
            dialog = Gtk.Dialog(title="Preferences", transient_for=self.window, modal=True)
            dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
            grid = Gtk.Grid(column_spacing=12, row_spacing=8, margin=12)
            dialog.get_content_area().add(grid)
            font = Gtk.FontButton(font=settings["font"])
            theme = Gtk.ComboBoxText()
            for value in THEMES:
                theme.append_text(value)
            theme.set_active(list(THEMES).index(settings["theme"]))
            cursor = Gtk.ComboBoxText()
            for value in CURSORS:
                cursor.append_text(value)
            cursor.set_active(list(CURSORS).index(settings["cursor"]))
            history = Gtk.SpinButton.new_with_range(100, 200000, 100)
            history.set_value(settings["scrollback"])
            shell = Gtk.Entry(text=settings["shell"])
            shell.set_placeholder_text("Default login shell")
            for i, (label, widget) in enumerate((("Font", font), ("Color scheme", theme), ("Cursor", cursor),
                                                  ("Scrollback lines", history), ("Shell for new tabs", shell))):
                grid.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
                grid.attach(widget, 1, i, 1, 1)
            toggles = {}
            for index, (key, title) in enumerate((("cursor_blink", "Blinking cursor"), ("scrollbar", "Show scrollbar"),
                                                   ("sidebar", "Show sidebar"), ("toolbar", "Show toolbar")), 5):
                widget = Gtk.CheckButton(label=title)
                widget.set_active(settings[key])
                grid.attach(widget, 0, index, 2, 1)
                toggles[key] = widget
            dialog.show_all()
            if dialog.run() == Gtk.ResponseType.OK:
                proposed = dict(settings, font=font.get_font_name(), theme=theme.get_active_text(),
                                cursor=cursor.get_active_text(), scrollback=history.get_value_as_int(),
                                shell=shell.get_text().strip(), **{k: v.get_active() for k, v in toggles.items()})
                try:
                    resolve_shell(proposed["shell"])
                    save_settings(proposed)
                    settings.update(proposed)
                    self.set_theme(settings["theme"])
                    for term in self.panes:
                        self.apply(term)
                    self.apply_visibility()
                    self.notify("Preferences saved.")
                except (OSError, ValueError) as exc:
                    self.notify(str(exc))
            dialog.destroy()

        def about(self):
            about = Gtk.AboutDialog(transient_for=self.window, modal=True)
            about.set_program_name(settings["title"])
            about.set_comments("A classic, native terminal emulator for Linux, powered by Memingo and VTE.")
            about.set_website("https://github.com/Reaccionador2Jeje/Memingo")
            about.run()
            about.destroy()

    return TerminalWindow()

def main(argv=None):
    parser = argparse.ArgumentParser(description="Memingo GTK/VTE backend")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--settings", default="{}")
    parser.add_argument("app_args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    # Help and argument errors must work without GTK or a graphical session.
    if not args.probe:
        application = argparse.ArgumentParser(prog="mingoterm")
        application.add_argument("--working-directory", "-d")
        application.add_argument("--shell")
        application.add_argument("--theme", choices=list(THEMES))
        application.add_argument("--restore-workspace", action="store_true")
        app_args = args.app_args[1:] if args.app_args[:1] == ["--"] else args.app_args
        parsed = application.parse_args(app_args)
    try:
        Gtk, Gdk, GLib, Vte, Pango = _gtk()
    except (ImportError, ValueError) as exc:
        print(f"GTK/VTE unavailable: {exc}\nInstall on AnduinOS: {DEPENDENCIES}", file=sys.stderr)
        return 1
    if args.probe:
        return 0
    try:
        ready, _ = Gtk.init_check([])
        if not ready:
            raise ValueError("No graphical session available (DISPLAY/WAYLAND_DISPLAY)")
        app = create_application(normalize_options(json.loads(args.settings)),
                                 parsed.working_directory, parsed.shell, parsed.theme, parsed.restore_workspace)
        Gtk.main()
        return 0
    except (ValueError, OSError, GLib.Error) as exc:
        print(f"Terminal error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
