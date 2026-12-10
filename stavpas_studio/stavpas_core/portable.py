"""Přenosný režim (běh z flashky).

Tento modul se musí importovat jako úplně první, ještě před Qt, matplotlib
a dalšími knihovnami. Přesměruje všechny cesty, kam by Python nebo knihovny
mohly zapisovat (TEMP, profil uživatele, AppData, cache), do složky ``data``
vedle aplikace. Na hostitelském PC tak po odpojení flashky nezůstanou žádná
data aplikace.

Pravidla:
* všechny cesty se počítají relativně ke složce aplikace (``APP_DIR``),
* nic se nezapisuje do ``os.path.expanduser("~")`` skutečného uživatele,
  do ``%TEMP%``, ``%APPDATA%`` ani do registru.
"""

import os
import shutil
import site
import sys
import tempfile
import warnings

# Složka aplikace = složka, ve které leží stavpas_studio.py (o úroveň výš než tento soubor).
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(APP_DIR, "data")
def platform_tag():
    """Windows / macOS / Linux – každý systém má na flashce vlastní knihovny a llama.cpp."""
    if os.name == "nt":
        return "win"
    return "mac" if sys.platform == "darwin" else "linux"


# Windows: lib (WinPython má pevnou verzi). macOS/Linux: lib_mac/py3.12 – knihovny
# s binárními částmi patří ke konkrétnímu systému i verzi Pythonu.
LIB_DIR = (os.path.join(APP_DIR, "lib") if os.name == "nt" else
           os.path.join(APP_DIR, "lib_" + platform_tag(), "py%d.%d" % sys.version_info[:2]))
MODEL_DIR = os.path.join(APP_DIR, "model")
DEFAULT_CONFIG_DIR = os.path.join(APP_DIR, "config")

DIRS = {
    "tmp": os.path.join(DATA_DIR, "tmp"),
    "home": os.path.join(DATA_DIR, "home"),
    "roaming": os.path.join(DATA_DIR, "home", "AppData", "Roaming"),
    "local": os.path.join(DATA_DIR, "home", "AppData", "Local"),
    "cache": os.path.join(DATA_DIR, "cache"),
    "config": os.path.join(DATA_DIR, "config"),
    "logs": os.path.join(DATA_DIR, "logs"),
    "projects": os.path.join(DATA_DIR, "projekty"),
    "autosave": os.path.join(DATA_DIR, "rozpracovane"),
}

HISTORY_FILE = os.path.join(DATA_DIR, "historie.py")
SETTINGS_FILE = os.path.join(DIRS["config"], "settings.json")
LOG_FILE = os.path.join(DIRS["logs"], "stavpas_studio.log")

# Uživatelská site-packages skutečného uživatele (spočteno před přesměrováním).
_ORIGINAL_USER_SITE = getattr(site, "USER_SITE", None)

_is_set_up = False


def _env_redirects():
    """Proměnné prostředí, které přesměrují zápisy knihoven na flashku."""
    tmp = DIRS["tmp"]
    home = DIRS["home"]
    cache = DIRS["cache"]
    return {
        # Dočasné soubory
        "TEMP": tmp,
        "TMP": tmp,
        "TMPDIR": tmp,
        # Profil uživatele -> os.path.expanduser("~") míří na flashku
        "HOME": home,
        "USERPROFILE": home,
        "APPDATA": DIRS["roaming"],
        "LOCALAPPDATA": DIRS["local"],
        "XDG_CONFIG_HOME": os.path.join(home, ".config"),
        "XDG_CACHE_HOME": cache,
        "XDG_DATA_HOME": os.path.join(home, ".local", "share"),
        # Knihovny, které si jinak zakládají složky v profilu
        "MPLCONFIGDIR": os.path.join(cache, "matplotlib"),
        "MPLBACKEND": "Agg",
        "IPYTHONDIR": os.path.join(home, ".ipython"),
        "JUPYTER_CONFIG_DIR": os.path.join(home, ".jupyter"),
        "JUPYTER_DATA_DIR": os.path.join(home, ".jupyter", "data"),
        "JUPYTER_RUNTIME_DIR": os.path.join(tmp, "jupyter"),
        "LLAMA_CACHE": os.path.join(cache, "llama"),
        "PIP_NO_CACHE_DIR": "1",
        "PIP_CACHE_DIR": os.path.join(cache, "pip"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def setup():
    """Zapne přenosný režim. Volat jednou, co nejdřív po startu."""
    global _is_set_up
    if _is_set_up:
        return
    sys.dont_write_bytecode = True

    for path in DIRS.values():
        os.makedirs(path, exist_ok=True)

    os.environ.update(_env_redirects())
    tempfile.tempdir = DIRS["tmp"]

    # Nenačítat balíčky z profilu skutečného uživatele.
    site.ENABLE_USER_SITE = False
    if _ORIGINAL_USER_SITE:
        sys.path[:] = [p for p in sys.path
                       if not os.path.normcase(p).startswith(os.path.normcase(_ORIGINAL_USER_SITE))]

    # Knihovny přibalené na flashce (priprav_flashku -> lib, lib_mac/pyX.Y).
    if os.path.isdir(LIB_DIR) and LIB_DIR not in sys.path:
        sys.path.insert(1, LIB_DIR)

    warnings.filterwarnings("ignore", message=".*non-interactive.*")
    clean_tmp()
    _is_set_up = True


def clean_tmp():
    """Vyprázdní dočasnou složku na flashce."""
    tmp = DIRS["tmp"]
    if not os.path.isdir(tmp):
        return
    for name in os.listdir(tmp):
        path = os.path.join(tmp, name)
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                os.remove(path)
        except OSError:
            pass  # soubor drží jiný proces; smaže se při příštím startu


def cleanup():
    """Úklid při ukončení aplikace."""
    clean_tmp()


def is_inside_app(path):
    """True, pokud cesta leží ve složce aplikace (na flashce)."""
    try:
        app = os.path.normcase(os.path.realpath(APP_DIR))
        p = os.path.normcase(os.path.realpath(path))
        return os.path.commonpath([app, p]) == app
    except ValueError:  # jiný disk na Windows
        return False


def drive_description():
    """Popis disku, ze kterého aplikace běží, např. 'E:\\ (vyměnitelný disk)'."""
    drive = os.path.splitdrive(APP_DIR)[0]
    if os.name != "nt" or not drive:
        return APP_DIR
    kinds = {2: "vyměnitelný disk", 3: "pevný disk", 4: "síťový disk",
             5: "CD/DVD", 6: "RAM disk"}
    try:
        import ctypes
        kind = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
        return "%s\\ (%s)" % (drive, kinds.get(kind, "neznámý disk"))
    except Exception:
        return drive + "\\"


def portability_report():
    """Seznam (popis, cesta, je_na_flashce) pro dialog Kontrola přenositelnosti."""
    rows = [("Složka aplikace", APP_DIR, True),
            ("Interpret Pythonu", sys.executable, is_inside_app(sys.executable)),
            ("tempfile.gettempdir()", tempfile.gettempdir(), is_inside_app(tempfile.gettempdir())),
            ('os.path.expanduser("~")', os.path.expanduser("~"),
             is_inside_app(os.path.expanduser("~")))]
    for key, value in _env_redirects().items():
        if os.path.isabs(value):
            current = os.environ.get(key, "")
            rows.append(("%%%s%%" % key, current, is_inside_app(current)))
    rows.append(("Nastavení", SETTINGS_FILE, is_inside_app(SETTINGS_FILE)))
    rows.append(("Log", LOG_FILE, is_inside_app(LOG_FILE)))
    rows.append(("Historie", HISTORY_FILE, is_inside_app(HISTORY_FILE)))
    rows.append(("Rozpracované soubory", DIRS["autosave"], is_inside_app(DIRS["autosave"])))
    rows.append(("Model (GGUF)", MODEL_DIR, is_inside_app(MODEL_DIR)))
    ai_dir = os.path.join(APP_DIR, "ai")
    rows.append(("AI server (llama.cpp)", ai_dir, is_inside_app(ai_dir)))
    return rows


def show_fatal(title, message):
    """Chybové okno i bez Qt (tkinter je součástí každého Pythonu na Windows)."""
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror(title, message)
        root.destroy()
    except Exception:
        if sys.stderr:
            sys.stderr.write("%s\n%s\n" % (title, message))
