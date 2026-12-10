# Stavpas Studio – společné nastavení prostředí pro macOS (a Linux).
# Načítá se příkazem ". nastroje/prostredi.sh" ze start.command a priprav_flashku.command.
# - přesměruje dočasné soubory, domovskou složku a cache knihoven na flashku
# - najde Python: nejdřív přenosný na flashce (python_mac/bin/python3), pak python3 v počítači
# Vstup: APPDIR = složka aplikace.  Výstup: PY = cesta k Pythonu, LIBDIR = knihovny na flashce.

DATA="$APPDIR/data"
for d in "$DATA" "$DATA/tmp" "$DATA/home" "$DATA/cache" "$DATA/config" "$DATA/logs" \
         "$DATA/projekty" "$DATA/rozpracovane"; do
    mkdir -p "$d" 2>/dev/null
done

export TMPDIR="$DATA/tmp" TEMP="$DATA/tmp" TMP="$DATA/tmp"
export HOME="$DATA/home"
export XDG_CACHE_HOME="$DATA/cache" XDG_CONFIG_HOME="$DATA/config" XDG_DATA_HOME="$DATA/home/.local/share"
export MPLCONFIGDIR="$DATA/cache/matplotlib" MPLBACKEND=Agg
export IPYTHONDIR="$DATA/home/.ipython" JUPYTER_CONFIG_DIR="$DATA/home/.jupyter"
export LLAMA_CACHE="$DATA/cache/llama"
export PIP_NO_CACHE_DIR=1 PIP_CACHE_DIR="$DATA/cache/pip"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
# žádná historie příkazů shellu do domovské složky
unset HISTFILE

case "$(uname -s)" in
    Darwin) TAG=mac ;;
    *) TAG=linux ;;
esac

PY=""
for cand in "$APPDIR/python_$TAG/bin/python3" "$APPDIR/python/bin/python3"; do
    if [ -x "$cand" ]; then PY="$cand"; break; fi
done
if [ -z "$PY" ]; then
    for cand in python3.13 python3.12 python3.11 python3.10 python3; do
        p="$(command -v "$cand" 2>/dev/null)" || continue
        # /usr/bin/python3 na Macu bez vývojářských nástrojů je jen odkaz na jejich instalaci
        if [ "$p" = "/usr/bin/python3" ] && [ "$TAG" = mac ] && ! xcode-select -p >/dev/null 2>&1; then
            continue
        fi
        if "$p" -c "import sys; sys.exit(sys.version_info < (3, 9))" 2>/dev/null; then PY="$p"; break; fi
    done
fi

if [ -n "$PY" ]; then
    LIBDIR="$APPDIR/lib_$TAG/$("$PY" -c 'import sys; print("py%d.%d" % sys.version_info[:2])')"
    export PYTHONPATH="$LIBDIR"
fi
