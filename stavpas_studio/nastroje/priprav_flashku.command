#!/bin/bash
# Jednorázová příprava flashky na macOS (spouštějte na Macu s internetem).
# Knihovny se stáhnou do lib_mac/pyX.Y NA FLASHCE, na Mac se nic neinstaluje.
APPDIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APPDIR" || exit 1
PC_TMP="${TMPDIR:-/tmp}"   # dočasná složka Macu, na kterém se flashka připravuje (ne cílového PC)
. "$APPDIR/nastroje/prostredi.sh"

konec() { echo; read -r -p "Stiskněte Enter…" _; exit "$1"; }

if [ -z "$PY" ]; then
    echo "Python nebyl nalezen."
    echo "Nainstalujte Python z https://www.python.org/downloads/macos/"
    echo "nebo rozbalte přenosný Python (python-build-standalone, install_only) do $APPDIR/python_mac"
    konec 1
fi
echo "Python: $PY"
echo "Knihovny se uloží do: $LIBDIR"
echo
# macOS na flashce exFAT/FAT ke každému souboru přidá skrytý „._soubor“ a pip --target se pak
# při přesouvání splete. Proto pip instaluje do dočasné složky tohoto Macu a výsledek se
# zkopíruje na flashku bez rozšířených atributů (žádné ._ soubory). Dočasná složka se smaže.
WORK="$(mktemp -d "$PC_TMP/stavpas.XXXXXX")" || konec 1
TMPDIR="$WORK" "$PY" -m pip install --no-cache-dir --disable-pip-version-check --upgrade \
    --target "$WORK/lib" -r "$APPDIR/requirements.txt" \
    && mkdir -p "$LIBDIR" && ditto --norsrc --noextattr --noqtn "$WORK/lib" "$LIBDIR"
OK=$?
rm -rf "$WORK"
[ $OK -eq 0 ] || { echo "Příprava selhala – viz výpis výše."; konec 1; }
echo
echo "Lokální AI: stahuji llama-server (verze pro Mac, využije grafiku Apple) a modely…"
echo "Výchozí: 7B (přesný) + 3B (rychlý) + 0.5B (pomocný), asi 7,5 GB. Jen 3B: --rychly"
"$PY" "$APPDIR/nastroje/priprav_ai.py" "$@" || { echo "Příprava selhala – viz výpis výše."; konec 1; }
find "$APPDIR" -name '._*' -type f -delete 2>/dev/null   # skryté soubory macOS z flashky
echo
echo "Hotovo. Aplikaci spusťte souborem start.command."
konec 0
