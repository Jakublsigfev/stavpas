"""Editor vývojových diagramů: stavba diagramu přes tlačítka a okamžitý převod na kód."""

import os
import sys

import pytest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from stavpas_core import portable  # noqa: E402

portable.setup()
pytest.importorskip("PySide6")

from stavpas_core.qt import QtWidgets  # noqa: E402
from stavpas_core import mainwindow, flowchart  # noqa: E402


@pytest.fixture(scope="module")
def win():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = mainwindow.MainWindow(mainwindow.setup_logging())
    w.show()
    app.processEvents()
    yield w
    w.close()


def test_build_with_buttons_and_generate(win, monkeypatch):
    flow = win.flow
    answers = iter(["a, b", "a > b", "a", "b"])
    monkeypatch.setattr(QtWidgets.QInputDialog, "getMultiLineText",
                        staticmethod(lambda *a, **k: (next(answers), True)))
    flow.new_diagram(ask=False)
    start, end = flow.nodes[1], flow.nodes[2]
    flow.scene.clearSelection()
    start.setSelected(True)
    inp = flow.add_node("input")             # připojí se pod Začátek
    dec = flow.add_node("decision")          # pod vstup
    out_a = flow.add_node("output")          # ano-větev
    flow.scene.clearSelection()
    dec.setSelected(True)
    out_b = flow.add_node("output")          # ne-větev (vpravo)
    flow.connect_nodes(out_a, end)
    flow.connect_nodes(out_b, end)
    labels = sorted(e.label for e in flow.edges if e.src is dec)
    assert labels == ["ano", "ne"]
    flow.generate()
    code = win.editor.current().toPlainText()
    assert "a = int(input('Zadej a: '))" in code
    assert "if a > b:" in code and "else:" in code
    assert win.center.currentWidget() is win.editor


def test_toggle_label_undo_and_autosave(win):
    flow = win.flow
    dec = next(n for n in flow.nodes.values() if n.kind == "decision")
    edge = next(e for e in flow.edges if e.src is dec and e.label == "ano")
    flow.toggle_label(edge)
    assert edge.label == "ne"
    flow.undo()
    dec = next(n for n in flow.nodes.values() if n.kind == "decision")
    assert sorted(e.label for e in flow.edges if e.src is dec) == ["ano", "ne"]
    flow.autosave()
    assert os.path.exists(flowchart.FlowchartPane.AUTOSAVE)
    assert portable.is_inside_app(flowchart.FlowchartPane.AUTOSAVE)


def test_incomplete_diagram_shows_error(win):
    flow = win.flow
    flow.new_diagram(ask=False)
    flow.generate()
    assert "šipka" in flow.status.text()


def test_png_export(win, tmp_path):
    img = win.flow.image()
    assert not img.isNull() and img.width() > 50
