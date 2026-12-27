"""Optional native desktop widgets. Import Tk only when requested."""
def namespace(invoke, project_directory="."):
    from .icons import app_identity, read_icon, window_png

    def app_icon():
        _, icon, _ = app_identity(project_directory)
        return str(icon.path) if icon else ""

    def apply_icon(root, tk, icon):
        import base64
        image = tk.PhotoImage(master=root, data=base64.b64encode(window_png(icon)).decode("ascii"))
        root.iconphoto(True, image)
        root._memingo_icon = image
        return True

    def toolkit():
        try:
            import tkinter as tk
            from tkinter import ttk, messagebox, filedialog
        except ImportError as exc:
            raise ValueError("GUI requires Tkinter (install python3-tk)") from exc
        return tk, ttk, messagebox, filedialog

    def window(title="Memingo", width=640, height=480, icon=None):
        tk, ttk, _, _ = toolkit()
        desktop_id, default_icon, package_root = app_identity(project_directory)
        selected = read_icon(package_root, icon) if icon is not None else default_icon
        root = tk.Tk(className=desktop_id or "Memingo")
        if selected:
            try:
                apply_icon(root, tk, selected)
            except (ValueError, OSError, tk.TclError) as exc:
                import sys
                print(f"Memingo window icon: {exc}", file=sys.stderr)
        root.title(str(title))
        root.geometry(f"{int(width)}x{int(height)}")
        frame = ttk.Frame(root, padding=10)
        frame.pack(fill="both", expand=True)
        def invoke_event(callback, arguments=()):
            # Bytecode callbacks run with a fresh instruction budget each
            # time through the native event loop, not a lifetime-wide limit.
            vm = getattr(callback, "vm", None)
            if vm is not None:
                previous = vm.steps
                vm.steps = 0
                try:
                    return invoke(callback, list(arguments))
                finally:
                    vm.steps = previous
            return invoke(callback, list(arguments))

        def panel(parent, horizontal=False):
            def add(widget, fill="x", expand=False):
                if horizontal:
                    widget.pack(side="left", fill="both" if expand else "y", expand=expand, padx=3, pady=3)
                else:
                    widget.pack(fill=fill, expand=expand, pady=3)
                return widget

            def label(text):
                w = add(ttk.Label(parent, text=str(text), justify="left"))
                return {"set": lambda value: w.configure(text=str(value))}

            def button(text, callback):
                w = add(ttk.Button(parent, text=str(text), command=lambda: invoke_event(callback)))
                return {"enable": lambda enabled: w.configure(state="normal" if enabled else "disabled")}

            def entry(initial="", width=20):
                v = tk.StringVar(master=root, value=str(initial))
                add(ttk.Entry(parent, textvariable=v, width=int(width)), expand=horizontal)
                return {"get": v.get, "set": lambda value: v.set(str(value))}

            def combo(values, initial="", width=18):
                v = tk.StringVar(master=root, value=str(initial))
                w = add(ttk.Combobox(parent, textvariable=v, values=[str(x) for x in values],
                                     state="readonly", width=int(width)), expand=horizontal)
                return {"get":v.get, "set":lambda value: v.set(str(value)),
                        "values":lambda items: w.configure(values=[str(x) for x in items])}

            def checkbox(text, initial=False):
                v = tk.BooleanVar(master=root, value=bool(initial))
                add(ttk.Checkbutton(parent, text=str(text), variable=v))
                return {"get": v.get, "set": v.set}

            def textbox(initial="", readonly=False, height=8):
                area = ttk.Frame(parent)
                add(area, "both", True)
                w = tk.Text(area, height=int(height), wrap="word")
                scroll = ttk.Scrollbar(area, orient="vertical", command=w.yview)
                w.configure(yscrollcommand=scroll.set)
                w.pack(side="left", fill="both", expand=True)
                scroll.pack(side="right", fill="y")
                def set_text(value):
                    w.configure(state="normal")
                    w.delete("1.0", "end")
                    w.insert("1.0", str(value))
                    if readonly:
                        w.configure(state="disabled")
                set_text(initial)
                return {"get": lambda: w.get("1.0", "end-1c"), "set": set_text}

            def row():
                box = add(ttk.Frame(parent))
                return panel(box, True)

            def group(title):
                box = add(ttk.LabelFrame(parent, text=str(title), padding=7), "both")
                return panel(box)

            def split(orientation="horizontal"):
                pane = add(ttk.Panedwindow(parent, orient=str(orientation)), "both", True)
                left, right = ttk.Frame(pane, padding=4), ttk.Frame(pane, padding=4)
                pane.add(left, weight=1)
                pane.add(right, weight=2)
                return [panel(left), panel(right)]

            def tabs():
                notebook = add(ttk.Notebook(parent), "both", True)
                def tab(title):
                    box = ttk.Frame(notebook, padding=9)
                    notebook.add(box, text=str(title))
                    return panel(box)
                return {"add":tab}

            def table(columns, on_select, widths=None):
                area = add(ttk.Frame(parent), "both", True)
                ids = [str(i) for i in range(len(columns))]
                tree = ttk.Treeview(area, columns=ids, show="headings", selectmode="browse", height=12)
                scroll = ttk.Scrollbar(area, orient="vertical", command=tree.yview)
                tree.configure(yscrollcommand=scroll.set)
                tree.pack(side="left", fill="both", expand=True)
                scroll.pack(side="right", fill="y")
                for i, name in enumerate(columns):
                    tree.heading(ids[i], text=str(name))
                    tree.column(ids[i], width=int(widths[i]) if widths and i < len(widths) else 100,
                                minwidth=55, stretch=True)
                def selected():
                    items = tree.selection()
                    return int(items[0]) if items else -1
                def select(index):
                    item = str(int(index))
                    if tree.exists(item):
                        tree.selection_set(item)
                        tree.focus(item)
                        tree.see(item)
                def update(rows):
                    old = selected()
                    # Stable row IDs keep selection across state refreshes.
                    for i, values in enumerate(rows):
                        item = str(i)
                        if tree.exists(item):
                            tree.item(item, values=values)
                        else:
                            tree.insert("", "end", iid=item, values=values)
                    for item in tree.get_children():
                        if int(item) >= len(rows):
                            tree.delete(item)
                    if 0 <= old < len(rows) and selected() != old:
                        select(old)
                tree.bind("<<TreeviewSelect>>", lambda _: invoke_event(on_select, [selected()]))
                return {"set":update, "selected":selected, "select":select}

            return {"label":label, "button":button, "entry":entry, "combo":combo,
                    "checkbox":checkbox, "textbox":textbox, "row":row, "group":group,
                    "split":split, "tabs":tabs, "table":table}

        def set_icon(path):
            return apply_icon(root, tk, read_icon(package_root, path))
        widgets = panel(frame)
        widgets.update({"set_icon":set_icon, "run":root.mainloop, "close":root.destroy,
                        "title":root.title, "minsize":lambda w,h: root.minsize(int(w),int(h)),
                        "on_close":lambda cb: root.protocol("WM_DELETE_WINDOW", lambda: invoke_event(cb)),
                        "after":lambda ms, cb: root.after(int(ms), lambda: invoke_event(cb))})
        return widgets
    from .terminal import available

    def terminal(options, arguments=None):
        from .terminal import launch
        desktop_id, icon, package_root = app_identity(project_directory)
        if not isinstance(options, dict):
            raise ValueError("terminal options must be a map")
        options = dict(options)
        if "icon" in options:
            icon = read_icon(package_root, options.pop("icon"))
        # Internal bridge fields are always derived from validated project
        # metadata, not passed through from arbitrary Memingo input.
        options["icon_path"] = str(icon.path) if icon else ""
        options["desktop_id"] = desktop_id
        return launch(options, arguments)

    def prompt(title, message, default=""):
        toolkit()
        from tkinter.simpledialog import askstring
        return askstring(str(title), str(message), initialvalue=str(default)) or ""

    return {"window":window, "app_icon":app_icon, "terminal":terminal, "terminal_available":available,
            "prompt":prompt,
            "message":lambda title,text: toolkit()[2].showinfo(str(title),str(text)),
            "confirm":lambda title,text: toolkit()[2].askyesno(str(title),str(text)),
            "open_file":lambda: toolkit()[3].askopenfilename(),
            "save_file":lambda: toolkit()[3].asksaveasfilename()}

