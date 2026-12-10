"""Konzole Pythonu ve stylu IPythonu (In [1]: / Out[1]:).

Kód běží v samostatném vlákně, takže okno nezamrzne. Výstup se sbírá do
vyrovnávací paměti a do okna se přenáší časovačem. Jmenný prostor konzole
sdílí Průzkumník proměnných.
"""

import ast
import builtins
import codeop
import ctypes
import os
import pprint
import queue
import sys
import threading
import traceback

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from .editor import monospace_font

_CANCEL = object()


class _Stream:
    """Náhrada sys.stdout / sys.stderr, která posílá text do konzole."""

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, sink, kind):
        self._sink = sink
        self._kind = kind

    def write(self, text):
        if text:
            self._sink(str(text), self._kind)
        return len(text) if text else 0

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        pass

    def isatty(self):
        return False

    def fileno(self):
        raise OSError("konzole Stavpas Studio nemá popisovač souboru")

    def readable(self):
        return False

    def writable(self):
        return True


class Interpreter(QtCore.QObject):
    started = Signal()
    finished = Signal(bool)
    input_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._buffer = []
        self._thread = None
        self._input_queue = queue.Queue()
        self.counter = 1
        self._running_counter = 1
        self.last_error = ""  # poslední traceback (pro AI: Najdi chybu)
        self.namespace = {}
        self.reset_namespace()
        # Výstup celé aplikace (i z vláken uživatelského kódu) jde do konzole.
        sys.stdout = _Stream(self.write, "out")
        sys.stderr = _Stream(self.write, "err")
        sys.displayhook = self._displayhook
        builtins.input = self._input

    # ---- výstup -------------------------------------------------------
    def write(self, text, kind="out"):
        with self._lock:
            if self._buffer and self._buffer[-1][1] == kind:
                self._buffer[-1][0] += text
            else:
                self._buffer.append([text, kind])
            total = sum(len(t) for t, _ in self._buffer)
            if total > 400_000:  # ochrana před nekonečným výpisem
                self._buffer = [["…\n", "info"], [self._buffer[-1][0][-200_000:], self._buffer[-1][1]]]

    def take_output(self):
        with self._lock:
            out, self._buffer = self._buffer, []
        return out

    def _displayhook(self, value):
        if value is None:
            return
        self.namespace["_"] = value
        try:
            text = pprint.pformat(value, width=100)
        except Exception as exc:  # repr uživatelského objektu může selhat
            text = "<chyba repr: %s>" % exc
        self.write("Out[%d]: " % self._running_counter, "prompt_out")
        self.write(text + "\n", "out")

    def _input(self, prompt=""):
        self.write(str(prompt), "out")
        self.input_requested.emit(str(prompt))
        value = self._input_queue.get()
        if value is _CANCEL:
            raise KeyboardInterrupt
        self.write(value + "\n", "info")
        return value

    def provide_input(self, text):
        self._input_queue.put(text)

    # ---- spouštění ----------------------------------------------------
    def reset_namespace(self):
        self.namespace.clear()
        self.namespace.update({"__name__": "__main__", "__builtins__": builtins, "__doc__": None})

    @property
    def busy(self):
        return self._thread is not None and self._thread.is_alive()

    @staticmethod
    def compile_source(source, filename):
        """Zkompiluje kód; je-li posledním příkazem výraz, jeho hodnota se vypíše."""
        tree = ast.parse(source, filename, "exec")
        codes = []
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            last = tree.body.pop()
            if tree.body:
                codes.append((compile(tree, filename, "exec"), "exec"))
            codes.append((compile(ast.Expression(last.value), filename, "eval"), "eval"))
        else:
            codes.append((compile(tree, filename, "exec"), "exec"))
        return codes

    def execute(self, source, filename="<konzole>", echo_result=True, extra_ns=None):
        """Spustí kód v jmenném prostoru konzole. Vrací False, pokud se nepodařilo spustit."""
        if self.busy:
            self.write("Konzole je zaneprázdněná, počkejte na dokončení nebo stiskněte Stop.\n", "err")
            return False
        try:
            codes = self.compile_source(source, filename)
        except (SyntaxError, ValueError, OverflowError):
            self.last_error = self._format_exception(skip_frames=0)
            self.write(self.last_error, "err")
            self.finished.emit(False)
            return False
        if extra_ns:
            self.namespace.update(extra_ns)
        self._running_counter = self.counter
        self.counter += 1
        while not self._input_queue.empty():
            self._input_queue.get_nowait()
        self._thread = threading.Thread(target=self._worker, args=(codes, echo_result),
                                        name="StavpasKonzole", daemon=True)
        self.started.emit()
        self._thread.start()
        return True

    def _worker(self, codes, echo_result):
        ok = True
        try:
            for code, mode in codes:
                if mode == "eval":
                    value = eval(code, self.namespace)
                    if echo_result:
                        self._displayhook(value)
                else:
                    exec(code, self.namespace)
        except SystemExit as exc:
            self.write("SystemExit: %s\n" % (exc.code,), "info")
        except KeyboardInterrupt:
            self.write("\nKeyboardInterrupt – běh přerušen.\n", "err")
            ok = False
        except BaseException:
            self.last_error = self._format_exception(skip_frames=1)
            self.write(self.last_error, "err")
            ok = False
        finally:
            self.finished.emit(ok)

    @staticmethod
    def _format_exception(skip_frames):
        etype, value, tb = sys.exc_info()
        for _ in range(skip_frames):
            if tb is not None:
                tb = tb.tb_next
        return "".join(traceback.format_exception(etype, value, tb))

    def interrupt(self):
        """Přeruší běžící kód (vyvolá KeyboardInterrupt ve vlákně konzole)."""
        if not self.busy:
            return
        self._input_queue.put(_CANCEL)
        ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(self._thread.ident),
                                                   ctypes.py_object(KeyboardInterrupt))


class _InputLine(QtWidgets.QLineEdit):
    history_prev = Signal()
    history_next = Signal()
    interrupt = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Up:
            self.history_prev.emit()
            return
        if event.key() == Qt.Key.Key_Down:
            self.history_next.emit()
            return
        if event.key() == Qt.Key.Key_C and event.modifiers() & Qt.KeyboardModifier.ControlModifier \
                and not self.hasSelectedText():
            self.interrupt.emit()
            return
        if event.key() == Qt.Key.Key_Tab:
            self.insert("    ")
            return
        super().keyPressEvent(event)


class ConsoleWidget(QtWidgets.QWidget):
    """Panel Konzole: výstup + vstupní řádek s promptem In [n]:."""

    command_executed = Signal(str)   # pro panel Historie
    execution_finished = Signal(bool)

    def __init__(self, interpreter, scheme, font_size=10, parent=None):
        super().__init__(parent)
        self.interp = interpreter
        self.scheme = scheme
        self._pending = []        # řádky rozepsaného víceřádkového příkazu
        self._history = []
        self._hist_pos = 0
        self._waiting_input = False

        self.output = QtWidgets.QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(10000)
        self.output.setFont(monospace_font(font_size))
        self.output.setUndoRedoEnabled(False)

        self.prompt = QtWidgets.QLabel()
        self.prompt.setFont(monospace_font(font_size))
        self.input = _InputLine()
        self.input.setFont(monospace_font(font_size))
        self.input.setFrame(False)
        self.input.returnPressed.connect(self._on_enter)
        self.input.history_prev.connect(lambda: self._walk_history(-1))
        self.input.history_next.connect(lambda: self._walk_history(1))
        self.input.interrupt.connect(self.interp.interrupt)

        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(6, 2, 6, 4)
        row.setSpacing(4)
        row.addWidget(self.prompt)
        row.addWidget(self.input, 1)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.output, 1)
        layout.addLayout(row)
        self.setFocusProxy(self.input)

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.flush)
        self.timer.start()

        self.interp.started.connect(self._on_started)
        self.interp.finished.connect(self._on_finished)
        self.interp.input_requested.connect(self._on_input_requested)

        self.set_scheme(scheme)
        self.banner()
        self._update_prompt()

    # ---- vzhled -------------------------------------------------------
    def set_scheme(self, t):
        old = getattr(self, "scheme", None)
        self.scheme = t
        if old is not None and old is not t:
            self._recolor(old, t)
        self.output.setStyleSheet("QPlainTextEdit {{ background: {ed_bg}; color: {con_out}; border: none; }}"
                                  .format(**t))
        self.input.setStyleSheet("QLineEdit {{ background: {ed_bg}; color: {ed_text}; border: none; }}"
                                 .format(**t))
        self._update_prompt()

    def _recolor(self, old, new):
        """Přebarví už vypsaný text podle nového motivu."""
        mapping = {QtGui.QColor(old[k]).name(): QtGui.QColor(new[k])
                   for k in ("con_out", "con_err", "con_info", "con_prompt_in", "con_prompt_out")}
        doc = self.output.document()
        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                color = frag.charFormat().foreground().color().name()
                if frag.isValid() and color in mapping:
                    c = QtGui.QTextCursor(doc)
                    c.setPosition(frag.position())
                    c.setPosition(frag.position() + frag.length(), QtGui.QTextCursor.MoveMode.KeepAnchor)
                    f = QtGui.QTextCharFormat()
                    f.setForeground(mapping[color])
                    c.mergeCharFormat(f)
                it += 1
            block = block.next()

    def banner(self):
        from . import APP_NAME
        self.append("Python %s na %s\n" % (sys.version.split()[0], sys.platform), "info")
        self.append("%s – konzole běží v přenosném režimu (data se ukládají na flashku).\n" % APP_NAME, "info")
        self.append("Tip: F5 spustí soubor, Ctrl+Enter buňku # %%, F9 výběr. Ctrl+C přeruší běh.\n\n", "info")

    def _formats(self):
        t = self.scheme
        out = {}
        for kind, color in (("out", "con_out"), ("err", "con_err"), ("info", "con_info"),
                            ("prompt_in", "con_prompt_in"), ("prompt_out", "con_prompt_out")):
            f = QtGui.QTextCharFormat()
            f.setForeground(QtGui.QColor(t[color]))
            if kind.startswith("prompt"):
                f.setFontWeight(QtGui.QFont.Weight.Bold)
            out[kind] = f
        return out

    def append(self, text, kind="out"):
        bar = self.output.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        c = self.output.textCursor()
        c.movePosition(QtGui.QTextCursor.MoveOperation.End)
        c.insertText(text, self._formats().get(kind, self._formats()["out"]))
        if at_bottom:
            bar.setValue(bar.maximum())

    def flush(self):
        for text, kind in self.interp.take_output():
            self.append(text, kind)

    def _update_prompt(self):
        t = self.scheme
        if self._waiting_input:
            text, color = "vstup:", t["con_prompt_out"]
        elif self._pending:
            text, color = "   ...:", t["con_prompt_in"]
        else:
            text, color = "In [%d]:" % self.interp.counter, t["con_prompt_in"]
        self.prompt.setText(text)
        self.prompt.setStyleSheet("color: %s; font-weight: bold; background: %s;" % (color, t["ed_bg"]))
        self.setStyleSheet("ConsoleWidget { background: %s; }" % t["ed_bg"])

    # ---- vstup --------------------------------------------------------
    def _walk_history(self, step):
        if not self._history:
            return
        self._hist_pos = max(0, min(len(self._history), self._hist_pos + step))
        self.input.setText(self._history[self._hist_pos] if self._hist_pos < len(self._history) else "")

    def _on_enter(self):
        line = self.input.text()
        self.input.clear()
        if self._waiting_input:
            self._waiting_input = False
            self._update_prompt()
            self.interp.provide_input(line)
            return
        if self.interp.busy:
            return
        self._pending.append(line)
        source = "\n".join(self._pending)
        try:
            complete = codeop.compile_command(source + "\n" if len(self._pending) > 1 else source,
                                              "<konzole>", "single")
        except (SyntaxError, ValueError, OverflowError):
            complete = True  # chybu ukáže execute()
        if complete is None or (len(self._pending) > 1 and line.strip()):
            self._update_prompt()
            return
        self._pending = []
        if source.strip():
            self._history.append(source)
            self._hist_pos = len(self._history)
            self.run_source(source, echo=source)
        else:
            self.append("\n")
        self._update_prompt()

    def run_source(self, source, echo=None, filename="<konzole>", extra_ns=None):
        """Spustí kód; ``echo`` je text, který se zobrazí za promptem In [n]:."""
        self.flush()
        if self.interp.busy:
            self.append("Konzole je zaneprázdněná.\n", "err")
            return False
        echo = echo if echo is not None else source
        lines = echo.splitlines() or [""]
        self.append("In [%d]: " % self.interp.counter, "prompt_in")
        self.append(lines[0] + "\n", "out")
        for line in lines[1:]:
            self.append("   ...: ", "prompt_in")
            self.append(line + "\n", "out")
        self.command_executed.emit(echo)
        return self.interp.execute(source, filename=filename, extra_ns=extra_ns)

    def _on_started(self):
        self.prompt.setText("běží…")

    def _on_finished(self, ok):
        self.flush()
        self.append("\n")
        self._waiting_input = False
        self._update_prompt()
        self.execution_finished.emit(ok)

    def _on_input_requested(self, _prompt):
        self.flush()
        self._waiting_input = True
        self._update_prompt()
        self.input.setFocus()

    def clear(self):
        self.output.clear()
