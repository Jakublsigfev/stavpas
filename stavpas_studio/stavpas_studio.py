# -*- coding: utf-8 -*-
"""Stavpas Studio – spuštění.

Spusťte start.bat (doporučeno), nebo tento soubor přímo:  python stavpas_studio.py
Aplikace nic neinstaluje a všechna data ukládá do složky data vedle sebe.
"""

import os
import sys

# Žádné __pycache__ ani jiné zápisy ještě před importem vlastních modulů.
sys.dont_write_bytecode = True
APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from stavpas_core import portable  # noqa: E402  (musí být první)

portable.setup()


def main():
    try:
        from stavpas_core.qt import API  # noqa: F401
    except ImportError:
        portable.show_fatal(
            "Stavpas Studio – chybí knihovna Qt",
            "Nepodařilo se načíst knihovnu PySide6.\n\n"
            "Na počítači, kde připravujete flashku, spusťte jednou soubor\n"
            "nastroje\\priprav_flashku.bat – stáhne PySide6 do složky lib na flashce.\n\n"
            "Používaný Python: %s" % sys.executable)
        return 1
    from stavpas_core.mainwindow import run
    return run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
