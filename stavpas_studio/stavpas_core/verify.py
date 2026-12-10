"""Ověření vygenerovaného programu testy.

AI k programu napíše několik testů (co se zadá z klávesnice a co má program
vypsat). Program se spustí v samostatném procesu Pythonu s časovým limitem,
pracovní složkou na flashce a bez přístupu k uživatelským balíčkům. Výstup se
porovná s očekáváním: čísla musí v uvedeném pořadí odpovídat (s tolerancí pro
zaokrouhlení), u textu musí výstup obsahovat očekávaná slova.
"""

import json
import os
import re
import subprocess
import sys
import uuid

from . import portable

_NUM = re.compile(r"-?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?")


def parse_tests(text, limit=5):
    """Najde v odpovědi AI blok ```json s testy. Vrací [{"vstup": [...], "vystup": "..."}]."""
    for block in reversed(re.findall(r"```json\s*\n(.*?)```", text, re.S)):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        if isinstance(data, dict):
            data = data.get("testy") or data.get("tests") or [data]
        tests = []
        for t in data if isinstance(data, list) else []:
            if not isinstance(t, dict):
                continue
            inp = t.get("vstup", t.get("input", []))
            out = t.get("vystup", t.get("výstup", t.get("output", "")))
            if isinstance(inp, (str, int, float)):
                inp = str(inp).splitlines() or [str(inp)]
            tests.append({"vstup": [str(x) for x in inp], "vystup": str(out)})
        if tests:
            return tests[:limit]
    return []


def strip_tests(text):
    return re.sub(r"```json\s*\n.*?```", "", text, flags=re.S)


def python_exe():
    """python.exe vedle pythonw.exe (pythonw nemá konzoli, ale pro test potřebujeme stdout)."""
    exe = sys.executable
    base = os.path.basename(exe).lower()
    if base.startswith("pythonw"):
        cand = os.path.join(os.path.dirname(exe), base.replace("pythonw", "python"))
        if os.path.exists(cand):
            return cand
    return exe


def _numbers(text):
    return [float(n.replace(",", ".")) for n in _NUM.findall(text)]


def _close(a, b):
    return abs(a - b) <= max(0.011, 1e-6 * max(abs(a), abs(b)))


def output_matches(expected, actual):
    exp_nums = _numbers(expected)
    if exp_nums:
        got = _numbers(actual)
        i = 0
        for n in got:  # očekávaná čísla musí ve výstupu být ve stejném pořadí (výzvy input() navíc nevadí)
            if i < len(exp_nums) and _close(n, exp_nums[i]):
                i += 1
        return i == len(exp_nums)
    words = [w for w in re.findall(r"\w+", expected.lower()) if len(w) > 1]
    low = actual.lower()
    return all(w in low for w in words)


def run_tests(code, tests, timeout=5.0):
    """Spustí program pro každý test. Vrací seznam výsledků se stavem ok/spatne/chyba/cas."""
    path = os.path.join(portable.DIRS["tmp"], "test_%s.py" % uuid.uuid4().hex[:8])
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(code)
    results = []
    try:
        for t in tests:
            res = {"vstup": t["vstup"], "ocekavano": t["vystup"], "vystup": "", "chyba": ""}
            try:
                p = subprocess.run([python_exe(), "-I", "-X", "utf8", path],
                                   input="".join(x + "\n" for x in t["vstup"]), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=timeout,
                                   cwd=portable.DIRS["tmp"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                res["vystup"] = p.stdout[-2000:]
                if p.returncode != 0:
                    err = p.stderr.strip().splitlines()
                    res["stav"] = "chyba"
                    res["chyba"] = err[-1] if err else "návratový kód %d" % p.returncode
                    if "EOFError" in res["chyba"]:
                        res["chyba"] = "program čekal na další vstup, test jich zadal jen %d" % len(t["vstup"])
                else:
                    res["stav"] = "ok" if output_matches(t["vystup"], p.stdout) else "spatne"
            except subprocess.TimeoutExpired as exc:
                res["stav"] = "cas"
                res["vystup"] = (exc.stdout or "")[-500:] if isinstance(exc.stdout, str) else ""
                res["chyba"] = "program neskončil do %d s (nekonečný cyklus?)" % timeout
            results.append(res)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return results


def failure_report(results):
    """Popis neúspěšných testů pro AI."""
    lines = []
    for r in results:
        if r["stav"] == "ok":
            continue
        inp = ", ".join(r["vstup"]) or "(žádný)"
        if r["stav"] == "spatne":
            lines.append("- vstup %s: očekáváno „%s“, program vypsal „%s“"
                         % (inp, r["ocekavano"], " ".join(r["vystup"].split())[-300:]))
        else:
            lines.append("- vstup %s: %s" % (inp, r["chyba"]))
    return "\n".join(lines)
