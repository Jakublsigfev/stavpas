"""Ověří, že po zapnutí přenosného režimu všechny zápisy míří do složky aplikace.

Spouští se v samostatném procesu, protože portable.setup() mění prostředí.
Spuštění:  python -m pytest tests
"""

import json
import os
import subprocess
import sys

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROBE = r"""
import json, os, sys, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, %r)
from stavpas_core import portable
portable.setup()
import site
out = {
    "app": portable.APP_DIR,
    "tempdir": tempfile.gettempdir(),
    "mkstemp": tempfile.mkstemp()[1],
    "home": os.path.expanduser("~"),
    "env": {k: os.environ.get(k) for k in ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA",
                                           "USERPROFILE", "MPLCONFIGDIR", "IPYTHONDIR")},
    "report_bad": [r[0] for r in portable.portability_report()
                   if not r[2] and r[0] != "Interpret Pythonu"],
    "user_site_on": site.ENABLE_USER_SITE,
    "bytecode": sys.dont_write_bytecode,
}
print(json.dumps(out))
""" % APP_DIR


def _probe():
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    res = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, env=env, check=True)
    return json.loads(res.stdout.strip().splitlines()[-1])


def _inside(path, app):
    return os.path.commonpath([os.path.realpath(app), os.path.realpath(path)]) == os.path.realpath(app)


def test_all_paths_inside_app_dir():
    out = _probe()
    app = out["app"]
    assert _inside(out["tempdir"], app)
    assert _inside(out["mkstemp"], app)
    assert _inside(out["home"], app)
    for key, value in out["env"].items():
        assert value and _inside(value, app), key
    assert out["report_bad"] == []
    assert out["user_site_on"] is False
    assert out["bytecode"] is True


def test_tmp_is_cleaned_on_setup():
    out = _probe()
    leftover = out["mkstemp"]
    assert os.path.exists(leftover)
    _probe()  # nový start uklidí data/tmp
    assert not os.path.exists(leftover)


def test_no_absolute_paths_in_sources():
    """Zdrojáky nesmí obsahovat pevné cesty typu C:\\ nebo /home/."""
    import re
    bad = re.compile(r"[A-Za-z]:\\\\(?:Users|Program|Windows)|/home/|/Users/")
    for root, _dirs, files in os.walk(os.path.join(APP_DIR, "stavpas_core")):
        for name in files:
            if name.endswith(".py"):
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    assert not bad.search(fh.read()), name
