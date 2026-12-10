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

log = logging.getLogger("stavpas")

AI_DIR = os.path.join(portable.APP_DIR, "ai")
SERVER_DIR = os.path.join(AI_DIR, "llama")
SERVER_LOG = os.path.join(portable.DIRS["logs"], "llama-server.log")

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


def find_model(model_dir, preferred=None):
    if preferred:
        path = preferred if os.path.isabs(preferred) else os.path.join(model_dir, preferred)
        if os.path.isfile(path):
            return path
    models = sorted(glob.glob(os.path.join(model_dir, "*.gguf")), key=os.path.getsize)
    return models[0] if models else None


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
        self._busy = False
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
    def command(self):
        threads = int(self.settings.get("ai_threads", 0)) or max(1, min(8, (os.cpu_count() or 2) // 2))
        cmd = [self.server_path]
        if self.server_path.endswith(".py"):  # testovací náhrada serveru
            cmd = [sys.executable, self.server_path]
        return cmd + ["-m", self.model_path, "--host", "127.0.0.1", "--port", str(self.port),
                      "-c", str(self.settings.get("ai_context", 4096)), "-t", str(threads)]

    def _start_server(self):
        """Volá se z pracovního vlákna. Vrací True, když server odpovídá."""
        if self.proc and self.proc.poll() is None:
            return True
        problem = self.check()
        if problem:
            raise RuntimeError(problem)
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
        deadline = time.time() + float(self.settings.get("ai_start_timeout", 180))
        while time.time() < deadline:
            if self._cancel.is_set():
                raise InterruptedError
            if self.proc.poll() is not None:
                raise RuntimeError("AI server skončil při startu (kód %s). Podrobnosti v\n%s"
                                   % (self.proc.returncode, SERVER_LOG))
            try:
                with _OPENER.open("http://127.0.0.1:%d/health" % self.port, timeout=2) as r:
                    if r.status == 200:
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
        self._set("off", "Vypnuto · %s" % self.model_name())

    # ---- dotazy ------------------------------------------------------
    def ask(self, messages):
        if self._busy:
            return False
        self._busy = True
        self._cancel.clear()
        threading.Thread(target=self._worker, args=(messages,), name="StavpasAI", daemon=True).start()
        return True

    def cancel(self):
        self._cancel.set()

    def _worker(self, messages):
        ok, error = True, ""
        try:
            self._start_server()
            self._set("busy", "Odpovídám · %s" % self.model_name())
            body = json.dumps({"messages": messages, "stream": True,
                               "temperature": float(self.settings.get("ai_temperature", 0.3)),
                               "max_tokens": int(self.settings.get("ai_max_tokens", 1024))}).encode("utf-8")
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
                        self.token.emit(delta)
        except InterruptedError:
            pass
        except Exception as exc:
            ok, error = False, str(exc)
            log.error("AI: %s", exc)
        finally:
            self._busy = False
            if self.proc is not None and self.proc.poll() is None:
                self._set("ready", "Připraven · %s" % self.model_name())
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


def last_code_block(text):
    blocks = re.findall(r"```[\w+-]*[ \t]*\n(.*?)```", text, re.S)
    if not blocks:  # odpověď ještě nemusí být uzavřená
        m = re.search(r"```[\w+-]*[ \t]*\n(.*)$", text, re.S)
        blocks = [m.group(1)] if m else []
    return blocks[-1].rstrip("\n") if blocks else None


class AIPane(QtWidgets.QWidget):
    """Panel AI asistent: konverzace s lokálním modelem."""

    MAX_HISTORY_CHARS = 9000

    def __init__(self, engine, editor_stack, interpreter, scheme, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.editor = editor_stack
        self.interp = interpreter
        self.scheme = scheme
        self.messages = []          # (role, text) – co se posílá modelu
        self.display = []           # (role, text) – co se zobrazuje
        self._answer = ""

        self.status = QtWidgets.QLabel()
        self.status.setObjectName("paneHint")
        self.view = QtWidgets.QTextBrowser()
        self.view.setOpenLinks(False)

        self.input = QtWidgets.QPlainTextEdit()
        self.input.setPlaceholderText("Zeptejte se na cokoli k Pythonu… (Ctrl+Enter odešle)")
        self.input.setFixedHeight(64)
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

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.status)
        layout.addWidget(self.view, 1)
        layout.addLayout(quick)
        layout.addWidget(self.input)
        layout.addLayout(row)

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self.render)

        engine.status_changed.connect(self._on_status)
        engine.token.connect(self._on_token)
        engine.reply_finished.connect(self._on_finished)
        self.set_scheme(scheme)
        problem = engine.check()
        self._on_status("missing" if problem else "off",
                        "Model nenalezen – viz README" if problem else "Vypnuto · %s (spustí se při prvním dotazu)"
                        % engine.model_name())
        self.render()

    # ---- vstup ---------------------------------------------------------
    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QtCore.QEvent.Type.KeyPress \
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.send()
            return True
        return super().eventFilter(obj, event)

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
        if self.engine.busy:
            return
        problem = self.engine.check()
        if problem:
            QtWidgets.QMessageBox.warning(self, "AI model není k dispozici", problem)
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
        self.display.append(("assistant", ""))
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

    # ---- odpověď -------------------------------------------------------
    def _on_token(self, text):
        self._answer += text
        if self.display and self.display[-1][0] == "assistant":
            self.display[-1] = ("assistant", self._answer)

    def _on_finished(self, ok, error):
        self.timer.stop()
        if self._answer:
            self.messages.append(("assistant", self._answer))
        elif self.messages and self.messages[-1][0] == "user":
            self.messages.pop()  # dotaz bez odpovědi se modelu znovu neposílá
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
        self.input.setFocus()
        if not self.input.toPlainText().strip():
            self.input.setPlainText("Vysvětli, co dělá tento kód.")

    def set_scheme(self, t):
        self.scheme = t
        self.input.setStyleSheet("QPlainTextEdit {{ border: 1px solid {border}; border-radius: 4px; margin: 2px 4px; }}"
                                 "QPlainTextEdit:focus {{ border-color: {accent}; }}".format(**t))
        self.render()
