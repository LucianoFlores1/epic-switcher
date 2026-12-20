"""CLI: python -m epic_switcher [gui|list|save [nombre]|switch <nombre|id>|add]"""
from __future__ import annotations

import sys

from . import core


def _find(query: str) -> core.Profile:
    q = query.lower()
    for p in core.list_profiles():
        if q in (p.id.lower(), p.name.lower(), p.email.lower(), p.display_name.lower()):
            return p
    raise core.ProfileNotFound(query)


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "gui"
    try:
        if cmd == "gui":
            from .app import run
            run()
        elif cmd == "list":
            active = core.active_profile_id()
            for p in core.list_profiles():
                print(f"{'*' if p.id == active else ' '} {p.name:<20} {p.email:<32} [{p.id}]")
        elif cmd == "save":
            p = core.save_current(argv[1] if len(argv) > 1 else None)
            print(f"Guardada: {p.name} ({p.email})")
        elif cmd == "switch" and len(argv) > 1:
            p = core.switch_to(_find(argv[1]).id)
            print(f"Cambiado a: {p.name}")
        elif cmd == "add":
            core.prepare_add_account()
            print("Inicia sesión con la nueva cuenta y luego ejecuta: python -m epic_switcher save")
        else:
            print(__doc__)
            return 2
    except core.ProfileNotFound as e:
        print(f"No existe el perfil: {e}", file=sys.stderr)
        return 1
    except core.SwitcherError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
