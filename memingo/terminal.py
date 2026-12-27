"""GTK 3/VTE bridge for Memingo applications; no GUI dependency at import time."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

DEPENDENCIES = "sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91"
THEMES = {
    "Dark": ("#dedede", "#202020"),
    "Light": ("#202020", "#f8f8f8"),
    "Green": ("#8ce39b", "#132219"),
    "Solarized": ("#839496", "#002b36"),
}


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
    }
    if settings["theme"] not in THEMES:
        raise ValueError("unknown terminal theme")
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
            for key in ("font", "theme", "scrollback", "shell"):
                if key in saved:
                    settings[key] = saved[key]
        return normalize_options(settings)
    except (OSError, ValueError, TypeError):
        return defaults


def save_settings(settings):
    path = settings_path(settings["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({k: settings[k] for k in ("font", "theme", "scrollback", "shell")},
                               indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def create_application(defaults, initial_cwd=None, shell_override=None):
    Gtk, Gdk, GLib, Vte, Pango = _gtk()
    settings = load_settings(defaults)
    if shell_override:
        settings["shell"] = shell_override
    resolve_shell(settings["shell"])
    base_cwd = os.path.abspath(os.path.expanduser(initial_cwd or settings["cwd"] or os.getcwd()))
    if not os.path.isdir(base_cwd):
        raise ValueError(f"working directory not found: {base_cwd}")

    class TerminalWindow:
        def __init__(self):
            self.window = Gtk.Window(title=settings["title"])
            self.window.set_default_size(settings["width"], settings["height"])
            self.window.set_icon_name("utilities-terminal")
            self.window.connect("delete-event", self.on_close)
            self.window.connect("destroy", lambda *_: Gtk.main_quit() if Gtk.main_level() else None)
            self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.window.add(self.root)
            self.accels = Gtk.AccelGroup()
            self.window.add_accel_group(self.accels)
            self.menu = Gtk.MenuBar()
            self.root.pack_start(self.menu, False, False, 0)
            self.notebook = Gtk.Notebook()
            self.notebook.set_scrollable(True)
            self.notebook.set_show_border(False)
            self.notebook.connect("switch-page", self.on_switch)
            self.root.pack_start(self.notebook, True, True, 0)
            self.searchbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            self.searchbar.set_border_width(5)
            self.query = Gtk.SearchEntry()
            self.query.set_placeholder_text("Find in terminal")
            self.query.connect("activate", lambda *_: self.find(False))
            self.searchbar.pack_start(self.query, True, True, 0)
            for label, action in (("Previous", lambda: self.find(True)),
                                  ("Next", lambda: self.find(False)),
                                  ("Close", lambda: self.searchbar.hide())):
                button = Gtk.Button(label=label)
                button.connect("clicked", lambda _w, cb=action: cb())
                self.searchbar.pack_start(button, False, False, 0)
            self.root.pack_start(self.searchbar, False, False, 0)
            self.status = Gtk.Label(label="Ready")
            self.status.set_xalign(0)
            self.status.set_margin_start(8)
            self.root.pack_end(self.status, False, False, 4)
            self.panes = {}
            self.focus = None
            self.add_menu("File", [
                ("New tab", "<Ctrl><Shift>T", self.new_tab),
                ("New window", "<Ctrl><Shift>N", self.new_window),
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
                ("Zoom in", "<Ctrl>plus", lambda: self.zoom(1)),
                ("Zoom out", "<Ctrl>minus", lambda: self.zoom(-1)),
                ("Reset zoom", "<Ctrl>0", lambda: self.with_term(lambda t: t.set_font_scale(1.0))),
                ("Fullscreen", "F11", self.fullscreen),
            ])
            self.add_menu("Terminal", [
                ("Split left/right", "<Ctrl><Shift>D", lambda: self.split(Gtk.Orientation.HORIZONTAL)),
                ("Split top/bottom", "<Ctrl><Shift>E", lambda: self.split(Gtk.Orientation.VERTICAL)),
                ("Next tab", "<Ctrl>Page_Down", self.notebook.next_page),
                ("Previous tab", "<Ctrl>Page_Up", self.notebook.prev_page),
                ("Reset and clear", None, lambda: self.with_term(lambda t: t.reset(True, True))),
            ])
            self.add_menu("Help", [("About", None, self.about)])
            self.new_tab()
            self.window.show_all()
            self.searchbar.hide()
            if self.focus:
                self.focus.grab_focus()

        def add_menu(self, name, items):
            top = Gtk.MenuItem(label=name)
            menu = Gtk.Menu()
            top.set_submenu(menu)
            self.menu.append(top)
            for label, shortcut, fn in items:
                item = Gtk.MenuItem(label=label)
                item.connect("activate", lambda _w, cb=fn: cb())
                if shortcut:
                    key, mods = Gtk.accelerator_parse(shortcut)
                    item.add_accelerator("activate", self.accels, key, mods, Gtk.AccelFlags.VISIBLE)
                menu.append(item)

        def active(self):
            page = self.notebook.get_nth_page(self.notebook.get_current_page())
            if page is None:
                return None
            entries = [t for t, p in self.panes.items() if p["page"] == page]
            return self.focus if self.focus in entries else (entries[0] if entries else None)

        def with_term(self, action):
            term = self.active()
            if term is not None:
                return action(term)

        def cwd(self):
            term = self.active()
            if term:
                uri = term.get_current_directory_uri()
                if uri:
                    try:
                        path, host = GLib.filename_from_uri(uri)
                        if host in (None, "", "localhost") and os.path.isdir(path):
                            return path
                    except (ValueError, GLib.Error):
                        pass
            return base_cwd

        def apply(self, terminal):
            fg, bg = (Gdk.RGBA(), Gdk.RGBA())
            foreground, background = THEMES[settings["theme"]]
            fg.parse(foreground)
            bg.parse(background)
            terminal.set_color_foreground(fg)
            terminal.set_color_background(bg)
            terminal.set_font(Pango.FontDescription.from_string(settings["font"]))
            terminal.set_scrollback_lines(settings["scrollback"])
            terminal.set_scroll_on_output(False)
            terminal.set_scroll_on_keystroke(True)
            terminal.set_audible_bell(False)
            terminal.set_allow_hyperlink(True)

        def make_pane(self, page, cwd):
            shell = resolve_shell(settings["shell"])
            term = Vte.Terminal()
            self.apply(term)
            scroll = Gtk.Scrollbar(orientation=Gtk.Orientation.VERTICAL,
                                   adjustment=term.get_vadjustment())
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            box.pack_start(term, True, True, 0)
            box.pack_end(scroll, False, False, 0)
            self.panes[term] = {"box": box, "page": page, "alive": False, "shell": shell}
            term.connect("focus-in-event", self.on_focus)
            term.connect("window-title-changed", self.refresh_title)
            term.connect("size-allocate", lambda t, *_: self.update_status(t))
            term.connect("child-exited", self.on_exit)
            term.connect("button-press-event", self.context_menu)
            env = os.environ.copy()
            local_bin = str(Path.home() / ".local/bin")
            env["PATH"] = os.pathsep.join([local_bin, env.get("PATH", os.defpath)])
            env["TERM"] = "xterm-256color"
            env["COLORTERM"] = "truecolor"
            try:
                ok, pid = term.spawn_sync(Vte.PtyFlags.DEFAULT, cwd, [shell],
                                          [f"{k}={v}" for k, v in env.items()],
                                          GLib.SpawnFlags.DEFAULT, None, None, None)
                self.panes[term]["alive"] = bool(ok and pid > 0)
            except GLib.Error as exc:
                term.feed(("Unable to start shell: " + str(exc) + "\r\n").encode())
            return term, box

        def new_tab(self):
            cwd = self.cwd()
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            term, box = self.make_pane(page, cwd)
            page.pack_start(box, True, True, 0)
            label = Gtk.Label(label=os.path.basename(self.panes[term]["shell"]))
            tab = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            tab.pack_start(label, True, True, 0)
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

        def new_window(self):
            subprocess.Popen([_python(), "-I", str(Path(__file__).resolve()),
                              "--settings", json.dumps(settings), "--",
                              "--working-directory", self.cwd()], start_new_session=True)

        def split(self, orientation):
            term = self.active()
            if not term:
                return
            info = self.panes[term]
            old = info["box"]
            parent = old.get_parent()
            slot = parent.get_child1() == old if isinstance(parent, Gtk.Paned) else None
            cwd = self.cwd()
            new, box = self.make_pane(info["page"], cwd)
            parent.remove(old)
            pane = Gtk.Paned(orientation=orientation)
            pane.pack1(old, True, False)
            pane.pack2(box, True, False)
            if isinstance(parent, Gtk.Paned):
                (parent.pack1 if slot else parent.pack2)(pane, True, False)
            else:
                parent.pack_start(pane, True, True, 0)
            pane.show_all()
            size = pane.get_allocated_width() if orientation == Gtk.Orientation.HORIZONTAL else pane.get_allocated_height()
            if size > 10:
                pane.set_position(size // 2)
            self.focus = new
            new.grab_focus()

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

        def close_tab(self, page):
            targets = [t for t, p in self.panes.items() if p["page"] == page]
            if any(self.panes[t]["alive"] for t in targets) and not self.confirm("Close the running shells in this tab?"):
                return
            for term in targets:
                del self.panes[term]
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

        def on_exit(self, term, status):
            if term in self.panes:
                self.panes[term]["alive"] = False
                term.feed(("\r\n[Process exited — close this pane or open a new tab]\r\n").encode())
                self.update_status(term)

        def on_focus(self, term, _event):
            self.focus = term
            self.refresh_title(term)
            return False

        def on_switch(self, _nb, page, _index):
            if hasattr(self, "panes"):
                self.focus = next((t for t, p in self.panes.items() if p["page"] == page), None)
                if self.focus:
                    self.refresh_title(self.focus)

        def refresh_title(self, term):
            if term not in self.panes:
                return
            info = self.panes[term]
            title = (term.get_window_title() or os.path.basename(info["shell"])).replace("\n", " ")[:70]
            tab = self.notebook.get_tab_label(info["page"])
            if tab:
                tab.get_children()[0].set_text(title)
            if self.active() == term:
                self.window.set_title(f"{title} — {settings['title']}")
            self.update_status(term)

        def update_status(self, term):
            if term == self.active() and term in self.panes:
                info = self.panes[term]
                state = os.path.basename(info["shell"]) if info["alive"] else "Exited"
                self.status.set_text(f"{state}  •  {term.get_column_count()} × {term.get_row_count()}  •  UTF-8")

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
                                  ("Find", self.show_search), ("New tab", self.new_tab)):
                item = Gtk.MenuItem(label=label)
                item.connect("activate", lambda _w, cb=action: cb())
                menu.append(item)
            menu.show_all()
            menu.popup_at_pointer(event)
            return True

        def show_search(self):
            self.searchbar.show_all()
            self.query.grab_focus()

        def find(self, previous):
            term = self.active()
            query = self.query.get_text()
            if term and query:
                escaped = re.escape(query)
                regex = Vte.Regex.new_for_search(escaped, -1, 0x400)  # PCRE2_MULTILINE
                term.search_set_regex(regex, 0)
                term.search_set_wrap_around(True)
                found = term.search_find_previous() if previous else term.search_find_next()
                self.query.set_tooltip_text("Match found" if found else "No matches")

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
            history = Gtk.SpinButton.new_with_range(100, 200000, 100)
            history.set_value(settings["scrollback"])
            shell = Gtk.Entry(text=settings["shell"])
            shell.set_placeholder_text("Default login shell")
            for i, (label, widget) in enumerate((("Font", font), ("Color scheme", theme),
                                                  ("Scrollback lines", history), ("Shell for new tabs", shell))):
                grid.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
                grid.attach(widget, 1, i, 1, 1)
            dialog.show_all()
            if dialog.run() == Gtk.ResponseType.OK:
                proposed = dict(settings, font=font.get_font_name(), theme=theme.get_active_text(),
                                scrollback=history.get_value_as_int(), shell=shell.get_text().strip())
                try:
                    resolve_shell(proposed["shell"])
                    save_settings(proposed)
                    settings.update(proposed)
                    for term in self.panes:
                        self.apply(term)
                except (OSError, ValueError) as exc:
                    self.status.set_text(str(exc))
            dialog.destroy()

        def about(self):
            about = Gtk.AboutDialog(transient_for=self.window, modal=True)
            about.set_program_name(settings["title"])
            about.set_comments("Native terminal emulator using the Memingo GUI bridge and VTE.")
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
                                 parsed.working_directory, parsed.shell)
        Gtk.main()
        return 0
    except (ValueError, OSError, GLib.Error) as exc:
        print(f"Terminal error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
