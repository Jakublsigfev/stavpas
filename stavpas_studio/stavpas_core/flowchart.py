"""Editor vývojových diagramů.

Ovládání:
* tlačítka nahoře přidají blok; je-li vybraný blok, nový se umístí pod něj a
  automaticky se s ním spojí šipkou,
* „Spojit“ (nebo tažení pravým tlačítkem myši z bloku na blok) vytvoří šipku,
  z rozhodnutí je první šipka „ano“, druhá „ne“; dvojklik na šipku je prohodí,
* dvojklik na blok upraví text, Delete maže, Ctrl+Z vrací změny,
  Ctrl+kolečko mění přiblížení.
Diagram se průběžně ukládá do data/rozpracovane/diagram.json na flashce.
"""

import json
import os

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from . import portable, dialogs, codegen

GRID = 10

SIZES = {"start": (130, 44), "end": (130, 44), "process": (180, 56), "input": (190, 56),
         "output": (190, 56), "decision": (190, 90)}
DEFAULT_TEXT = {"start": "Začátek", "end": "Konec", "process": "x = 0", "input": "a",
                "output": "a", "decision": "a > b"}
HINTS = {
    "start": "Text bloku Začátek (do kódu se nepromítne):",
    "end": "Text bloku Konec (do kódu se nepromítne):",
    "process": "Příkazy, každý na samostatný řádek.\nNapř.  s = a + b   nebo   i ← i + 1   nebo   x++\n"
               "Můžete napsat i slovní popis – kód z něj pak dopíše AI.",
    "input": "Názvy proměnných oddělené čárkou, např.  a, b",
    "output": "Co vypsat, např.  s   nebo   \"Součet je\", s",
    "decision": "Podmínka, např.  a > b   nebo   i ≤ n   nebo   x mod 2 = 0",
}


def _palette(t):
    dark = t["name"] == "dark"
    return {
        "start": ("#1F5135", "#3DB35A") if dark else ("#D8F2DF", "#2E8B47"),
        "end": ("#1F5135", "#3DB35A") if dark else ("#D8F2DF", "#2E8B47"),
        "process": ("#2A3A4C", "#7A93AC") if dark else ("#FFFFFF", "#54687A"),
        "input": ("#1E3F5E", "#3B8FD9") if dark else ("#DCEBFA", "#2B6FB0"),
        "output": ("#1E3F5E", "#3B8FD9") if dark else ("#DCEBFA", "#2B6FB0"),
        "decision": ("#4A3A1A", "#E8B339") if dark else ("#FFF1D0", "#B8860B"),
        "text": "#F0F0F0" if dark else "#19232D",
        "edge": "#C9D1D9" if dark else "#3A4A5A",
        "grid": "#25313D" if dark else "#E6E9EC",
        "bg": t["ed_bg"],
        "select": t["accent"],
        "problem": "#E04848",
    }


class NodeItem(QtWidgets.QGraphicsObject):
    moved = Signal()

    def __init__(self, pane, nid, kind, text):
        super().__init__()
        self.pane = pane
        self.nid = nid
        self.kind = kind
        self.text = text
        self.problem = False
        self.edges = []
        self.w, self.h = SIZES[kind]
        self.setFlags(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsMovable
                      | QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                      | QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setZValue(1)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(codegen.TYPE_NAMES[kind] + " – dvojklik upraví text")

    # geometrie (souřadnice relativně ke středu bloku)
    def boundingRect(self):
        return QtCore.QRectF(-self.w / 2 - 3, -self.h / 2 - 3, self.w + 6, self.h + 6)

    def path(self):
        w, h = self.w / 2, self.h / 2
        p = QtGui.QPainterPath()
        if self.kind in ("start", "end"):
            p.addRoundedRect(QtCore.QRectF(-w, -h, 2 * w, 2 * h), h, h)
        elif self.kind == "decision":
            p.moveTo(0, -h)
            p.lineTo(w, 0)
            p.lineTo(0, h)
            p.lineTo(-w, 0)
            p.closeSubpath()
        elif self.kind in ("input", "output"):
            s = 16
            p.moveTo(-w + s, -h)
            p.lineTo(w, -h)
            p.lineTo(w - s, h)
            p.lineTo(-w, h)
            p.closeSubpath()
        else:
            p.addRect(QtCore.QRectF(-w, -h, 2 * w, 2 * h))
        return p

    def shape(self):
        return self.path()

    def paint(self, painter, option, widget=None):
        pal = self.pane.colors
        fill, border = pal[self.kind]
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        pen = QtGui.QPen(QtGui.QColor(pal["problem"] if self.problem else border), 1.6)
        if self.isSelected():
            pen = QtGui.QPen(QtGui.QColor(pal["select"]), 2.6)
        painter.setPen(pen)
        painter.setBrush(QtGui.QColor(fill))
        painter.drawPath(self.path())
        painter.setPen(QtGui.QColor(pal["text"]))
        font = QtGui.QFont(painter.font())
        font.setPointSizeF(9.5)
        painter.setFont(font)
        inset = {"decision": (40, 14), "input": (20, 4), "output": (20, 4)}.get(self.kind, (8, 4))
        rect = QtCore.QRectF(-self.w / 2 + inset[0], -self.h / 2 + inset[1],
                             self.w - 2 * inset[0], self.h - 2 * inset[1])
        label = self.text
        if self.kind == "input" and not label.lower().startswith(("načti", "vstup", "zadej")):
            label = "Načti " + label
        if self.kind == "output" and not label.lower().startswith(("vypiš", "výstup", "tisk")):
            label = "Vypiš " + label
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap), label)

    def itemChange(self, change, value):
        if change == QtWidgets.QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return QtCore.QPointF(round(value.x() / GRID) * GRID, round(value.y() / GRID) * GRID)
        if change == QtWidgets.QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for e in self.edges:
                e.update_path()
            self.moved.emit()
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, event):
        self.pane.edit_node(self)

    def rect(self):
        p = self.pos()
        return QtCore.QRectF(p.x() - self.w / 2, p.y() - self.h / 2, self.w, self.h)


class EdgeItem(QtWidgets.QGraphicsPathItem):
    def __init__(self, pane, src, dst, label=""):
        super().__init__()
        self.pane = pane
        self.src, self.dst, self.label = src, dst, label
        src.edges.append(self)
        dst.edges.append(self)
        self.setFlags(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0)
        self.label_item = QtWidgets.QGraphicsSimpleTextItem(self)
        self.arrow = QtGui.QPolygonF()
        self.setToolTip("Šipka – dvojklik u rozhodnutí prohodí ano/ne")
        self.update_path()

    def _points(self):
        s, d = self.src.rect(), self.dst.rect()
        if self.src.kind == "decision" and self.label == "ne":
            start, sdir = QtCore.QPointF(s.right(), s.center().y()), "right"
        else:
            start, sdir = QtCore.QPointF(s.center().x(), s.bottom()), "down"
        if sdir == "right" and d.left() > s.right() + 10:
            # blok vpravo od rozhodnutí: šipka vede doprava a vstupuje do něj zleva / shora
            if d.top() <= start.y() <= d.bottom():
                return [start, QtCore.QPointF(d.left(), start.y())]
            if d.top() > start.y():
                end = QtCore.QPointF(d.center().x(), d.top())
                return [start, QtCore.QPointF(end.x(), start.y()), end]
            mid = (s.right() + d.left()) / 2
            end = QtCore.QPointF(d.left(), d.center().y())
            return [start, QtCore.QPointF(mid, start.y()), QtCore.QPointF(mid, end.y()), end]
        forward = d.top() > start.y() + 12
        if forward:
            end = QtCore.QPointF(d.center().x(), d.top())
            if sdir == "down":
                if abs(start.x() - end.x()) < 2:
                    return [start, end]
                mid = (start.y() + end.y()) / 2
                return [start, QtCore.QPointF(start.x(), mid), QtCore.QPointF(end.x(), mid), end]
            if end.x() > start.x() + 20:
                return [start, QtCore.QPointF(end.x(), start.y()), end]
            x = s.right() + 30
            return [start, QtCore.QPointF(x, start.y()), QtCore.QPointF(x, end.y() - 16),
                    QtCore.QPointF(end.x(), end.y() - 16), end]
        # šipka zpět (cyklus): vede bokem a vstupuje do bloku ze strany
        if sdir == "right":
            x = max(s.right(), d.right()) + 30
            end = QtCore.QPointF(d.right(), d.center().y())
            return [start, QtCore.QPointF(x, start.y()), QtCore.QPointF(x, end.y()), end]
        x = min(s.left(), d.left()) - 30
        end = QtCore.QPointF(d.left(), d.center().y())
        y = start.y() + 16
        return [start, QtCore.QPointF(start.x(), y), QtCore.QPointF(x, y), QtCore.QPointF(x, end.y()), end]

    def update_path(self):
        pts = self._points()
        path = QtGui.QPainterPath(pts[0])
        for p in pts[1:]:
            path.lineTo(p)
        # šipka na konci
        a, b = pts[-2], pts[-1]
        line = QtCore.QLineF(b, a)
        line.setLength(10)
        left = QtCore.QLineF(line)
        left.setAngle(line.angle() + 25)
        right = QtCore.QLineF(line)
        right.setAngle(line.angle() - 25)
        self.arrow = QtGui.QPolygonF([b, left.p2(), right.p2()])
        path.addPolygon(self.arrow)
        self.setPath(path)
        self.label_item.setText(self.label.upper() if self.label else "")
        if self.label:
            first = pts[0]
            offset = QtCore.QPointF(6, 2) if self.label != "ne" or self.src.kind != "decision" \
                else QtCore.QPointF(6, -18)
            self.label_item.setPos(first + offset)
        self.apply_colors()

    def apply_colors(self):
        pal = self.pane.colors
        color = QtGui.QColor(pal["select"] if self.isSelected() else pal["edge"])
        self.setPen(QtGui.QPen(color, 1.6))
        self.label_item.setBrush(QtGui.QColor("#3DB35A" if self.label == "ano" else "#E04848"))
        f = self.label_item.font()
        f.setBold(True)
        f.setPointSizeF(8.5)
        self.label_item.setFont(f)

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        pal = self.pane.colors
        color = QtGui.QColor(pal["select"] if self.isSelected() else pal["edge"])
        painter.setPen(QtGui.QPen(color, 2.2 if self.isSelected() else 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pts = self._points()
        for a, b in zip(pts, pts[1:]):
            painter.drawLine(a, b)
        painter.setBrush(color)
        painter.drawPolygon(self.arrow)

    def shape(self):
        stroker = QtGui.QPainterPathStroker()
        stroker.setWidth(10)
        return stroker.createStroke(self.path())

    def mouseDoubleClickEvent(self, event):
        self.pane.toggle_label(self)

    def detach(self):
        for n in (self.src, self.dst):
            if self in n.edges:
                n.edges.remove(self)


class FlowView(QtWidgets.QGraphicsView):
    def __init__(self, pane):
        super().__init__(pane.scene)
        self.pane = pane
        self.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.setDragMode(QtWidgets.QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._link_from = None
        self._temp = None

    def _node_at(self, pos):
        for item in self.items(pos):
            if isinstance(item, NodeItem):
                return item
        return None

    def mousePressEvent(self, event):
        node = self._node_at(event.position().toPoint())
        if node and (event.button() == Qt.MouseButton.RightButton or self.pane.link_mode()):
            self._link_from = node
            self._temp = self.scene().addLine(QtCore.QLineF(node.pos(), node.pos()),
                                              QtGui.QPen(QtGui.QColor(self.pane.colors["select"]), 1.5,
                                                         Qt.PenStyle.DashLine))
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._temp is not None:
            self._temp.setLine(QtCore.QLineF(self._link_from.pos(), self.mapToScene(event.position().toPoint())))
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._temp is not None:
            self.scene().removeItem(self._temp)
            self._temp = None
            target = self._node_at(event.position().toPoint())
            if target and target is not self._link_from:
                self.pane.connect_nodes(self._link_from, target)
            self._link_from = None
            return
        super().mouseReleaseEvent(event)
        self.pane.changed()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            self.scale(factor, factor)
            return
        super().wheelEvent(event)

    def drawBackground(self, painter, rect):
        pal = self.pane.colors
        painter.fillRect(rect, QtGui.QColor(pal["bg"]))
        step = GRID * 2
        painter.setPen(QtGui.QPen(QtGui.QColor(pal["grid"]), 1))
        left = int(rect.left()) - int(rect.left()) % step
        top = int(rect.top()) - int(rect.top()) % step
        points = [QtCore.QPointF(x, y) for x in range(left, int(rect.right()), step)
                  for y in range(top, int(rect.bottom()), step)]
        if len(points) < 40000:
            painter.drawPoints(points)

    def contextMenuEvent(self, event):
        event.accept()  # pravé tlačítko slouží ke spojování


def _shape_icon(kind):
    pix = QtGui.QPixmap(44, 28)
    pix.fill(Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    colors = {"start": "#3DB35A", "end": "#3DB35A", "process": "#9AA5B1", "input": "#3B8FD9",
              "output": "#3B8FD9", "decision": "#E8B339"}
    p.setPen(QtGui.QPen(QtGui.QColor(colors[kind]), 2))
    if kind in ("start", "end"):
        p.drawRoundedRect(QtCore.QRectF(4, 6, 36, 16), 8, 8)
    elif kind == "decision":
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(22, 2), QtCore.QPointF(40, 14),
                                       QtCore.QPointF(22, 26), QtCore.QPointF(4, 14)]))
    elif kind in ("input", "output"):
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(10, 6), QtCore.QPointF(40, 6),
                                       QtCore.QPointF(34, 22), QtCore.QPointF(4, 22)]))
    else:
        p.drawRect(QtCore.QRectF(4, 6, 36, 16))
    p.end()
    return QtGui.QIcon(pix)


class FlowchartPane(QtWidgets.QWidget):
    """Panel Vývojový diagram."""

    code_ready = Signal(str, str)        # kód, název souboru
    ai_requested = Signal(str, str, str)  # popis diagramu, návrh kódu, režim ("todo" | "check" | "")

    AUTOSAVE = os.path.join(portable.DIRS["autosave"], "diagram.json")

    def __init__(self, scheme, parent=None):
        super().__init__(parent)
        self.colors = _palette(scheme)
        self.scene = QtWidgets.QGraphicsScene(self)
        self.scene.setSceneRect(-2000, -2000, 4000, 6000)
        self.scene.selectionChanged.connect(self._repaint_edges)
        self.view = FlowView(self)
        self.nodes = {}
        self.edges = []
        self._next_id = 1
        self._undo = []
        self._restoring = False
        self.path = None

        bar = QtWidgets.QToolBar()
        bar.setIconSize(QtCore.QSize(30, 20))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        for kind in ("start", "input", "process", "decision", "output", "end"):
            a = bar.addAction(_shape_icon(kind), codegen.TYPE_NAMES[kind])
            a.setToolTip("Přidat blok %s (pod vybraný blok a rovnou spojit)" % codegen.TYPE_NAMES[kind])
            a.triggered.connect(lambda _c=False, k=kind: self.add_node(k))
        bar.addSeparator()
        self.link_action = bar.addAction("Spojit")
        self.link_action.setCheckable(True)
        self.link_action.setToolTip("Režim spojování: táhněte z bloku na blok (jde i pravým tlačítkem myši)")
        bar.addAction("Smazat", self.delete_selected).setToolTip("Smazat vybrané (Delete)")
        bar.addAction("Zpět", self.undo).setToolTip("Vrátit poslední změnu (Ctrl+Z)")
        bar.addAction("Přizpůsobit", self.fit).setToolTip("Zobrazit celý diagram")
        bar.addSeparator()
        bar.addAction("Nový", self.new_diagram)
        bar.addAction("Otevřít", self.open_dialog)
        bar.addAction("Uložit", self.save_dialog)
        bar.addAction("PNG", self.export_png).setToolTip("Uložit obrázek diagramu")

        self.input_type = QtWidgets.QComboBox()
        self.input_type.addItem("celá čísla (int)", "int")
        self.input_type.addItem("desetinná čísla (float)", "float")
        self.input_type.addItem("text (str)", "str")
        self.input_type.setToolTip("Jak se mají převádět hodnoty z bloků Vstup")
        self.input_type.currentIndexChanged.connect(lambda _i: self.changed())
        gen_btn = QtWidgets.QPushButton("▶  Vytvořit kód z diagramu")
        gen_btn.setToolTip("Okamžitý převod bez AI. Bloky se slovním popisem dopíše AI. (F6)")
        gen_btn.setStyleSheet("QPushButton { background: #2E7D46; color: white; font-weight: bold; }"
                              "QPushButton:hover { background: #379653; }")
        gen_btn.clicked.connect(self.generate)
        ai_btn = QtWidgets.QPushButton("Kód pomocí AI")
        ai_btn.setToolTip("Celý program napíše lokální AI podle diagramu")
        ai_btn.clicked.connect(lambda: self.ai_requested.emit(codegen.describe(self.to_dict()), "", ""))
        self.ai_check = QtWidgets.QCheckBox("Pro jistotu ověřit pomocí AI")
        self.ai_check.setChecked(True)
        self.ai_check.setToolTip("Kód z diagramu se otevře hned a AI pak celý diagram zkontroluje. "
                                 "Když najde chybu, otevře opravenou verzi vedle.")
        self.ai_check.toggled.connect(lambda _v: self.changed())

        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(4, 2, 4, 2)
        top.addWidget(QtWidgets.QLabel("Vstupy jako:"))
        top.addWidget(self.input_type)
        top.addStretch(1)
        top.addWidget(self.ai_check)
        top.addWidget(ai_btn)
        top.addWidget(gen_btn)

        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("paneHint")

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        layout.addLayout(top)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.status)

        for seq, slot in (("Delete", self.delete_selected), ("Ctrl+Z", self.undo), ("F6", self.generate)):
            sc = QtGui.QShortcut(QtGui.QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)

        self._save_timer = QtCore.QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(800)
        self._save_timer.timeout.connect(self.autosave)

        if not self._load_file(self.AUTOSAVE):
            self.new_diagram(ask=False)
        self.hint()

    # ---- model ---------------------------------------------------------
    def link_mode(self):
        return self.link_action.isChecked()

    def to_dict(self):
        return {"nodes": [{"id": n.nid, "type": n.kind, "text": n.text, "x": n.pos().x(), "y": n.pos().y()}
                          for n in self.nodes.values()],
                "edges": [{"src": e.src.nid, "dst": e.dst.nid, "label": e.label} for e in self.edges],
                "input_type": self.input_type.currentData(),
                "ai_check": self.ai_check.isChecked()}

    def from_dict(self, data):
        self._restoring = True
        try:
            for e in list(self.edges):
                self.scene.removeItem(e)
            for n in list(self.nodes.values()):
                self.scene.removeItem(n)
            self.nodes, self.edges = {}, []
            for nd in data.get("nodes", []):
                self._add_item(nd["id"], nd["type"], nd.get("text", ""), QtCore.QPointF(nd.get("x", 0), nd.get("y", 0)))
            for ed in data.get("edges", []):
                if ed["src"] in self.nodes and ed["dst"] in self.nodes:
                    self._add_edge(self.nodes[ed["src"]], self.nodes[ed["dst"]], ed.get("label", ""))
            self._next_id = max(self.nodes, default=0) + 1
            idx = self.input_type.findData(data.get("input_type", "int"))
            self.input_type.setCurrentIndex(max(0, idx))
            if hasattr(self, "ai_check"):
                self.ai_check.setChecked(data.get("ai_check", self.ai_check.isChecked()))
        finally:
            self._restoring = False

    def changed(self):
        if self._restoring:
            return
        snap = self.to_dict()
        if not self._undo or self._undo[-1] != snap:
            self._undo.append(snap)
            del self._undo[:-60]
        for n in self.nodes.values():
            if n.problem:
                n.problem = False
                n.update()
        self._save_timer.start()

    def undo(self):
        if len(self._undo) < 2:
            return
        self._undo.pop()
        self.from_dict(self._undo[-1])
        self._save_timer.start()

    # ---- úpravy ----------------------------------------------------------
    def _add_item(self, nid, kind, text, pos):
        node = NodeItem(self, nid, kind, text)
        node.setPos(pos)
        self.scene.addItem(node)
        self.nodes[nid] = node
        return node

    def _add_edge(self, src, dst, label):
        edge = EdgeItem(self, src, dst, label)
        self.scene.addItem(edge)
        self.edges.append(edge)
        return edge

    def add_node(self, kind):
        sel = [i for i in self.scene.selectedItems() if isinstance(i, NodeItem)]
        anchor = sel[0] if len(sel) == 1 else None
        if anchor is not None and anchor.kind == "end":
            anchor = None
        if anchor is not None:
            outs = [e for e in anchor.edges if e.src is anchor]
            if anchor.kind == "decision" and outs:
                pos = anchor.pos() + QtCore.QPointF(240, anchor.h / 2 + 60)
            else:
                pos = anchor.pos() + QtCore.QPointF(0, anchor.h / 2 + 50 + SIZES[kind][1] / 2)
        else:
            rect = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
            pos = rect.center()
        node = self._add_item(self._next_id, kind, DEFAULT_TEXT[kind], pos)
        self._next_id += 1
        if anchor is not None:
            limit = 2 if anchor.kind == "decision" else 1
            if len([e for e in anchor.edges if e.src is anchor]) < limit:
                self.connect_nodes(anchor, node, record=False)
        self.scene.clearSelection()
        node.setSelected(True)
        self.view.ensureVisible(node)
        self.changed()
        if kind not in ("start", "end"):
            self.edit_node(node)
        return node

    def connect_nodes(self, src, dst, record=True):
        if src.kind == "end":
            self.hint("Z bloku Konec nevede žádná šipka.", error=True)
            return
        outs = [e for e in src.edges if e.src is src]
        if src.kind == "decision":
            if len(outs) >= 2:
                self.hint("Z rozhodnutí vedou jen dvě šipky (ano a ne). Nejdřív jednu smažte.", error=True)
                return
            label = "ne" if outs and outs[0].label == "ano" else ("ano" if outs else "ano")
        else:
            label = ""
            for e in outs:  # z běžného bloku vede jen jedna šipka – stará se nahradí
                self._remove_edge(e)
        self._add_edge(src, dst, label)
        if record:
            self.changed()

    def _remove_edge(self, edge):
        edge.detach()
        if edge in self.edges:
            self.edges.remove(edge)
        self.scene.removeItem(edge)

    def delete_selected(self):
        items = self.scene.selectedItems()
        for item in items:
            if isinstance(item, EdgeItem):
                self._remove_edge(item)
        for item in items:
            if isinstance(item, NodeItem):
                for e in list(item.edges):
                    self._remove_edge(e)
                self.nodes.pop(item.nid, None)
                self.scene.removeItem(item)
        if items:
            self.changed()

    def edit_node(self, node):
        text, ok = QtWidgets.QInputDialog.getMultiLineText(
            self, codegen.TYPE_NAMES[node.kind], HINTS[node.kind], node.text)
        if ok:
            node.text = text.strip()
            node.update()
            self.changed()

    def toggle_label(self, edge):
        if edge.src.kind != "decision":
            return
        for e in edge.src.edges:
            if e.src is edge.src:
                e.label = "ne" if e.label == "ano" else "ano"
                e.update_path()
        self.changed()

    def _repaint_edges(self):
        for e in self.edges:
            e.update()

    # ---- soubory -----------------------------------------------------
    def new_diagram(self, ask=True):
        if ask and len(self.nodes) > 2 and QtWidgets.QMessageBox.question(
                self, "Nový diagram", "Zahodit aktuální diagram?") != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self.from_dict({"nodes": [{"id": 1, "type": "start", "text": "Začátek", "x": 0, "y": 0},
                                  {"id": 2, "type": "end", "text": "Konec", "x": 0, "y": 160}],
                        "edges": [], "input_type": "int"})
        self.path = None
        self._undo = []
        self.changed()
        self.nodes[1].setSelected(True)
        self.view.centerOn(0, 120)
        self.hint()

    def _load_file(self, path):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return False
        self.from_dict(data)
        self._undo = [self.to_dict()]
        QtCore.QTimer.singleShot(0, self.fit)
        return True

    def autosave(self):
        try:
            tmp = self.AUTOSAVE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.to_dict(), fh, ensure_ascii=False)
            os.replace(tmp, self.AUTOSAVE)
        except OSError:
            pass

    def open_dialog(self):
        start = os.path.dirname(self.path) if self.path else portable.DIRS["projects"]
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Otevřít diagram", start, "Vývojový diagram (*.diagram.json *.json)",
            options=dialogs._OPTIONS)
        if path and self._load_file(path):
            self.path = path
            self.changed()

    def save_dialog(self):
        start = self.path or os.path.join(portable.DIRS["projects"], "diagram.diagram.json")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Uložit diagram", start, "Vývojový diagram (*.diagram.json)", options=dialogs._OPTIONS)
        if not path:
            return
        if not path.endswith(".json"):
            path += ".diagram.json"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, ensure_ascii=False, indent=1)
        self.path = path
        self.hint("Diagram uložen: %s" % path)

    def image(self):
        self.scene.clearSelection()
        rect = self.scene.itemsBoundingRect().adjusted(-30, -30, 30, 30)
        img = QtGui.QImage(rect.size().toSize() * 2, QtGui.QImage.Format.Format_ARGB32)
        img.fill(QtGui.QColor(self.colors["bg"]))
        p = QtGui.QPainter(img)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.scene.render(p, QtCore.QRectF(img.rect()), rect)
        p.end()
        return img

    def export_png(self):
        path = dialogs.save_image(self, "Uložit obrázek diagramu",
                                  os.path.join(portable.DIRS["projects"], "diagram.png"))
        if path:
            self.image().save(path)
            self.hint("Obrázek uložen: %s" % path)

    def fit(self):
        if self.nodes:
            self.view.fitInView(self.scene.itemsBoundingRect().adjusted(-60, -60, 60, 60),
                                Qt.AspectRatioMode.KeepAspectRatio)
            if self.view.transform().m11() > 1.2:
                self.view.resetTransform()
                self.view.centerOn(self.scene.itemsBoundingRect().center())

    # ---- převod na kód ---------------------------------------------------
    def hint(self, text=None, error=False):
        if text is None:
            text = ("Vyberte blok a přidejte další – nový se připojí pod něj. Šipky: tažení pravým tlačítkem "
                    "nebo režim Spojit. Dvojklik upraví text, u šipky z rozhodnutí prohodí ano/ne.")
        self.status.setStyleSheet("color: #E04848;" if error else "")
        self.status.setText(text)

    def generate(self):
        data = self.to_dict()
        try:
            code, problems = codegen.generate(data)
        except codegen.DiagramError as exc:
            self.hint(str(exc), error=True)
            return
        except codegen.NotStructured as exc:
            self.hint("Diagram nejde převést automaticky (%s) – program napíše AI." % exc)
            self.ai_requested.emit(codegen.describe(data), "", "")
            return
        if problems:
            for nid in problems:
                self.nodes[nid].problem = True
                self.nodes[nid].update()
            self.hint("Červeně označené bloky obsahují slovní popis – kód doplní AI.")
            self.ai_requested.emit(codegen.describe(data), code, "todo")
            return
        name = os.path.basename(self.path).split(".")[0] + ".py" if self.path else "diagram.py"
        self.code_ready.emit(code, name)
        if self.ai_check.isChecked():
            self.hint("Kód vytvořen okamžitě (%d řádků). AI teď diagram pro jistotu kontroluje…"
                      % code.count("\n"))
            self.ai_requested.emit(codegen.describe(data), code, "check")
        else:
            self.hint("Kód vytvořen okamžitě bez AI (%d řádků)." % code.count("\n"))

    def set_scheme(self, t):
        self.colors = _palette(t)
        self.view.viewport().update()
        for item in list(self.nodes.values()) + self.edges:
            item.update()
        for e in self.edges:
            e.apply_colors()
