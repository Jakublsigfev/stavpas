#!/bin/bash
# Stavpas Studio – spuštění z flashky na macOS (dvojklik). Nic se neinstaluje.
APPDIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APPDIR" || exit 1
. "$APPDIR/nastroje/prostredi.sh"

if [ -z "$PY" ]; then
    echo
    echo "  Python nebyl nalezen."
    echo "  Rozbalte přenosný Python do složky $APPDIR/python_mac"
    echo "  nebo na tomto Macu nainstalujte Python z python.org."
    echo "  Podrobnosti v README.md (Příprava flashky – macOS)."
    echo
    read -r -p "Stiskněte Enter…" _
    exit 1
fi

# Aplikace běží dál i po zavření okna Terminálu.
nohup "$PY" "$APPDIR/stavpas_studio.py" "$@" >"$DATA/logs/start.log" 2>&1 &
echo "Stavpas Studio se spouští… Toto okno můžete zavřít."
