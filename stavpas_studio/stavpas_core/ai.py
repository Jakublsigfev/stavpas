"""Lokální AI asistent.

Model běží v programu llama.cpp (llama-server.exe), který leží na flashce ve
složce ai\\llama. Model ve formátu GGUF leží ve složce model. Server poslouchá
jen na 127.0.0.1, nic se neposílá na internet a nic se neinstaluje.

Server se spustí až při prvním dotazu (model zabere 1–2 GB RAM) a ukončí se
spolu s aplikací. Na Windows je navíc přiřazen do Job objektu, takže se ukončí
i při pádu aplikace a flashku půjde bezpečně odpojit.
"""

import glob
import html
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from . import portable
from .verify import parse_tests, strip_tests, run_tests, failure_report

log = logging.getLogger("stavpas")

AI_DIR = os.path.join(portable.APP_DIR, "ai")
# Windows: ai/llama, macOS: ai/llama_mac, Linux: ai/llama_linux (na jedné flashce mohou být všechny).
SERVER_DIR = os.path.join(AI_DIR, "llama" if os.name == "nt" else "llama_" + portable.platform_tag())
SERVER_LOG = os.path.join(portable.DIRS["logs"], "llama-server.log")

PROGRAM_PROMPT = (
    "Jsi zkušený programátor v Pythonu 3 a píšeš řešení školních úloh. "
    "Napiš kompletní, správný a spustitelný program.\n"
    "Pravidla:\n"
    "- vstupy načítej funkcí input() s krátkou českou výzvou a převeď je na správný typ (int, float);\n"
    "- výsledky vypisuj funkcí print();\n"
    "- použij jen standardní knihovnu Pythonu;\n"
    "- piš jednoduše a čitelně, jak se to učí ve škole, s krátkými komentáři v češtině;\n"
    "- mysli na okrajové případy (dělení nulou, záporná čísla, nula, prázdný vstup);\n"
    "- odpověz POUZE blokem ```python s celým programem a za ním blokem ```json se 3 testy, bez dalšího textu.\n"
    "Testy mají tvar [{\"vstup\": [\"5\", \"3\"], \"vystup\": \"8\"}]: vstup jsou řádky zadané klávesnicí "
    "(přesně tolik, kolik program načte), vystup je podstatná část výpisu (stačí čísla nebo klíčová slova). "
    "Výsledky v testech si pečlivě spočítej.")

SYSTEM_PROMPT = (
    "Jsi pomocník pro programování v Pythonu ve vývojovém prostředí Stavpas Studio. "
    "Odpovídej česky, stručně a věcně. Kód piš do bloků ```python. "
    "Když si nejsi jistý, řekni to.")

# Bez proxy: požadavky jdou jen na 127.0.0.1 a nesmí odejít přes proxy školy.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def find_server():
    names = ["llama-server.exe", "llama-server"] if os.name == "nt" else ["llama-server", "llama-server.exe"]
    for name in names:
        for path in [os.path.join(SERVER_DIR, name)] + glob.glob(os.path.join(SERVER_DIR, "*", name)):
            if os.path.isfile(path):
                return path
    return None


def list_models(model_dir):
    return sorted(glob.glob(os.path.join(model_dir, "*.gguf")), key=os.path.getsize)


def model_label(path):
    name = os.path.basename(path)
    low = name.lower()
    if "7b" in low:
        kind = "přesný, pomalejší"
    elif "3b" in low:
        kind = "rychlý"
    elif "1.5b" in low:
        kind = "nejrychlejší, méně přesný"
    elif "0.5b" in low:
        kind = "pomocný – zrychluje 7B a 3B"
    else:
        kind = "%.1f GB" % (os.path.getsize(path) / 1e9)
    return "%s  (%s)" % (name, kind)


def find_model(model_dir, preferred=None):
    """Zvolený model, jinak nejpřesnější dostupný (7B > 3B > 1.5B > ostatní)."""
    if preferred:
        path = preferred if os.path.isabs(preferred) else os.path.join(model_dir, preferred)
        if os.path.isfile(path):
            return path
    models = list_models(model_dir)
    for key in ("7b", "3b", "1.5b", "0.5b"):
        for m in models:
            if key in os.path.basename(m).lower():
                return m
    return models[-1] if models else None


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _kill_with_parent(pid):
    """Windows: server se ukončí, i když aplikace spadne (Job objekt KILL_ON_JOB_CLOSE)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXTENDED(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        job = k32.CreateJobObjectW(None, None)
        info = EXTENDED()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        proc = k32.OpenProcess(0x0100 | 0x0001, False, pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        k32.AssignProcessToJobObject(job, proc)
        return job  # handle musí zůstat otevřený po celou dobu běhu aplikace
    except Exception as exc:
        log.debug("Job objekt se nepodařilo vytvořit: %s", exc)
        return None


class AIEngine(QtCore.QObject):
    """Spouští llama-server a posílá mu dotazy (OpenAI-kompatibilní API)."""

    status_changed = Signal(str, str)   # stav, popis
    token = Signal(str)
    reply_finished = Signal(bool, str)  # ok, chybová hláška

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.proc = None
        self.port = None
        self._job = None
        self._cancel = threading.Event()
        self._start_lock = threading.Lock()
        self._busy = False
        self._no_draft = False  # llama-server spekulativní dekódování nezvládl -> bez něj
        self._ready = False     # server odpověděl na /health (model je načtený)
        self.last_speed = None  # tokeny za sekundu poslední odpovědi
        self.last_seconds = None
        self.state = "off"
        self.server_path = find_server()
        self.model_path = find_model(settings.model_dir(), settings.get("ai_model_file"))

    # ---- stav --------------------------------------------------------
    def _set(self, state, text):
        self.state = state
        self.status_changed.emit(state, text)

    def model_name(self):
        return os.path.basename(self.model_path) if self.model_path else "—"

    def check(self):
        """Vrátí chybovou hlášku, pokud něco chybí, jinak None."""
        if not self.model_path:
            return ("Ve složce model není žádný soubor .gguf.\n"
                    "Spusťte nastroje\\priprav_flashku.bat, nebo model zkopírujte ručně do\n%s"
                    % self.settings.model_dir())
        if not self.server_path:
            return ("Chybí program llama-server ve složce\n%s\nSpusťte nastroje\\priprav_flashku.bat." % SERVER_DIR)
        return None

    @property
    def busy(self):
        return self._busy

    # ---- server ------------------------------------------------------
    def draft_model(self):
        """Malý pomocný model pro spekulativní dekódování (zrychlí velký model, výsledek je stejný)."""
        if not self.settings.get("ai_draft", True) or not self.model_path or self._no_draft:
            return None
        main = os.path.basename(self.model_path).lower()
        if "0.5b" in main:
            return None
        for path in list_models(os.path.dirname(self.model_path)):
            name = os.path.basename(path).lower()
            # stejná rodina modelů (sdílený slovník), např. Qwen2.5-Coder 0.5B pro 7B / 3B
            if "0.5b" in name and name.split("-")[0] == main.split("-")[0]:
                return path
        return None

    def command(self):
        logical = os.cpu_count() or 2
        threads = int(self.settings.get("ai_threads", 0)) or max(1, min(8, logical // 2))
        cmd = [self.server_path]
        if self.server_path.endswith(".py"):  # testovací náhrada serveru
            cmd = [sys.executable, self.server_path]
        cmd += ["-m", self.model_path, "--host", "127.0.0.1", "--port", str(self.port),
                "-c", str(self.settings.get("ai_context", 4096)), "-t", str(threads),
                "-tb", str(max(threads, logical))]
        gpu = sys.platform == "darwin"  # Mac: grafika Apple (Metal) sdílí rychlou paměť, výrazně zrychlí
        if gpu:
            cmd += ["-ngl", "99"]
        draft = self.draft_model()
        if draft:
            cmd += ["-md", draft, "--draft-max", "16"] + (["-ngld", "99"] if gpu else [])
        return cmd

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def set_model(self, path):
        if path == self.model_path:
            return
        if self.busy:
            self.cancel()
        self.stop_server()
        self.model_path = path
        self.settings.set("ai_model_file", os.path.basename(path) if path else "")
        self._set("off", "Vypnuto · %s" % self.model_name())

    def preload(self):
        """Načte model na pozadí hned po startu, aby byla první odpověď rychlá."""
        if self.check() or self.running():
            return

        def work():
            try:
                self._start_server()
            except InterruptedError:
                pass
            except Exception as exc:
                self._set("error", (str(exc).splitlines() or ["Chyba"])[0])
                log.error("AI: %s", exc)
        threading.Thread(target=work, name="StavpasAIPreload", daemon=True).start()

    def _start_server(self):
        """Volá se z pracovního vlákna. Vrací True, když server odpovídá."""
        with self._start_lock:
            return self._start_server_locked()

    def _start_server_locked(self):
        if self.running() and self._ready:
            return True
        if not self.running():
            self._spawn_server()
        return self._wait_until_ready()

    def _spawn_server(self):
        problem = self.check()
        if problem:
            raise RuntimeError(problem)
        self._ready = False
        self.port = _free_port()
        self._set("starting", "Načítám model %s…" % self.model_name())
        log.info("Spouštím AI server: %s", " ".join(self.command()))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        logfile = open(SERVER_LOG, "ab")
        try:
            self.proc = subprocess.Popen(self.command(), cwd=portable.DIRS["tmp"], stdout=logfile,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         creationflags=flags)
        finally:
            logfile.close()
        self._job = _kill_with_parent(self.proc.pid)

    def _wait_until_ready(self):
        # Přerušené čekání (Zastavit) nechá server dál načítat model; další dotaz počká tady.
        deadline = time.time() + float(self.settings.get("ai_start_timeout", 180))
        while time.time() < deadline:
            if self._cancel.is_set() and self._busy:
                raise InterruptedError
            if self.proc is None or self.proc.poll() is not None:
                if self.proc is None:
                    raise InterruptedError
                if self.draft_model():
                    log.warning("AI server se s pomocným modelem nespustil, zkouším bez něj")
                    self._no_draft = True
                    self.proc = None
                    return self._start_server_locked()
                raise RuntimeError("AI server skončil při startu (kód %s). Podrobnosti v\n%s"
                                   % (self.proc.returncode, SERVER_LOG))
            try:
                with _OPENER.open("http://127.0.0.1:%d/health" % self.port, timeout=2) as r:
                    if r.status == 200:
                        self._ready = True
                        self._set("ready", "Připraven · %s" % self.model_name())
                        log.info("AI server připraven na portu %d", self.port)
                        return True
            except (urllib.error.URLError, OSError):
                pass  # model se ještě načítá (server vrací 503) nebo ještě neposlouchá
            time.sleep(0.5)
        raise RuntimeError("Model se nenačetl včas. Zkuste menší model nebo zvyšte ai_start_timeout.")

    def stop_server(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            log.info("AI server ukončen")
        self.proc = None
        self._ready = False
        self._set("off", "Vypnuto · %s" % self.model_name())

    # ---- dotazy ------------------------------------------------------
    def ask(self, messages, temperature=None, max_tokens=None, seed=None):
        if self._busy:
            return False
        self._busy = True
        self._cancel.clear()
        params = {"temperature": float(self.settings.get("ai_temperature", 0.3)) if temperature is None
                  else temperature,
                  "max_tokens": int(self.settings.get("ai_max_tokens", 1024)) if max_tokens is None
                  else max_tokens}
        if seed is not None:
            params["seed"] = seed
        threading.Thread(target=self._worker, args=(messages, params), name="StavpasAI", daemon=True).start()
        return True

    def cancel(self):
        self._cancel.set()

    def _worker(self, messages, params):
        ok, error = True, ""
        first = None
        count = 0
        t0 = time.time()
        try:
            self._start_server()
            self._set("busy", "Odpovídám · %s" % self.model_name())
            body = json.dumps(dict(params, messages=messages, stream=True, cache_prompt=True)).encode("utf-8")
            req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % self.port, data=body,
                                         headers={"Content-Type": "application/json"})
            with _OPENER.open(req, timeout=600) as resp:
                for raw in resp:
                    if self._cancel.is_set():
                        break
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        delta = json.loads(data)["choices"][0].get("delta", {}).get("content")
                    except (ValueError, KeyError, IndexError):
                        continue
                    if delta:
                        if first is None:
                            first = time.time()
                        count += 1
                        self.token.emit(delta)
        except InterruptedError:
            pass
        except Exception as exc:
            ok, error = False, str(exc)
            log.error("AI: %s", exc)
        finally:
            self._busy = False
            self.last_seconds = time.time() - t0
            if first is not None and count > 1 and time.time() - first > 0.05:
                self.last_speed = count / (time.time() - first)
            speed = " · %.1f tok/s" % self.last_speed if self.last_speed else ""
            if self.proc is not None and self.proc.poll() is None:
                self._set("ready", "Připraven · %s%s" % (self.model_name(), speed))
            elif not ok:
                self._set("error", (error.splitlines() or ["Chyba"])[0])
            else:
                self._set("off", "Vypnuto · %s" % self.model_name())
            self.reply_finished.emit(ok, error)


# ---------------------------------------------------------------------------
def markdown_to_html(text, t):
    """Jednoduchý převod odpovědi modelu: bloky ``` -> <pre>, **tučně**, `kód`."""
    out = []
    parts = re.split(r"```[ \t]*([\w+-]*)[ \t]*\n?", text)
    # parts: text, jazyk, kód, text, jazyk, kód, …
    for i in range(0, len(parts), 3):
        para = html.escape(parts[i])
        para = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", para)
        para = re.sub(r"`([^`\n]+)`", r"<code style='background:%s'>\1</code>" % t["panel"], para)
        if i + 2 < len(parts):
            para = para.rstrip("\n")
        out.append(para.replace("\n", "<br>"))
        if i + 2 < len(parts):
            code = parts[i + 2].rstrip("\n")
            out.append("<table width='100%%' cellpadding='6' style='margin:4px 0'><tr>"
                       "<td style='background:%s'><pre style='color:%s;margin:0'>%s</pre></td></tr></table>"
                       % (t["ed_side"], t["ed_text"], html.escape(code)))
    return "".join(out)


def same_program(a, b):
    """Stejný program až na komentáře, docstringy a formátování?"""
    import ast

    def norm(code):
        tree = ast.parse(code)
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                    and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                body.pop(0)
        return ast.dump(tree, annotate_fields=False)
    try:
        return norm(a) == norm(b)
    except SyntaxError:
        return False


def last_code_block(text):
    blocks = re.findall(r"```[\w+-]*[ \t]*\n(.*?)```", text, re.S)
    if not blocks:  # odpověď ještě nemusí být uzavřená
        m = re.search(r"```[\w+-]*[ \t]*\n(.*)$", text, re.S)
        blocks = [m.group(1)] if m else []
    return blocks[-1].rstrip("\n") if blocks else None


class AIPane(QtWidgets.QWidget):
    """Panel AI asistent: chat a psaní programu ze zadání / z vývojového diagramu."""

    MAX_HISTORY_CHARS = 9000
    MAX_FIX_ATTEMPTS = 3

    program_ready = Signal(str, str)   # kód, název souboru
    tests_done = Signal(object)        # výsledky testů z pracovního vlákna
    checked = Signal(bool, str)        # kontrola diagramu: beze změn?, název souboru s úpravou

    def __init__(self, engine, editor_stack, interpreter, scheme, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.editor = editor_stack
        self.interp = interpreter
        self.scheme = scheme
        self.diagram_getter = None    # nastaví hlavní okno: vrací popis diagramu pro AI
        self._limit_timer = QtCore.QTimer(self)
        self._limit_timer.setSingleShot(True)
        self._limit_timer.timeout.connect(self._on_time_limit)
        self.messages = []            # chat: (role, text) – posílá se modelu
        self.display = []             # chat: (role, text) – zobrazuje se
        self._answer = ""
        self._mode = "chat"           # "chat" | "program"
        self._prog = None             # rozpracovaný program: zprávy, pokusy, název

        # --- model -----------------------------------------------------------
        self.status = QtWidgets.QLabel()
        self.status.setObjectName("paneHint")
        self.model_combo = QtWidgets.QComboBox()
        self.model_combo.setToolTip("Větší model = přesnější, menší = rychlejší")
        self.model_combo.activated.connect(self._model_chosen)
        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(4, 2, 4, 2)
        top.addWidget(QtWidgets.QLabel("Model:"))
        top.addWidget(self.model_combo, 1)

        # --- záložka Zadání -> program ------------------------------------------
        self.task = QtWidgets.QPlainTextEdit()
        self.task.setPlaceholderText(
            "Sem vložte slovní zadání úlohy, např.:\n"
            "Program načte tři čísla a vypíše největší z nich. Pokud jsou si některá rovna, vypíše i to.")
        self.task.installEventFilter(self)
        self.use_diagram = QtWidgets.QCheckBox("Přidat i vývojový diagram")
        self.use_diagram.setToolTip("Spolu se zadáním pošle AI i diagram z panelu Vývojový diagram")
        self.write_btn = QtWidgets.QPushButton("▶  Napsat program")
        self.write_btn.setToolTip("Ctrl+Enter")
        self.write_btn.setStyleSheet("QPushButton { background: #2E7D46; color: white; font-weight: bold; }"
                                     "QPushButton:hover { background: #379653; }")
        self.write_btn.clicked.connect(self.write_from_task)
        self.prog_stop = QtWidgets.QPushButton("Zastavit")
        self.prog_stop.setEnabled(False)
        self.prog_stop.clicked.connect(self.engine.cancel)
        self.preview = QtWidgets.QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Tady se průběžně objevuje kód, který AI píše. Hotový program se "
                                        "otevře v editoru jako nový soubor.")
        from .editor import monospace_font
        self.preview.setFont(monospace_font(9))
        self.prog_info = QtWidgets.QLabel()
        self.prog_info.setObjectName("paneHint")
        prow = QtWidgets.QHBoxLayout()
        prow.setContentsMargins(4, 2, 4, 2)
        prow.addWidget(self.use_diagram)
        prow.addStretch(1)
        prow.addWidget(self.prog_stop)
        prow.addWidget(self.write_btn)
        prog_page = QtWidgets.QWidget()
        pl = QtWidgets.QVBoxLayout(prog_page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(2)
        pl.addWidget(self.task, 2)
        pl.addLayout(prow)
        pl.addWidget(self.preview, 3)
        pl.addWidget(self.prog_info)

        # --- záložka Chat --------------------------------------------------------
        self.view = QtWidgets.QTextBrowser()
        self.view.setOpenLinks(False)
        self.input = QtWidgets.QPlainTextEdit()
        self.input.setPlaceholderText("Zeptejte se na cokoli k Pythonu… (Ctrl+Enter odešle)")
        self.input.setFixedHeight(60)
        self.input.installEventFilter(self)
        self.attach = QtWidgets.QCheckBox("Přiložit kód z editoru")
        self.attach.setToolTip("Pošle modelu vybraný text, nebo celý aktuální soubor")
        self.attach.setChecked(True)
        self.send_btn = QtWidgets.QPushButton("Odeslat")
        self.send_btn.clicked.connect(self.send)
        self.stop_btn = QtWidgets.QPushButton("Zastavit")
        self.stop_btn.clicked.connect(self.engine.cancel)
        self.stop_btn.setEnabled(False)
        quick = QtWidgets.QHBoxLayout()
        quick.setContentsMargins(4, 2, 4, 2)
        for text, prompt in (("Vysvětli kód", "Vysvětli, co dělá tento kód."),
                             ("Najdi chybu", None),
                             ("Okomentuj", "Doplň do kódu stručné komentáře a docstringy. Vrať celý kód."),
                             ("Vylepši", "Navrhni, jak kód zjednodušit nebo zlepšit. Vrať upravený kód.")):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(lambda _c=False, p=prompt: self.quick(p))
            quick.addWidget(b)
        quick.addStretch(1)
        insert_btn = QtWidgets.QPushButton("Vložit kód do editoru")
        insert_btn.setToolTip("Vloží poslední blok kódu z odpovědi na místo kurzoru v editoru")
        insert_btn.clicked.connect(self.insert_code)
        clear_btn = QtWidgets.QPushButton("Nová konverzace")
        clear_btn.clicked.connect(self.clear)
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(4, 2, 4, 4)
        row.addWidget(self.attach)
        row.addStretch(1)
        row.addWidget(insert_btn)
        row.addWidget(clear_btn)
        row.addWidget(self.stop_btn)
        row.addWidget(self.send_btn)
        chat_page = QtWidgets.QWidget()
        cl = QtWidgets.QVBoxLayout(chat_page)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.view, 1)
        cl.addLayout(quick)
        cl.addWidget(self.input)
        cl.addLayout(row)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(prog_page, "Zadání → program")
        self.tabs.addTab(chat_page, "Chat")

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.status)
        layout.addLayout(top)
        layout.addWidget(self.tabs, 1)

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self.render)

        engine.status_changed.connect(self._on_status)
        engine.token.connect(self._on_token)
        engine.reply_finished.connect(self._on_finished)
        self.tests_done.connect(self._on_tests_done)
        self.set_scheme(scheme)
        self.refresh_models()
        self.render()

    # ---- model -----------------------------------------------------------
    def refresh_models(self):
        self.model_combo.clear()
        for path in list_models(self.engine.settings.model_dir()):
            self.model_combo.addItem(model_label(path), path)
        if self.model_combo.count() == 0:
            self.model_combo.addItem("(žádný model – spusťte nastroje\\priprav_flashku.bat)", None)
        idx = self.model_combo.findData(self.engine.model_path)
        self.model_combo.setCurrentIndex(max(0, idx))
        problem = self.engine.check()
        self._on_status("missing" if problem else self.engine.state,
                        (problem.splitlines()[0] if problem else
                         "Vypnuto · %s (načte se při prvním dotazu)" % self.engine.model_name()))

    def _model_chosen(self, index):
        path = self.model_combo.itemData(index)
        if path:
            self.engine.set_model(path)
            if self.engine.settings.get("ai_preload", True):
                self.engine.preload()

    # ---- klávesy ---------------------------------------------------------
    def eventFilter(self, obj, event):
        if obj in (getattr(self, "input", None), getattr(self, "task", None)) and event.type() == QtCore.QEvent.Type.KeyPress \
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if obj is self.input:
                self.send()
            else:
                self.write_from_task()
            return True
        return super().eventFilter(obj, event)

    def _ready_to_ask(self):
        if self.engine.busy:
            return False
        problem = self.engine.check()
        if problem:
            QtWidgets.QMessageBox.warning(self, "AI model není k dispozici", problem)
            return False
        return True

    # ---- zadání / diagram -> program ----------------------------------------
    def write_from_task(self):
        task = self.task.toPlainText().strip()
        diagram = ""
        if self.use_diagram.isChecked() and self.diagram_getter:
            diagram = self.diagram_getter()
        if not task and not diagram:
            self.prog_info.setText("Napište zadání (nebo zaškrtněte vývojový diagram).")
            return
        self.generate_program(task=task, diagram=diagram, title="zadani.py")

    def generate_program(self, task="", diagram="", draft="", title="program.py", mode="todo"):
        if not self._ready_to_ask():
            return False
        parts = []
        if diagram:
            parts.append("Napiš program v Pythonu přesně podle tohoto vývojového diagramu. Zachovej pořadí "
                         "kroků, podmínky i cykly. Čísla v hranatých závorkách jsou čísla bloků.\n\n" + diagram)
        if task:
            parts.append(("Zadání úlohy:\n" if diagram else "Napiš program v Pythonu podle zadání:\n") + task)
        if draft and mode == "check":
            parts.append("Automatický převod diagramu vytvořil tento program. Pečlivě zkontroluj, že přesně "
                         "odpovídá diagramu (pořadí kroků, podmínky, větve ANO/NE, cykly, vstupy, výstupy) "
                         "a že je správný. Je-li správný, vrať ho beze změny. Najdeš-li chybu, oprav ji. "
                         "Vrať celý program:\n```python\n%s```" % draft)
        elif draft:
            parts.append("Automatický převod diagramu už připravil tento návrh. Řádky s TODO obsahují slovní "
                         "popis z bloků – převeď je na správný kód a zbytek ponech:\n```python\n%s```" % draft)
        messages = [{"role": "system", "content": PROGRAM_PROMPT},
                    {"role": "user", "content": "\n\n".join(parts)}]
        self._mode = "program"
        self._prog = {"messages": messages, "attempt": 0, "title": title, "t0": time.time(),
                      "draft": draft if mode == "check" else "", "mode": mode, "rounds": [], "best": None}
        # Časový limit na celou odpověď (výchozí 4 min): hlídá se i uprostřed psaní.
        self._limit_timer.start(int(self.time_limit() * 1000))
        self._answer = ""
        self.preview.clear()
        self.tabs.setCurrentIndex(0)
        self.write_btn.setEnabled(False)
        self.prog_stop.setEnabled(True)
        self.prog_info.setText("Píšu program…" if self.engine.running() else
                               "Načítám model a píšu program… (první načtení z flashky chvíli trvá)")
        self._ask_program(messages)
        return True

    def time_limit(self):
        return float(self.engine.settings.get("ai_time_limit", 240))

    def _elapsed(self):
        return time.time() - self._prog["t0"]

    def _time_for_retry(self):
        """Stihne se další oprava? Odhad = nejdelší dosavadní kolo (oprava má delší zadání) + 15 %."""
        rounds = self._prog["rounds"]
        estimate = 1.15 * max(rounds) if rounds else 0
        return self._elapsed() + estimate <= self.time_limit()

    def _on_time_limit(self):
        if self._mode == "program" and self._prog and self.engine.busy:
            self._prog["timed_out"] = True
            self.engine.cancel()

    def _keep_best(self, code, results):
        """Zapamatuje si verzi, která zatím prošla nejvíc testy."""
        passed = sum(r["stav"] == "ok" for r in results)
        best = self._prog["best"]
        if best is None or passed >= best[2]:
            self._prog["best"] = (code, results, passed)

    def _finish_best(self, reason):
        prog = self._prog
        best = prog["best"]
        code, results, passed = best
        fixed = " · opraveno %d×" % prog["attempt"] if prog["attempt"] else ""
        if passed == len(results):
            msg = "✔ Hotovo za %.0f s%s · testy %d/%d prošly%s." % (
                self._elapsed(), self._speed(), passed, len(results), fixed)
        else:
            msg = ("Pozor: %s. Použita nejlepší verze – testy %d/%d prošly%s – zkontrolujte program:\n%s"
                   % (reason, passed, len(results), fixed, failure_report(results)))
        self._finish(code, msg, results)

    def _ask_program(self, messages):
        self._prog["round_t0"] = time.time()
        self._answer = ""
        self.preview.clear()
        self.write_btn.setEnabled(False)
        self.prog_stop.setEnabled(True)
        # teplota 0 a pevný seed: stejné zadání dá stejný (nejpravděpodobnější) program
        self.engine.ask(messages, temperature=0.0, seed=42,
                        max_tokens=int(self.engine.settings.get("ai_max_tokens", 2048)))

    def _retry(self, info, request):
        prog = self._prog
        prog["attempt"] += 1
        prog["messages"] += [{"role": "assistant", "content": self._answer},
                             {"role": "user", "content": request}]
        self.prog_info.setText("%s (oprava %d/%d)…" % (info, prog["attempt"], self.MAX_FIX_ATTEMPTS))
        self._ask_program(prog["messages"])

    def _program_finished(self, ok, error):
        prog = self._prog
        self.write_btn.setEnabled(True)
        self.prog_stop.setEnabled(False)
        prog["rounds"].append(time.time() - prog.get("round_t0", prog["t0"]))
        if prog.get("timed_out"):
            limit = "vypršel časový limit %.0f min" % (self.time_limit() / 60)
            if prog["best"]:
                self._finish_best(limit)
                return
            # první verze se nedopsala celá: použije se, jen když je blok kódu uzavřený
            done = re.findall(r"```python[ \t]*\n(.*?)```", self._answer, re.S)
            if done:
                self._finish(done[-1], "Pozor: %s – program se dopsal, ale už se nestihl otestovat. "
                                       "Zkontrolujte ho, příště zvolte rychlejší model." % limit)
            else:
                self._limit_timer.stop()
                self._mode = "chat"
                self.prog_info.setText("Program se do %s nestihl dopsat – zvolte rychlejší model (3B nebo 7B)."
                                       % limit.replace("vypršel časový limit ", ""))
            return
        if not ok or not self._answer.strip():
            self._limit_timer.stop()
            self.prog_info.setText("Program se nepodařilo napsat: %s" % (error or "odpověď přerušena"))
            self._mode = "chat"
            return
        code = last_code_block(strip_tests(self._answer)) or strip_tests(self._answer).strip()
        prog["code"] = code
        prog["tests"] = parse_tests(self._answer) or prog.get("tests", [])
        try:
            compile(code, prog["title"], "exec")
        except SyntaxError as exc:
            if prog["best"] and not self._time_for_retry():
                self._finish_best("oprava by se nestihla do časového limitu")
                return
            if prog["attempt"] < self.MAX_FIX_ATTEMPTS and self._time_for_retry():
                self._retry("Opravuji syntaktickou chybu",
                            "Kód obsahuje syntaktickou chybu: %s (řádek %s). Oprav ji a vrať celý opravený "
                            "program v bloku ```python a testy v bloku ```json." % (exc.msg, exc.lineno))
                return
            self._finish(code, "Pozor: kód stále obsahuje syntaktickou chybu (%s), zkontrolujte ho." % exc.msg)
            return
        if prog["mode"] == "check" and prog["draft"]:
            self._finish_check(code)
            return
        if prog["tests"] and self.engine.settings.get("ai_tests", True):
            self.prog_info.setText("Spouštím %d testů…" % len(prog["tests"]))
            self.write_btn.setEnabled(False)
            threading.Thread(target=lambda: self.tests_done.emit(run_tests(code, prog["tests"])),
                             name="StavpasTesty", daemon=True).start()
            return
        fixed = " · opraveno %d×" % prog["attempt"] if prog["attempt"] else ""
        self._finish(code, "Hotovo za %.0f s%s · syntaxe v pořádku%s (AI nedodala testy)."
                     % (time.time() - prog["t0"], self._speed(), fixed))

    def _on_tests_done(self, results):
        prog = self._prog
        self.write_btn.setEnabled(True)
        passed = sum(r["stav"] == "ok" for r in results)
        prog["results"] = results
        self._keep_best(prog["code"], results)
        if passed < len(results) and prog["attempt"] < self.MAX_FIX_ATTEMPTS and not self._time_for_retry():
            self._finish_best("další oprava by se nestihla do časového limitu %.0f min" % (self.time_limit() / 60))
            return
        if passed < len(results) and prog["attempt"] < self.MAX_FIX_ATTEMPTS:
            self._retry("Testy %d/%d prošly, opravuji" % (passed, len(results)),
                        "Program jsem spustil s tvými testy a tyto neprošly:\n%s\n\nNajdi příčinu. Je-li chyba "
                        "v programu, oprav ho. Je-li chybný test (špatně spočítaný výsledek nebo počet vstupů), oprav "
                        "test. Vrať celý program v bloku ```python a testy v bloku ```json."
                        % failure_report(results))
            return
        fixed = " · opraveno %d×" % prog["attempt"] if prog["attempt"] else ""
        if passed == len(results):
            msg = "✔ Hotovo za %.0f s%s · testy %d/%d prošly%s. Program je v editoru – spusťte ho F5." % (
                time.time() - prog["t0"], self._speed(), passed, len(results), fixed)
        elif prog["best"] and prog["best"][2] > passed:
            self._finish_best("ani po opravách neprošly všechny testy")
            return
        else:
            msg = ("Pozor: testy %d/%d prošly%s – zkontrolujte program:\n%s"
                   % (passed, len(results), fixed, failure_report(results)))
        self._finish(prog["code"], msg, results)

    def _finish(self, code, message, results=None):
        prog = self._prog
        self._limit_timer.stop()
        self._mode = "chat"
        self.prog_info.setText(message)
        if results:
            lines = ["", "# --- Ověřeno testy (Stavpas Studio) ---"]
            for r in results:
                mark = "OK " if r["stav"] == "ok" else "!! "
                lines.append("# %svstup: %s  ->  očekáváno: %s" % (mark, ", ".join(r["vstup"]) or "-", r["ocekavano"]))
            code = code.rstrip() + "\n" + "\n".join(lines)
        self.program_ready.emit(code.rstrip() + "\n", prog["title"])

    def _finish_check(self, code):
        prog = self._prog
        self._limit_timer.stop()
        self._mode = "chat"
        took = "%.0f s%s" % (time.time() - prog["t0"], self._speed())
        if same_program(code, prog["draft"]):
            self.prog_info.setText("AI diagram zkontrolovala: kód odpovídá diagramu, beze změn (%s)." % took)
            self.checked.emit(True, "")
            return
        self.prog_info.setText("AI navrhla úpravu – otevřena vedle jako %s. Porovnejte s verzí z diagramu (%s)."
                               % (prog["title"], took))
        self.checked.emit(False, prog["title"])
        self.program_ready.emit(code.rstrip() + "\n", prog["title"])

    def _speed(self):
        return " · %.1f tok/s" % self.engine.last_speed if self.engine.last_speed else ""

    # ---- chat ------------------------------------------------------------
    def _editor_context(self):
        ed = self.editor.current()
        if ed is None:
            return ""
        c = ed.textCursor()
        if c.hasSelection():
            code, what = c.selection().toPlainText(), "Vybraný kód"
        else:
            code, what = ed.toPlainText(), "Kód ze souboru %s" % ed.display_name()
        if len(code) > 6000:
            code = code[:6000] + "\n# … (zkráceno)"
        return "%s:\n```python\n%s\n```" % (what, code) if code.strip() else ""

    def quick(self, prompt):
        if prompt is None:
            err = getattr(self.interp, "last_error", "") or ""
            prompt = "Najdi v kódu chybu a navrhni opravu."
            if err:
                prompt += "\nPoslední chyba z konzole:\n```\n%s\n```" % err[-2500:]
        self.send(prompt, force_context=True)

    def send(self, text=None, force_context=False):
        if not self._ready_to_ask():
            return
        question = text if isinstance(text, str) else self.input.toPlainText().strip()
        if not question:
            return
        if not isinstance(text, str):
            self.input.clear()
        context = self._editor_context() if (self.attach.isChecked() or force_context) else ""
        full = question + ("\n\n" + context if context else "")
        self.messages.append(("user", full))
        self.display.append(("user", question + ("\n\n(přiložen kód z editoru)" if context else "")))
        self._answer = ""
        self._mode = "chat"
        self.display.append(("assistant", ""))
        self.tabs.setCurrentIndex(1)
        self.send_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.engine.ask(self._payload())
        self.timer.start()
        self.render()

    def _payload(self):
        """Systémová zpráva + co nejvíc posledních zpráv, aby se vešly do kontextu modelu."""
        msgs, total = [], 0
        for role, text in reversed(self.messages):
            if total + len(text) > self.MAX_HISTORY_CHARS and msgs:
                break
            msgs.insert(0, {"role": role, "content": text[-self.MAX_HISTORY_CHARS:]})
            total += len(text)
        return [{"role": "system", "content": SYSTEM_PROMPT}] + msgs

    # ---- odpověď -----------------------------------------------------------
    def _on_token(self, text):
        self._answer += text
        if self._mode == "program":
            c = self.preview.textCursor()
            c.movePosition(QtGui.QTextCursor.MoveOperation.End)
            c.insertText(text)
            self.preview.setTextCursor(c)
            self.preview.ensureCursorVisible()
        elif self.display and self.display[-1][0] == "assistant":
            self.display[-1] = ("assistant", self._answer)

    def _on_finished(self, ok, error):
        if self._mode == "program":
            self._program_finished(ok, error)
            return
        self.timer.stop()
        if self._answer:
            self.messages.append(("assistant", self._answer))
        elif self.messages and self.messages[-1][0] == "user":
            self.messages.pop()  # dotaz bez odpovědi se modelu znovu neposílá
        if self.display:
            if not ok:
                self.display[-1] = ("error", error)
            elif not self._answer:
                self.display[-1] = ("error", "(odpověď přerušena)")
        self.send_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.render()

    def _on_status(self, state, text):
        dot = {"ready": "#3DB35A", "busy": "#3B8FD9", "starting": "#E8B339",
               "error": "#E04848", "missing": "#E04848"}.get(state, "#9AA5B1")
        self.status.setText("<span style='color:%s'>●</span> AI: %s" % (dot, html.escape(text)))

    def render(self):
        t = self.scheme
        if not self.display:
            self.view.setHtml(
                "<h3>AI asistent</h3><p>Lokální jazykový model běží přímo z flashky, bez internetu.</p>"
                "<p>Zeptejte se na Python, nebo použijte tlačítka <i>Vysvětli kód</i>, <i>Najdi chybu</i> "
                "(použije i poslední chybu z konzole), <i>Okomentuj</i> a <i>Vylepši</i>.</p>"
                "<p style='color:%s'>Malý model se může mýlit – odpovědi vždy ověřte.</p>" % t["text_dim"])
            return
        parts = []
        for role, text in self.display:
            if role == "user":
                parts.append("<p style='margin:8px 0 2px 0'><b style='color:%s'>Vy:</b><br>%s</p>"
                             % (t["con_prompt_in"], html.escape(text).replace("\n", "<br>")))
            elif role == "assistant":
                body = markdown_to_html(text, t) if text else "<i style='color:%s'>…</i>" % t["text_dim"]
                parts.append("<p style='margin:8px 0 2px 0'><b style='color:%s'>AI:</b></p><div>%s</div>"
                             % (t["accent"], body))
            else:
                parts.append("<p style='color:%s'>%s</p>"
                             % (t["con_err"], html.escape(text).replace("\n", "<br>")))
        bar = self.view.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        old = bar.value()
        self.view.setHtml("".join(parts))
        bar.setValue(bar.maximum() if at_bottom else old)

    def insert_code(self):
        answers = [text for role, text in self.display if role == "assistant" and text]
        code = last_code_block(answers[-1]) if answers else None
        ed = self.editor.current()
        if not code or ed is None:
            QtWidgets.QMessageBox.information(self, "Vložit kód", "V poslední odpovědi není žádný blok kódu.")
            return
        ed.textCursor().insertText(code)
        ed.setFocus()

    def clear(self):
        if self.engine.busy:
            self.engine.cancel()
        self.messages, self.display, self._answer = [], [], ""
        self.render()

    def ask_about_selection(self):
        """Ctrl+Shift+A v editoru."""
        self.tabs.setCurrentIndex(1)
        self.input.setFocus()
        if not self.input.toPlainText().strip():
            self.input.setPlainText("Vysvětli, co dělá tento kód.")

    def set_scheme(self, t):
        self.scheme = t
        style = ("QPlainTextEdit {{ border: 1px solid {border}; border-radius: 4px; margin: 2px 4px; }}"
                 "QPlainTextEdit:focus {{ border-color: {accent}; }}".format(**t))
        for w in (self.input, self.task, self.preview):
            w.setStyleSheet(style)
        self.render()
