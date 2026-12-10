# -*- coding: utf-8 -*-
"""Stáhne lokální AI na flashku: program llama.cpp (llama-server) a model GGUF.

Spouští se z priprav_flashku.bat na PC s internetem. Používá jen standardní
knihovnu Pythonu. Vše se ukládá do složek ai\\llama a model vedle aplikace.

    python priprav_ai.py              # 7B přesný (~4,7 GB) + 3B rychlý (~2 GB) + 0.5B pomocný (~0,5 GB)
    python priprav_ai.py --rychly     # jen 3B + pomocný
    python priprav_ai.py --maly       # jen 1.5B (~1 GB) pro slabé PC s 8 GB RAM
    python priprav_ai.py --jen-server # jen llama-server, model zkopírujete ručně
"""

import json
import os
import platform
import re
import sys
import urllib.request
import zipfile

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_DIR = os.path.join(APP_DIR, "ai", "llama")
MODEL_DIR = os.path.join(APP_DIR, "model")
TMP_DIR = os.path.join(APP_DIR, "data", "tmp")

HF = "https://huggingface.co/"
# Pro každý model víc zdrojů – použije se první, který funguje.
MODELS = {
    "presny": ("qwen2.5-coder-7b-instruct-q4_k_m.gguf", [
        HF + "bartowski/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf",
        HF + "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf"]),
    "rychly": ("qwen2.5-coder-3b-instruct-q4_k_m.gguf", [
        HF + "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF/resolve/main/qwen2.5-coder-3b-instruct-q4_k_m.gguf",
        HF + "bartowski/Qwen2.5-Coder-3B-Instruct-GGUF/resolve/main/Qwen2.5-Coder-3B-Instruct-Q4_K_M.gguf"]),
    # pomocný model pro spekulativní dekódování – zrychlí 7B/3B, výsledek se nemění
    "pomocny": ("qwen2.5-coder-0.5b-instruct-q8_0.gguf", [
        HF + "Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-0.5b-instruct-q8_0.gguf",
        HF + "bartowski/Qwen2.5-Coder-0.5B-Instruct-GGUF/resolve/main/Qwen2.5-Coder-0.5B-Instruct-Q8_0.gguf"]),
    "maly": ("qwen2.5-coder-1.5b-instruct-q4_k_m.gguf", [
        HF + "Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
        HF + "bartowski/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/main/Qwen2.5-Coder-1.5B-Instruct-Q4_K_M.gguf"]),
}
RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"


def _download(url, dest):
    """Stáhne soubor s průběhem; nejdřív do .part, pak přejmenuje."""
    part = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "stavpas-studio-setup"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(part, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if total:
                sys.stdout.write("\r  %5.1f %%  (%d / %d MB)" % (100 * done / total, done >> 20, total >> 20))
                sys.stdout.flush()
    os.replace(part, dest)
    print()


def server_asset_patterns():
    if os.name == "nt":
        arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
        return [r"bin-win-cpu-%s\.zip$" % arch, r"bin-win-avx2-%s\.zip$" % arch]
    if sys.platform == "darwin":
        return [r"bin-macos-%s\.zip$" % ("arm64" if platform.machine() == "arm64" else "x64")]
    return [r"bin-ubuntu-x64\.zip$"]


def get_server():
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    for root, _dirs, files in os.walk(SERVER_DIR):
        if exe in files:
            print("llama-server už je na flashce:", os.path.join(root, exe))
            return
    print("Zjišťuji poslední verzi llama.cpp…")
    req = urllib.request.Request(RELEASES, headers={"User-Agent": "stavpas-studio-setup",
                                                    "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        release = json.load(resp)
    assets = release.get("assets", [])
    asset = None
    for pattern in server_asset_patterns():
        asset = next((a for a in assets if re.search(pattern, a["name"])), None)
        if asset:
            break
    if asset is None:
        raise SystemExit("V poslední verzi llama.cpp (%s) jsem nenašel balíček pro tento systém.\n"
                         "Stáhněte ho ručně z https://github.com/ggml-org/llama.cpp/releases\n"
                         "a rozbalte do %s" % (release.get("tag_name"), SERVER_DIR))
    print("Stahuji %s (%s)…" % (asset["name"], release.get("tag_name")))
    zpath = os.path.join(TMP_DIR, asset["name"])
    _download(asset["browser_download_url"], zpath)
    os.makedirs(SERVER_DIR, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(SERVER_DIR)
    os.remove(zpath)
    if os.name != "nt":
        for root, _dirs, files in os.walk(SERVER_DIR):
            for name in files:
                if name.startswith("llama-") or name.endswith((".so", ".dylib")):
                    os.chmod(os.path.join(root, name), 0o755)
    print("llama-server rozbalen do", SERVER_DIR)


def get_model(size):
    os.makedirs(MODEL_DIR, exist_ok=True)
    name, urls = MODELS[size]
    dest = os.path.join(MODEL_DIR, name)
    if os.path.exists(dest):
        print("Model už je na flashce:", name)
        return
    for url in urls:
        print("Stahuji model %s…" % name)
        try:
            _download(url, dest)
            print("Model uložen do", dest)
            return
        except Exception as exc:  # zkusí další zdroj
            print("  nepodařilo se (%s), zkouším jiný zdroj…" % exc)
            if os.path.exists(dest + ".part"):
                os.remove(dest + ".part")
    raise SystemExit("Model %s se nepodařilo stáhnout. Zkopírujte soubor .gguf ručně do %s" % (name, MODEL_DIR))


def main(argv):
    os.makedirs(TMP_DIR, exist_ok=True)
    get_server()
    if "--jen-server" not in argv:
        if "--maly" in argv:
            sizes = ["maly"]
        elif "--rychly" in argv:
            sizes = ["rychly", "pomocny"]
        else:
            sizes = ["rychly", "presny", "pomocny"]
        for size in sizes:
            get_model(size)
    print("\nAI je připravená. Model se spustí při prvním dotazu v panelu AI asistent.")


if __name__ == "__main__":
    main(sys.argv[1:])
