"""Optional native desktop widgets. Import Tk only when requested."""
def namespace(invoke):
    def toolkit():
        try:
            import tkinter as tk
            from tkinter import ttk, messagebox, filedialog
        except ImportError as exc:
            raise ValueError("GUI requires Tkinter (install python3-tk)") from exc
        return tk, ttk, messagebox, filedialog

    def window(title="Memingo", width=640, height=480):
        tk, ttk, _, _ = toolkit()
        root = tk.Tk()
        root.title(str(title))
        root.geometry(f"{int(width)}x{int(height)}")
        frame = ttk.Frame(root, padding=10)
        frame.pack(fill="both", expand=True)
        def add(widget):
            widget.pack(fill="x", pady=3)
            return widget
        def label(text):
            w = add(ttk.Label(frame, text=str(text)))
            return {"set": lambda value: w.configure(text=str(value))}
        def button(text, callback):
            w = add(ttk.Button(frame, text=str(text), command=lambda: invoke(callback, [])))
            return {"enable": lambda enabled: w.configure(state="normal" if enabled else "disabled")}
        def entry(initial=""):
            v = tk.StringVar(master=root, value=str(initial))
            add(ttk.Entry(frame, textvariable=v))
            return {"get": v.get, "set": lambda value: v.set(str(value))}
        def checkbox(text, initial=False):
            v = tk.BooleanVar(master=root, value=bool(initial))
            add(ttk.Checkbutton(frame, text=str(text), variable=v))
            return {"get": v.get, "set": v.set}
        def textbox(initial=""):
            w = tk.Text(frame, height=8)
            w.pack(fill="both", expand=True, pady=3)
            def set_text(value):
                w.delete("1.0", "end")
                w.insert("1.0", str(value))
            set_text(initial)
            return {"get": lambda: w.get("1.0", "end-1c"), "set": set_text}
        return {"label":label, "button":button, "entry":entry, "checkbox":checkbox,
                "textbox":textbox, "run":root.mainloop, "close":root.destroy,
                "title":root.title, "after":lambda ms, cb: root.after(int(ms), lambda: invoke(cb, []))}
    from .terminal import available, launch
    return {"window":window, "terminal":launch, "terminal_available":available,
            "message":lambda title,text: toolkit()[2].showinfo(str(title),str(text)),
            "confirm":lambda title,text: toolkit()[2].askyesno(str(title),str(text)),
            "open_file":lambda: toolkit()[3].askopenfilename(),
            "save_file":lambda: toolkit()[3].asksaveasfilename()}

