"""Kouřový test okna bez displeje (QT_QPA_PLATFORM=offscreen).

Přeskočí se, pokud není nainstalované PySide6.
"""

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
from stavpas_core import mainwindow  # noqa: E402


@pytest.fixture(scope="module")
def win():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = mainwindow.MainWindow(mainwindow.setup_logging())
    w.show()
    app.processEvents()
    yield w
    w.close()


def _wait(win, timeout=10):
    app = QtWidgets.QApplication.instance()
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if not win.interp.busy:
            app.processEvents()
            time.sleep(0.05)
            app.processEvents()
            return
        time.sleep(0.02)
    raise AssertionError("kód nedoběhl")


def test_run_cell_updates_variables(win):
    ed = win.editor.new_file("# %% první\nx = 21 * 2\nname = 'flashka'\n# %% druhá\ny = x + 1\n")
    ed.goto_line(1)
    win.run_cell()
    _wait(win)
    assert win.interp.namespace["x"] == 42
    assert "y" not in win.interp.namespace
    names = [win.variables.table.item(r, 0).text() for r in range(win.variables.table.rowCount())]
    assert "x" in names and "name" in names


def test_console_expression_and_error(win):
    win.console.run_source("x * 10")
    _wait(win)
    win.console.flush()
    text = win.console.output.toPlainText()
    assert "Out[" in text and "420" in text
    win.console.run_source("1/0")
    _wait(win)
    win.console.flush()
    assert "ZeroDivisionError" in win.console.output.toPlainText()


def test_input_and_interrupt(win):
    win.console.run_source("answer = input('Jméno? ')")
    app = QtWidgets.QApplication.instance()
    for _ in range(100):
        app.processEvents()
        if win.console._waiting_input:
            break
        time.sleep(0.02)
    assert win.console._waiting_input
    win.console.input.setText("Petr")
    win.console._on_enter()
    _wait(win)
    assert win.interp.namespace["answer"] == "Petr"

    win.console.run_source("while True:\n    pass")
    time.sleep(0.2)
    win.interp.interrupt()
    _wait(win)
    win.console.flush()
    assert "KeyboardInterrupt" in win.console.output.toPlainText()


def test_session_saved_to_flashka(win):
    win.editor.save_session()
    index = os.path.join(portable.DIRS["autosave"], "index.json")
    assert os.path.exists(index) and portable.is_inside_app(index)


def test_screenshot(win, tmp_path):
    win.resize(1360, 820)
    QtWidgets.QApplication.instance().processEvents()
    out = os.environ.get("STAVPAS_SCREENSHOT")
    if out:
        win.grab().save(out)
