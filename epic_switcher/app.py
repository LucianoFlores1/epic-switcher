"""Interfaz tkinter: una sección para Epic Games y otra para Riot Games."""
from __future__ import annotations

import sys
import threading
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, simpledialog
from types import ModuleType

from . import __version__, core, riot

APP_NAME = "Epic Switcher"
BG = "#121214"
CARD = "#1e1e22"
FG = "#f2f2f2"
MUTED = "#9a9aa2"
DISABLED = "#3a3a40"
TAB_IDLE = "#1b1b1f"
FONT = "Segoe UI"


@dataclass(frozen=True)
class Platform:
    key: str
    label: str
    module: ModuleType
    accent: str
    accent_hover: str
    card_active: str
    client: str           # "Epic" / "Riot Client"
    add_text: str
    empty_text: str
    ask_name_on_save: bool

    def subtitle(self, p: core.Profile) -> str:
        return p.email if self.key == "epic" else (p.display_name or "Cuenta de Riot")


EPIC = Platform(
    key="epic", label="Epic Games", module=core,
    accent="#0078f2", accent_hover="#2b8ffb", card_active="#1d2a3a", client="Epic",
    add_text=(
        "Se cerrará Epic Games (la cuenta actual se guarda primero) y se abrirá sin sesión.\n\n"
        "Inicia sesión con la nueva cuenta y después pulsa 'Guardar cuenta actual'.\n"
        "No uses 'Cerrar sesión' dentro de Epic."
    ),
    empty_text="Todavía no hay cuentas de Epic guardadas.\n\nInicia sesión en Epic y pulsa 'Guardar cuenta actual'.",
    ask_name_on_save=False,
)
RIOT = Platform(
    key="riot", label="Riot Games", module=riot,
    accent="#d13639", accent_hover="#e5534f", card_active="#35191b", client="Riot Client",
    add_text=(
        "Se cerrará el Riot Client y sus juegos (la cuenta actual se guarda primero) y se abrirá sin sesión.\n\n"
        "Inicia sesión con la nueva cuenta MARCANDO 'Mantener sesión iniciada' y después pulsa "
        "'Guardar cuenta actual'.\nNo uses 'Cerrar sesión' dentro del Riot Client."
    ),
    empty_text=(
        "Todavía no hay cuentas de Riot guardadas.\n\nInicia sesión en el Riot Client marcando "
        "'Mantener sesión iniciada' y pulsa 'Guardar cuenta actual'."
    ),
    ask_name_on_save=True,
)
PLATFORMS = (EPIC, RIOT)


def _icon_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "icon.ico"


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} v{__version__}")
        self.geometry("460x600")
        self.minsize(400, 460)
        self.configure(bg=BG)
        try:
            self.iconbitmap(default=str(_icon_path()))
        except tk.TclError:
            pass
        self._busy = False
        self._buttons: list[tk.Button] = []
        self.platform = EPIC

        # pestañas
        tabs = tk.Frame(self, bg=BG)
        tabs.pack(fill="x", padx=12, pady=(14, 0))
        self._tabs: dict[str, tk.Label] = {}
        for pf in PLATFORMS:
            t = tk.Label(tabs, text=pf.label, bg=TAB_IDLE, fg=MUTED, font=(FONT, 10, "bold"), pady=8, cursor="hand2")
            t.pack(side="left", expand=True, fill="x", padx=2)
            t.bind("<Button-1>", lambda e, p=pf: self.select(p))
            self._tabs[pf.key] = t

        self.heading = tk.Label(self, bg=BG, fg=FG, font=(FONT, 15, "bold"))
        self.heading.pack(anchor="w", padx=18, pady=(14, 2))
        tk.Label(self, text="Un clic para cambiar de cuenta.", bg=BG, fg=MUTED, font=(FONT, 9)).pack(
            anchor="w", padx=18, pady=(0, 10)
        )
        self.notice = tk.Label(self, bg="#3a2f12", fg="#ffd479", font=(FONT, 9), wraplength=410, justify="left")

        # lista con scroll
        self.wrap = tk.Frame(self, bg=BG)
        self.wrap.pack(fill="both", expand=True, padx=12)
        self.canvas = tk.Canvas(self.wrap, bg=BG, highlightthickness=0)
        self.scroll = tk.Scrollbar(self.wrap, orient="vertical", command=self.canvas.yview)
        self.list_frame = tk.Frame(self.canvas, bg=BG)
        self.list_frame.bind("<Configure>", lambda e: self._update_scroll())
        self._win = self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: (self.canvas.itemconfigure(self._win, width=e.width),
                                                   self._update_scroll()))
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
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

        self.select(EPIC)

    # ------------------------------------------------------------ helpers UI
    def _mk_button(self, parent, text, cmd, primary=True) -> tk.Button:
        bg = self.platform.accent if primary else "#2a2a30"
        hover = self.platform.accent_hover if primary else "#36363d"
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

    def _update_scroll(self) -> None:
        """Muestra la barra solo si la lista no cabe."""
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        needed = self.list_frame.winfo_reqheight() > self.canvas.winfo_height()
        if needed and not self.scroll.winfo_ismapped():
            self.scroll.pack(side="right", fill="y")
        elif not needed and self.scroll.winfo_ismapped():
            self.scroll.pack_forget()
            self.canvas.yview_moveto(0)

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
            messagebox.showerror(APP_NAME, str(err), parent=self)
        else:
            self.set_status(msg)

    # ------------------------------------------------------------ secciones
    def select(self, pf: Platform) -> None:
        if self._busy:
            return
        self.platform = pf
        for key, tab in self._tabs.items():
            on = key == pf.key
            tab.configure(bg=pf.accent if on else TAB_IDLE, fg=FG if on else MUTED)
        self.heading.configure(text=f"Cuentas de {pf.label}")
        self.set_status("")
        self.refresh()

    def _show_notice(self, text: str | None) -> None:
        if text:
            self.notice.configure(text=f"  {text}  ")
            self.notice.pack(fill="x", padx=18, pady=(0, 8), before=self.wrap, ipady=6)
        else:
            self.notice.pack_forget()

    def refresh(self) -> None:
        pf, m = self.platform, self.platform.module
        for child in self.list_frame.winfo_children():
            child.destroy()
        self._buttons = [b for b in self._buttons if b.winfo_exists()]

        profiles = m.list_profiles()
        active_id = m.active_profile_id()
        acc = m.current_account()

        if acc and active_id and not m.profile_is_complete(active_id):
            self._show_notice("La cuenta activa se guardó con una versión anterior. Pulsa 'Guardar cuenta actual'.")
        elif acc and not active_id:
            who = f" ({acc['display_name']})" if acc.get("display_name") else ""
            self._show_notice(f"La sesión activa de {pf.client}{who} no está guardada. Pulsa 'Guardar cuenta actual'.")
        else:
            self._show_notice(None)

        if not profiles:
            tk.Label(
                self.list_frame, bg=BG, fg=MUTED, font=(FONT, 10), justify="center", wraplength=380,
                text=pf.empty_text,
            ).pack(pady=40)
            return
        for p in profiles:
            self._card(p, p.id == active_id)

    def _card(self, p: core.Profile, active: bool) -> None:
        pf, m = self.platform, self.platform.module
        bg = pf.card_active if active else CARD
        card = tk.Frame(self.list_frame, bg=bg, padx=14, pady=10)
        card.pack(fill="x", pady=4, padx=4)

        info = tk.Frame(card, bg=bg)
        info.pack(side="left", fill="x", expand=True)
        top = tk.Frame(info, bg=bg)
        top.pack(anchor="w")
        tk.Label(top, text=p.name, bg=bg, fg=FG, font=(FONT, 11, "bold")).pack(side="left")
        if active:
            tk.Label(top, text=" ACTIVA ", bg=pf.accent, fg=FG, font=(FONT, 7, "bold")).pack(side="left", padx=8)
        tk.Label(info, text=pf.subtitle(p), bg=bg, fg=MUTED, font=(FONT, 9)).pack(anchor="w")
        if not m.profile_is_complete(p.id):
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
    def _confirm_close_games(self) -> bool:
        """Riot: avisa si hay un juego abierto, porque cambiar de cuenta lo cierra."""
        if self.platform is not RIOT:
            return True
        games = riot.running_games()
        if not games:
            return True
        return messagebox.askokcancel(
            "Juego abierto",
            "Para cambiar de cuenta hay que cerrar el juego de Riot que tienes abierto "
            f"({', '.join(sorted(set(games)))}).\n\n¿Cerrarlo y continuar?",
            parent=self,
        )

    def on_switch(self, p: core.Profile) -> None:
        if not self._confirm_close_games():
            return
        m = self.platform.module
        self.run_task(f"Cambiando a {p.name}…", lambda: m.switch_to(p.id), f"Listo: ahora estás en {p.name}.")

    def on_save(self) -> None:
        pf, m = self.platform, self.platform.module
        if not m.current_account():
            extra = " (inicia sesión marcando 'Mantener sesión iniciada')" if pf is RIOT else ""
            messagebox.showinfo(APP_NAME, f"No hay ninguna sesión de {pf.client} activa para guardar{extra}.", parent=self)
            return
        name = None
        if pf.ask_name_on_save and not m.active_profile_id():
            default = f"Cuenta Riot {len(m.list_profiles()) + 1}"
            name = simpledialog.askstring(
                "Guardar cuenta", "Nombre para esta cuenta de Riot:", initialvalue=default, parent=self
            )
            if name is None:
                return
            name = name.strip() or default
        self.run_task("Guardando cuenta…", lambda: m.save_current(name), "Cuenta guardada.")

    def on_add(self) -> None:
        pf, m = self.platform, self.platform.module
        if not self._confirm_close_games():
            return
        if messagebox.askokcancel("Añadir cuenta", pf.add_text, parent=self):
            self.run_task(
                "Preparando…", m.prepare_add_account,
                f"Inicia sesión en {pf.client} y luego pulsa 'Guardar cuenta actual'.",
            )

    def on_rename(self, p: core.Profile) -> None:
        name = simpledialog.askstring("Renombrar", "Nuevo nombre:", initialvalue=p.name, parent=self)
        if name and name.strip():
            self.platform.module.rename_profile(p.id, name)
            self.refresh()

    def on_delete(self, p: core.Profile) -> None:
        if messagebox.askyesno(
            "Eliminar",
            f"¿Eliminar '{p.name}' del switcher?\n(No afecta a tu cuenta de {self.platform.label}.)",
            parent=self,
        ):
            self.platform.module.delete_profile(p.id)
            self.refresh()


def run() -> None:
    if sys.platform == "win32":
        try:  # icono propio en la barra de tareas (y no el de Python)
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EpicSwitcher.App")
        except (AttributeError, OSError):
            pass
    App().mainloop()
