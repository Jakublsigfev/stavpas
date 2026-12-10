"""Test AI asistenta proti náhradě llama-serveru (skutečný model se v testech nestahuje)."""

import os
import sys
import time

import pytest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from stavpas_core import portable  # noqa: E402

portable.setup()
pytest.importorskip("PySide6")

from stavpas_core.qt import QtWidgets  # noqa: E402
from stavpas_core import mainwindow, ai  # noqa: E402

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_llama_server.py")


@pytest.fixture(scope="module")
def win(tmp_path_factory):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = mainwindow.MainWindow(mainwindow.setup_logging())
    model = tmp_path_factory.mktemp("m") / "test.gguf"
    model.write_bytes(b"GGUF")
    w.ai_engine.server_path = FAKE
    w.ai_engine.model_path = str(model)
    w.show()
    app.processEvents()
    yield w
    w.close()
    assert w.ai_engine.proc is None  # server se při zavření okna ukončí


def _wait(cond, timeout=20):
    app = QtWidgets.QApplication.instance()
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError("vypršel čas")


def test_missing_model_is_reported(tmp_path):
    class S:
        def model_dir(self):
            return str(tmp_path)

        def get(self, key, default=None):
            return default
    eng = ai.AIEngine(S())
    assert eng.model_path is None
    assert "gguf" in eng.check()


def test_chat_streams_answer_and_inserts_code(win):
    ed = win.editor.new_file("x = secti(1, 2)\n")
    win.ai.input.setPlainText("Co dělá tento kód?")
    win.ai.send()
    _wait(lambda: not win.ai_engine.busy and win.ai.messages and win.ai.messages[-1][0] == "assistant")
    assert win.ai_engine.state == "ready"
    sent = win.ai.messages[0][1]
    assert "x = secti(1, 2)" in sent  # přiložený kód z editoru
    assert "sčítá čísla" in win.ai.view.toPlainText()
    ed.moveCursor(ed.textCursor().MoveOperation.End)
    win.ai.insert_code()
    assert "def secti(a, b):" in ed.toPlainText()


def test_cancel_and_find_error(win):
    win.ai.send("POMALU")
    _wait(lambda: len(win.ai._answer) > 20)
    win.ai_engine.cancel()
    _wait(lambda: not win.ai_engine.busy)
    assert len(win.ai._answer) < 400 * len("slovo ")

    win.console.run_source("1/0")
    _wait(lambda: not win.interp.busy)
    win.ai.quick(None)  # Najdi chybu
    _wait(lambda: not win.ai_engine.busy and win.ai.messages[-1][0] == "assistant")
    assert "ZeroDivisionError" in win.ai.messages[-2][1]


def test_markdown_and_code_block():
    t = __import__("stavpas_core.theme", fromlist=["DARK"]).DARK
    text = "Ahoj **tučně** a `x`\n```python\nprint(1 < 2)\n```\n"
    out = ai.markdown_to_html(text, t)
    assert "<b>tučně</b>" in out and "<pre" in out and "print(1 &lt; 2)" in out
    assert ai.last_code_block(text) == "print(1 < 2)"
    assert ai.last_code_block("bez kódu") is None
