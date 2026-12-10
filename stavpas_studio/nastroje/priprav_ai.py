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
import shutil
import ssl
import stat
import tarfile
import urllib.request
import zipfile

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.name == "nt":
    SERVER_DIR = os.path.join(APP_DIR, "ai", "llama")
else:  # stejné jako ai.SERVER_DIR: ai/llama_mac, ai/llama_linux
    SERVER_DIR = os.path.join(APP_DIR, "ai", "llama_" + ("mac" if sys.platform == "darwin" else "linux"))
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
# „latest“ už není sestavení s programy (jen nightly-tag.txt) – projdou se poslední vydání.
RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=20"


def _ssl_context():
    """Systémové certifikáty, a když žádné nejsou (Python z python.org na Macu bez
    „Install Certificates“), certifikáty z pipu (certifi)."""
    ctx = ssl.create_default_context()
    if ctx.cert_store_stats().get("x509_ca"):
        return ctx
    for mod in ("certifi", "pip._vendor.certifi"):
        try:
            return ssl.create_default_context(cafile=__import__(mod, fromlist=["where"]).where())
        except Exception:
            continue
    return None


SSL = _ssl_context()


def _download(url, dest):
    """Stáhne soubor s průběhem; nejdřív do .part, pak přejmenuje."""
    part = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "stavpas-studio-setup"})
    with urllib.request.urlopen(req, timeout=60, context=SSL) as resp, open(part, "wb") as fh:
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
        return [r"bin-macos-%s\.(zip|tar\.gz)$" % ("arm64" if platform.machine() == "arm64" else "x64")]
    return [r"bin-ubuntu-x64\.(zip|tar\.gz)$"]


def _extract(archive, dest):
    """Rozbalí zip/tar.gz. Symbolické odkazy (knihovny .dylib/.so) nahradí kopiemi,
    protože flashka s FAT/exFAT odkazy neumí."""
    links = []
    if archive.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                if stat.S_ISLNK(info.external_attr >> 16):
                    links.append((info.filename, z.read(info).decode()))
                else:
                    z.extract(info, dest)
    else:
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                if m.issym() or m.islnk():
                    links.append((m.name, m.linkname))
                elif m.isfile() or m.isdir():
                    if hasattr(tarfile, "data_filter"):
                        t.extract(m, dest, filter="data")
                    else:
                        t.extract(m, dest)
    for _ in range(5):  # odkaz může vést na další odkaz
        rest = []
        for name, target in links:
            src = os.path.normpath(os.path.join(dest, os.path.dirname(name), target))
            if os.path.isfile(src):
                os.makedirs(os.path.dirname(os.path.join(dest, name)), exist_ok=True)
                shutil.copyfile(src, os.path.join(dest, name))
            else:
                rest.append((name, target))
        links = rest


def find_asset(releases, patterns):
    """První (nejnovější) vydání, které má balíček pro tento systém."""
    for release in releases:
        for pattern in patterns:
            asset = next((a for a in release.get("assets", []) if re.search(pattern, a["name"])), None)
            if asset:
                return release.get("tag_name"), asset
    return None, None


def get_server():
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    for root, _dirs, files in os.walk(SERVER_DIR):
        if exe in files:
            print("llama-server už je na flashce:", os.path.join(root, exe))
            return
    print("Zjišťuji poslední verzi llama.cpp…")
    req = urllib.request.Request(RELEASES, headers={"User-Agent": "stavpas-studio-setup",
                                                    "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30, context=SSL) as resp:
        releases = json.load(resp)
    tag, asset = find_asset(releases, server_asset_patterns())
    if asset is None:
        raise SystemExit("V posledních verzích llama.cpp (%s) jsem nenašel balíček pro tento systém.\n"
                         "Stáhněte ho ručně z https://github.com/ggml-org/llama.cpp/releases\n"
                         "a rozbalte do %s" % (", ".join(r.get("tag_name", "?") for r in releases[:3]), SERVER_DIR))
    print("Stahuji %s (%s)…" % (asset["name"], tag))
    zpath = os.path.join(TMP_DIR, asset["name"])
    _download(asset["browser_download_url"], zpath)
    os.makedirs(SERVER_DIR, exist_ok=True)
    _extract(zpath, SERVER_DIR)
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
