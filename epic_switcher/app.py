"""Interfaz tkinter de Epic Switcher."""
from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog

from . import __version__, core

BG = "#121214"
CARD = "#1e1e22"
CARD_ACTIVE = "#1d2a3a"
FG = "#f2f2f2"
MUTED = "#9a9aa2"
ACCENT = "#0078f2"
ACCENT_HOVER = "#2b8ffb"
DISABLED = "#3a3a40"
FONT = "Segoe UI"


def _icon_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "icon.ico"


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"Epic Switcher v{__version__}")
        self.geometry("440x560")
        self.minsize(380, 420)
        self.configure(bg=BG)
        try:
            self.iconbitmap(default=str(_icon_path()))
        except tk.TclError:
            pass
        self._busy = False
        self._buttons: list[tk.Button] = []

        tk.Label(self, text="Cuentas de Epic Games", bg=BG, fg=FG, font=(FONT, 15, "bold")).pack(
            anchor="w", padx=18, pady=(16, 2)
        )
        tk.Label(self, text="Un clic para cambiar de cuenta.", bg=BG, fg=MUTED, font=(FONT, 9)).pack(
            anchor="w", padx=18, pady=(0, 10)
        )

        self.notice = tk.Label(self, bg="#3a2f12", fg="#ffd479", font=(FONT, 9), wraplength=390, justify="left")

        # lista con scroll
        wrap = tk.Frame(self, bg=BG)
        wrap.pack(fill="both", expand=True, padx=12)
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        scroll = tk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.list_frame = tk.Frame(self.canvas, bg=BG)
        self.list_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.canvas.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(-e.delta // 120, "units"))

        bottom = tk.Frame(self, bg=BG)
        bottom.pack(fill="x", padx=12, pady=(8, 4))
        self._mk_button(bottom, "Guardar cuenta actual", self.on_save, primary=False).pack(
            side="left", expand=True, fill="x", padx=(0, 4)
        )
        self._mk_button(bottom, "Añadir cuenta", self.on_add, primary=False).pack(
            side="left", expand=True, fill="x", padx=(4, 0)
        )

        self.status = tk.Label(self, text="", bg=BG, fg=MUTED, font=(FONT, 9), anchor="w")
        self.status.pack(fill="x", padx=18, pady=(2, 10))

        self.refresh()

    # ------------------------------------------------------------ helpers UI
    def _mk_button(self, parent, text, cmd, primary=True) -> tk.Button:
        bg = ACCENT if primary else "#2a2a30"
        hover = ACCENT_HOVER if primary else "#36363d"
        b = tk.Button(
            parent, text=text, command=cmd, bg=bg, fg=FG, activebackground=hover, activeforeground=FG,
            relief="flat", bd=0, font=(FONT, 10, "bold" if primary else "normal"), padx=14, pady=7,
            cursor="hand2", disabledforeground="#77777f",
        )
        b._base_bg = bg  # type: ignore[attr-defined]
        b.bind("<Enter>", lambda e: b.configure(bg=hover) if str(b["state"]) == "normal" else None)
        b.bind("<Leave>", lambda e: b.configure(bg=b._base_bg))  # type: ignore[attr-defined]
        self._buttons.append(b)
        return b

    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.configure(cursor="watch" if busy else "")
        for b in self._buttons:
            if b.winfo_exists() and not getattr(b, "_locked", False):
                b.configure(state="disabled" if busy else "normal")

    def run_task(self, label: str, fn, done_msg: str) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.set_status(label)

        def worker():
            try:
                fn()
                self.after(0, lambda: self._finish(done_msg, None))
            except Exception as e:  # noqa: BLE001
                self.after(0, lambda err=e: self._finish(None, err))

        threading.Thread(target=worker, daemon=True).start()

    def _finish(self, msg, err) -> None:
        self._set_busy(False)
        self.refresh()
        if err:
            self.set_status("Error.")
            messagebox.showerror("Epic Switcher", str(err), parent=self)
        else:
            self.set_status(msg)

    # ------------------------------------------------------------ lista
    def refresh(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        self._buttons = [b for b in self._buttons if b.winfo_exists()]

        profiles = core.list_profiles()
        active_id = core.active_profile_id()
        acc = core.current_account()

        if acc and active_id and not core.profile_is_complete(active_id):
            self.notice.configure(
                text="  La cuenta activa se guardó con una versión anterior. "
                "Pulsa 'Guardar cuenta actual' para actualizarla.  "
            )
            self.notice.pack(fill="x", padx=18, pady=(0, 8), before=self.canvas.master, ipady=6)
        elif acc and not active_id:
            self.notice.configure(
                text=f"  La sesión activa ({acc['display_name']}) no está guardada. "
                "Pulsa 'Guardar cuenta actual' para añadirla.  "
            )
            self.notice.pack(fill="x", padx=18, pady=(0, 8), before=self.canvas.master, ipady=6)
        else:
            self.notice.pack_forget()

        if not profiles:
            tk.Label(
                self.list_frame, bg=BG, fg=MUTED, font=(FONT, 10), justify="center", wraplength=360,
                text="Todavía no hay cuentas guardadas.\n\nInicia sesión en Epic y pulsa 'Guardar cuenta actual'.",
            ).pack(pady=40)
            return

        for p in profiles:
            self._card(p, p.id == active_id)

    def _card(self, p: core.Profile, active: bool) -> None:
        bg = CARD_ACTIVE if active else CARD
        card = tk.Frame(self.list_frame, bg=bg, padx=14, pady=10)
        card.pack(fill="x", pady=4, padx=4)

        info = tk.Frame(card, bg=bg)
        info.pack(side="left", fill="x", expand=True)
        top = tk.Frame(info, bg=bg)
        top.pack(anchor="w")
        tk.Label(top, text=p.name, bg=bg, fg=FG, font=(FONT, 11, "bold")).pack(side="left")
        if active:
            tk.Label(top, text=" ACTIVA ", bg=ACCENT, fg=FG, font=(FONT, 7, "bold")).pack(side="left", padx=8)
        tk.Label(info, text=p.email, bg=bg, fg=MUTED, font=(FONT, 9)).pack(anchor="w")
        if not core.profile_is_complete(p.id):
            tk.Label(info, text="Hay que guardarla de nuevo", bg=bg, fg="#ffd479", font=(FONT, 8)).pack(anchor="w")

        menu_btn = tk.Menubutton(card, text="⋯", bg=bg, fg=MUTED, activebackground=bg, activeforeground=FG,
                                 relief="flat", font=(FONT, 12), cursor="hand2")
        menu = tk.Menu(menu_btn, tearoff=False)
        menu.add_command(label="Renombrar", command=lambda: self.on_rename(p))
        menu.add_command(label="Eliminar", command=lambda: self.on_delete(p))
        menu_btn.configure(menu=menu)
        menu_btn.pack(side="right", padx=(6, 0))

        btn = self._mk_button(card, "Activa" if active else "Cambiar", lambda: self.on_switch(p))
        if active:
            btn.configure(state="disabled", bg=DISABLED)
            btn._base_bg = DISABLED  # type: ignore[attr-defined]
            btn._locked = True  # type: ignore[attr-defined]
        elif self._busy:
            btn.configure(state="disabled")
        btn.pack(side="right")

    # ------------------------------------------------------------ acciones
    def on_switch(self, p: core.Profile) -> None:
        self.run_task(f"Cambiando a {p.name}…", lambda: core.switch_to(p.id), f"Listo: ahora estás en {p.name}.")

    def on_save(self) -> None:
        if not core.current_account():
            messagebox.showinfo("Epic Switcher", "No hay ninguna sesión de Epic activa para guardar.", parent=self)
            return
        self.run_task("Guardando cuenta…", core.save_current, "Cuenta guardada.")

    def on_add(self) -> None:
        ok = messagebox.askokcancel(
            "Añadir cuenta",
            "Se cerrará Epic Games (la cuenta actual se guarda primero) y se abrirá sin sesión.\n\n"
            "Inicia sesión con la nueva cuenta en Epic y después pulsa 'Guardar cuenta actual'.\n"
            "No uses 'Cerrar sesión' dentro de Epic.",
            parent=self,
        )
        if ok:
            self.run_task(
                "Preparando…", core.prepare_add_account,
                "Inicia sesión en Epic y luego pulsa 'Guardar cuenta actual'.",
            )

    def on_rename(self, p: core.Profile) -> None:
        name = simpledialog.askstring("Renombrar", "Nuevo nombre:", initialvalue=p.name, parent=self)
        if name and name.strip():
            core.rename_profile(p.id, name)
            self.refresh()

    def on_delete(self, p: core.Profile) -> None:
        if messagebox.askyesno(
            "Eliminar", f"¿Eliminar '{p.name}' del switcher?\n(No afecta a tu cuenta de Epic.)", parent=self
        ):
            core.delete_profile(p.id)
            self.refresh()


def run() -> None:
    if sys.platform == "win32":
        try:  # icono propio en la barra de tareas (y no el de Python)
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EpicSwitcher.App")
        except (AttributeError, OSError):
            pass
    App().mainloop()
