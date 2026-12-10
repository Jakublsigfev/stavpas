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


def test_program_from_task(win):
    win.ai.task.setPlainText("Program načte tři čísla a vypíše největší.")
    win.ai.write_from_task()
    _wait(lambda: not win.ai_engine.busy and win.ai._mode == "chat")
    ed = win.editor.current()
    assert ed.display_name().startswith("zadani")
    assert "print(max(a, b, c))" in ed.toPlainText()
    assert "syntaxe v pořádku" in win.ai.prog_info.text()


def test_program_syntax_error_is_fixed_automatically(win):
    win.ai.task.setPlainText("ROZBITÝ program")
    win.ai.write_from_task()
    _wait(lambda: not win.ai_engine.busy and win.ai._mode == "chat")
    code = win.editor.current().toPlainText()
    compile(code, "x", "exec")
    assert "print(a * 2)" in code
    assert "opraveno 1×" in win.ai.prog_info.text()


def test_diagram_with_free_text_goes_to_ai(win):
    flow = win.flow
    flow.from_dict({"nodes": [{"id": 1, "type": "start", "text": ""}, {"id": 2, "type": "input", "text": "r"},
                              {"id": 3, "type": "process", "text": "spočítej obsah kruhu"},
                              {"id": 4, "type": "output", "text": "obsah"}, {"id": 5, "type": "end", "text": ""}],
                    "edges": [{"src": 1, "dst": 2}, {"src": 2, "dst": 3}, {"src": 3, "dst": 4},
                              {"src": 4, "dst": 5}], "input_type": "float"})
    win.ai.task.clear()
    flow.generate()
    assert flow.nodes[3].problem
    _wait(lambda: not win.ai_engine.busy and win.ai._mode == "chat")
    ed = win.editor.current()
    assert ed.display_name().startswith("diagram")
    assert "3.14 * r * r" in ed.toPlainText()


def _max_diagram(win, out_text):
    win.flow.from_dict({"nodes": [{"id": 1, "type": "start", "text": ""}, {"id": 2, "type": "input", "text": "a, b"},
                                  {"id": 3, "type": "decision", "text": "a > b"},
                                  {"id": 4, "type": "output", "text": out_text},
                                  {"id": 5, "type": "output", "text": "b"}, {"id": 6, "type": "end", "text": ""}],
                        "edges": [{"src": 1, "dst": 2}, {"src": 2, "dst": 3}, {"src": 3, "dst": 4, "label": "ano"},
                                  {"src": 3, "dst": 5, "label": "ne"}, {"src": 4, "dst": 6}, {"src": 5, "dst": 6}],
                        "input_type": "int", "ai_check": True})


def test_diagram_checked_by_ai_unchanged(win):
    _max_diagram(win, "a")
    win.ai.task.clear()
    tabs_before = win.editor.tabs.count()
    win.flow.generate()
    assert win.editor.tabs.count() == tabs_before + 1      # kód z pravidel je hned v editoru
    _wait(lambda: not win.ai_engine.busy and win.ai._mode == "chat")
    assert win.editor.tabs.count() == tabs_before + 1      # AI nic neměnila -> žádná další záložka
    assert "potvrdila" in win.flow.status.text()


def test_diagram_checked_by_ai_with_fix(win):
    _max_diagram(win, "a")
    win.ai.task.setPlainText("CHYBA")
    tabs_before = win.editor.tabs.count()
    win.flow.generate()
    _wait(lambda: not win.ai_engine.busy and win.ai._mode == "chat")
    assert win.editor.tabs.count() == tabs_before + 2
    assert win.editor.current().display_name().startswith("diagram_ai")
    assert "úpravu" in win.flow.status.text()


def test_program_is_tested_and_fixed(win):
    win.ai.task.setPlainText("SOUČIN dvou čísel")
    win.ai.write_from_task()
    _wait(lambda: not win.ai_engine.busy and win.ai._mode == "chat")
    code = win.editor.current().toPlainText()
    assert "print(a * b)" in code
    assert "testy 2/2 prošly" in win.ai.prog_info.text() and "opraveno 1×" in win.ai.prog_info.text()
    assert "# OK vstup: 3, 4  ->  očekáváno: 12" in code


def test_command_uses_draft_model_and_batch_threads(win, tmp_path):
    eng = win.ai_engine
    old, old_port = eng.model_path, eng.port
    main = tmp_path / "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
    draft = tmp_path / "qwen2.5-coder-0.5b-instruct-q4_k_m.gguf"
    main.write_bytes(b"x" * 10)
    draft.write_bytes(b"x")
    eng.model_path, eng.port = str(main), 1234
    try:
        cmd = eng.command()
        assert "-tb" in cmd and cmd[cmd.index("-md") + 1] == str(draft)
        eng._no_draft = True
        assert "-md" not in eng.command()
    finally:
        eng.model_path, eng.port, eng._no_draft = old, old_port, False


def test_command_uses_apple_gpu_on_mac(win, tmp_path, monkeypatch):
    eng = win.ai_engine
    old, old_port = eng.model_path, eng.port
    main = tmp_path / "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
    main.write_bytes(b"x" * 10)
    (tmp_path / "qwen2.5-coder-0.5b-instruct-q4_k_m.gguf").write_bytes(b"x")
    eng.model_path, eng.port = str(main), 1234
    try:
        monkeypatch.setattr(sys, "platform", "darwin")
        cmd = eng.command()
        assert cmd[cmd.index("-ngl") + 1] == "99" and "-ngld" in cmd
        monkeypatch.setattr(sys, "platform", "win32")
        assert "-ngl" not in eng.command()
    finally:
        eng.model_path, eng.port = old, old_port


def test_time_limit_stops_unfinished_answer(win):
    win.ai_engine.settings.set("ai_time_limit", 1)
    try:
        win.ai.task.setPlainText("POMALU napiš program")
        win.ai.write_from_task()
        _wait(lambda: not win.ai_engine.busy and win.ai._mode == "chat")
        assert "nestihl dopsat" in win.ai.prog_info.text()
    finally:
        win.ai_engine.settings.set("ai_time_limit", 240)


def test_no_retry_when_it_would_not_fit_in_time_limit(win, monkeypatch):
    monkeypatch.setattr(win.ai, "_time_for_retry", lambda: False)
    tabs_before = win.editor.tabs.count()
    win.ai.task.setPlainText("SOUČIN dvou čísel")
    win.ai.write_from_task()
    _wait(lambda: not win.ai_engine.busy and win.ai._mode == "chat")
    info = win.ai.prog_info.text()
    assert "nestihla" in info and "testy 0/2" in info
    assert win.editor.tabs.count() == tabs_before + 1      # program je přesto v editoru


def test_time_estimate_for_retry(win):
    win.ai._prog = {"t0": time.time() - 200, "rounds": [50.0]}
    assert not win.ai._time_for_retry()                    # 200 + 57,5 > 240
    win.ai._prog = {"t0": time.time() - 100, "rounds": [50.0]}
    assert win.ai._time_for_retry()
