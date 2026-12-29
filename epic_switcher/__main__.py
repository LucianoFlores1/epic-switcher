"""CLI:
  python -m epic_switcher [gui]
  python -m epic_switcher [riot] list
  python -m epic_switcher [riot] save [nombre]
  python -m epic_switcher [riot] switch <nombre|id|email>
  python -m epic_switcher [riot] add
Sin 'riot' se usa Epic Games.
"""
from __future__ import annotations

import sys

from . import core, riot


def _find(m, query: str) -> core.Profile:
    q = query.lower()
    for p in m.list_profiles():
        if q in (p.id.lower(), p.name.lower(), p.email.lower(), p.display_name.lower()):
            return p
    raise core.ProfileNotFound(query)


def main(argv: list[str]) -> int:
    m, label = core, "Epic"
    if argv and argv[0] in ("riot", "epic"):
        if argv[0] == "riot":
            m, label = riot, "Riot"
        argv = argv[1:]
    cmd = argv[0] if argv else "gui"
    try:
        if cmd == "gui":
            from .app import run
            run()
        elif cmd == "list":
            active = m.active_profile_id()
            for p in m.list_profiles():
                print(f"{'*' if p.id == active else ' '} {p.name:<20} {p.email or p.display_name:<32} [{p.id}]")
        elif cmd == "save":
            p = m.save_current(argv[1] if len(argv) > 1 else None)
            print(f"Guardada ({label}): {p.name}")
        elif cmd == "switch" and len(argv) > 1:
            p = m.switch_to(_find(m, argv[1]).id)
            print(f"Cambiado a ({label}): {p.name}")
        elif cmd == "add":
            m.prepare_add_account()
            hint = " riot" if m is riot else ""
            print(f"Inicia sesión con la nueva cuenta y luego ejecuta: python -m epic_switcher{hint} save")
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
