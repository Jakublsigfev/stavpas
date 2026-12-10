"""Jednoduché vektorové ikony kreslené v kódu (žádné externí soubory)."""

from .qt import QtCore, QtGui, Qt

_cache = {}

GREEN = "#3DB35A"
RED = "#E04848"
BLUE = "#3B8FD9"
YELLOW = "#E8B339"
GREY = "#9AA5B1"


def _pen(color, width=2.0):
    pen = QtGui.QPen(QtGui.QColor(color))
    pen.setWidthF(width)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _line(p, x1, y1, x2, y2):
    p.drawLine(QtCore.QLineF(x1, y1, x2, y2))


def _triangle(p, x, y, size, color):
    path = QtGui.QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x + size * 0.85, y + size / 2)
    path.lineTo(x, y + size)
    path.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor(color))
    p.drawPath(path)


def _page(p, x, y, w, h, color=GREY):
    p.setPen(_pen(color, 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QtGui.QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x + w - 7, y)
    path.lineTo(x + w, y + 7)
    path.lineTo(x + w, y + h)
    path.lineTo(x, y + h)
    path.closeSubpath()
    p.drawPath(path)
    _line(p, x + w - 7, y, x + w - 7, y + 7)
    _line(p, x + w - 7, y + 7, x + w, y + 7)


def _floppy(p, x, y, s, color=BLUE):
    p.setPen(_pen(color, 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QtCore.QRectF(x, y, s, s), 2, 2)
    p.setBrush(QtGui.QColor(color))
    p.drawRect(QtCore.QRectF(x + s * 0.25, y, s * 0.5, s * 0.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QtCore.QRectF(x + s * 0.2, y + s * 0.55, s * 0.6, s * 0.45))


def _draw(name, p):
    if name == "new":
        _page(p, 7, 4, 18, 24)
        p.setPen(_pen(GREEN, 2.4))
        _line(p, 22, 20, 22, 29)
        _line(p, 18, 24.5, 26, 24.5)
    elif name == "open":
        p.setPen(_pen(YELLOW, 1.8))
        p.setBrush(QtGui.QColor(YELLOW).darker(130))
        path = QtGui.QPainterPath()
        path.moveTo(4, 8)
        path.lineTo(12, 8)
        path.lineTo(14, 11)
        path.lineTo(27, 11)
        path.lineTo(27, 26)
        path.lineTo(4, 26)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "save":
        _floppy(p, 6, 6, 20)
    elif name == "save_all":
        _floppy(p, 10, 3, 18, GREY)
        _floppy(p, 4, 10, 18)
    elif name == "run":
        _triangle(p, 8, 5, 22, GREEN)
    elif name == "run_cell":
        p.setPen(_pen(GREY, 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QtCore.QRectF(3, 6, 14, 20))
        _triangle(p, 14, 9, 15, GREEN)
    elif name == "run_cell_advance":
        p.setPen(_pen(GREY, 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QtCore.QRectF(3, 4, 14, 16))
        _triangle(p, 14, 5, 13, GREEN)
        p.setPen(_pen(GREEN, 2.2))
        _line(p, 10, 23, 10, 30)
        _line(p, 6, 26, 10, 30)
        _line(p, 14, 26, 10, 30)
    elif name == "run_selection":
        p.setPen(_pen(GREY, 2.0))
        for i, w in enumerate((12, 9, 12, 7)):
            _line(p, 3, 8 + i * 5, 3 + w, 8 + i * 5)
        _triangle(p, 16, 9, 14, GREEN)
    elif name == "stop":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(RED))
        p.drawRoundedRect(QtCore.QRectF(7, 7, 18, 18), 3, 3)
    elif name == "clear":
        p.setPen(_pen(GREY, 2.4))
        _line(p, 9, 9, 23, 23)
        _line(p, 23, 9, 9, 23)
    elif name == "folder_up":
        p.setPen(_pen(BLUE, 2.4))
        _line(p, 16, 6, 16, 26)
        _line(p, 8, 14, 16, 6)
        _line(p, 24, 14, 16, 6)
    elif name == "home":
        p.setPen(_pen(BLUE, 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QtGui.QPainterPath()
        path.moveTo(5, 16)
        path.lineTo(16, 6)
        path.lineTo(27, 16)
        p.drawPath(path)
        p.drawRect(QtCore.QRectF(9, 15, 14, 12))
    elif name == "find":
        p.setPen(_pen(GREY, 2.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QtCore.QRectF(5, 5, 15, 15))
        _line(p, 18, 18, 27, 27)
    elif name == "app":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor("#0F172A"))
        p.drawRoundedRect(QtCore.QRectF(1, 1, 30, 30), 7, 7)
        p.setPen(_pen("#34D399", 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QtGui.QPainterPath()
        path.moveTo(16, 6)
        path.lineTo(6, 14)
        path.lineTo(6, 26)
        path.lineTo(26, 26)
        path.lineTo(26, 14)
        path.closeSubpath()
        p.drawPath(path)
        _line(p, 12, 26, 12, 18)
        _line(p, 12, 18, 20, 18)
        _line(p, 20, 18, 20, 26)


def icon(name):
    if name not in _cache:
        pix = QtGui.QPixmap(64, 64)
        pix.fill(Qt.GlobalColor.transparent)
        p = QtGui.QPainter(pix)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.scale(2, 2)
        _draw(name, p)
        p.end()
        _cache[name] = QtGui.QIcon(pix)
    return _cache[name]
