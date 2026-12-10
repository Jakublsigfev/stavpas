"""Postranní panely jako ve Spyderu: Průzkumník proměnných, Nápověda, Grafy,
Soubory, Historie a Log."""

import datetime
import html
import inspect
import logging
import os
import re
import sys
import types
import uuid

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal, QFileSystemModel
from . import portable, dialogs, icons
from .editor import monospace_font

TEXT_EXT = {".py", ".pyw", ".txt", ".md", ".csv", ".json", ".ini", ".cfg", ".toml", ".bat", ".log", ".xml"}


def _tool_button(icon_name, tip, slot, text=None):
    b = QtWidgets.QToolButton()
    if icon_name:
        b.setIcon(icons.icon(icon_name))
    if text:
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if icon_name
                             else Qt.ToolButtonStyle.ToolButtonTextOnly)
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.clicked.connect(slot)
    return b


def _toolbar(*widgets):
    bar = QtWidgets.QHBoxLayout()
    bar.setContentsMargins(4, 2, 4, 2)
    bar.setSpacing(2)
    for w in widgets:
        if w is None:
            bar.addStretch(1)
        else:
            bar.addWidget(w)
    return bar


# ---------------------------------------------------------------------------
class VariableExplorer(QtWidgets.QWidget):
    """Tabulka proměnných z jmenného prostoru konzole."""

    reset_requested = Signal()

    TYPE_COLORS = {
        "int": "#4EA05E", "float": "#4EA05E", "complex": "#4EA05E", "bool": "#B8A13A",
        "str": "#A05EA0", "list": "#C08D3A", "tuple": "#8F7AC0", "dict": "#3A8FC0",
        "set": "#3AB0A0", "ndarray": "#C05E5E", "DataFrame": "#5E7AC0", "Series": "#5E9AC0",
    }

    def __init__(self, namespace_getter, parent=None):
        super().__init__(parent)
        self._get_ns = namespace_getter
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText("Filtrovat proměnné…")
        self.filter.textChanged.connect(self.refresh)
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Název", "Typ", "Velikost", "Hodnota"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSortingEnabled(True)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for i, w in enumerate((110, 80, 70)):
            self.table.setColumnWidth(i, w)
        self.table.cellDoubleClicked.connect(self._show_value)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(_toolbar(self.filter,
                                  _tool_button("clear", "Odstranit všechny proměnné", self._ask_reset),
                                  ))
        layout.addWidget(self.table)

    @staticmethod
    def _visible(name, value):
        if name.startswith("_"):
            return False
        return not isinstance(value, (types.ModuleType, types.FunctionType, types.BuiltinFunctionType,
                                      types.MethodType, type))

    @staticmethod
    def _describe(value):
        shape = getattr(value, "shape", None)
        if isinstance(shape, tuple):
            size = "(" + ", ".join(str(s) for s in shape) + ")"
        else:
            try:
                size = str(len(value))
            except Exception:
                size = "1"
        try:
            text = repr(value)
        except Exception as exc:
            text = "<chyba repr: %s>" % exc
        text = " ".join(text.split())
        if len(text) > 300:
            text = text[:300] + " …"
        return size, text

    def refresh(self):
        ns = self._get_ns()
        flt = self.filter.text().lower()
        rows = [(k, v) for k, v in ns.items() if self._visible(k, v) and flt in k.lower()]
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for r, (name, value) in enumerate(sorted(rows, key=lambda kv: kv[0].lower())):
            tname = type(value).__name__
            size, text = self._describe(value)
            for c, val in enumerate((name, tname, size, text)):
                item = QtWidgets.QTableWidgetItem(val)
                if c == 1 and tname in self.TYPE_COLORS:
                    color = QtGui.QColor(self.TYPE_COLORS[tname])
                    color.setAlpha(70)
                    item.setBackground(color)
                item.setToolTip(val[:2000])
                self.table.setItem(r, c, item)
        self.table.setSortingEnabled(True)

    def _show_value(self, row, _col):
        name = self.table.item(row, 0).text()
        value = self._get_ns().get(name)
        import pprint
        try:
            text = pprint.pformat(value, width=100)
        except Exception as exc:
            text = str(exc)
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("%s – %s" % (name, type(value).__name__))
        dlg.resize(640, 420)
        view = QtWidgets.QPlainTextEdit(text[:2_000_000])
        view.setReadOnly(True)
        view.setFont(monospace_font())
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(view)
        dlg.exec()

    def _ask_reset(self):
        if QtWidgets.QMessageBox.question(self, "Odstranit proměnné",
                                          "Opravdu odstranit všechny proměnné z konzole?") \
                == QtWidgets.QMessageBox.StandardButton.Yes:
            self.reset_requested.emit()


# ---------------------------------------------------------------------------
class HelpPane(QtWidgets.QWidget):
    """Nápověda k objektu (Ctrl+I v editoru nebo konzoli)."""

    NAME_RE = re.compile(r"^[A-Za-z_][\w]*(\.[A-Za-z_][\w]*)*$")

    def __init__(self, namespace_getter, parent=None):
        super().__init__(parent)
        self._get_ns = namespace_getter
        self.obj = QtWidgets.QLineEdit()
        self.obj.setPlaceholderText("Objekt, např. print, os.path.join, numpy.linspace")
        self.obj.returnPressed.connect(lambda: self.show_help(self.obj.text()))
        self.view = QtWidgets.QTextBrowser()
        self.view.setOpenExternalLinks(False)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(_toolbar(QtWidgets.QLabel("Objekt:"), self.obj))
        layout.addWidget(self.view)
        self.welcome()

    def welcome(self):
        self.view.setHtml(
            "<h3>Nápověda</h3><p>Nápovědu k objektu zobrazíte tak, že v editoru nebo v konzoli "
            "umístíte kurzor na jeho název a stisknete <b>Ctrl+I</b>, nebo název napíšete do pole "
            "<i>Objekt</i> nahoře.</p>")

    def _resolve(self, name):
        if not self.NAME_RE.match(name):
            raise LookupError(name)
        parts = name.split(".")
        ns = self._get_ns()
        import builtins
        import importlib
        if parts[0] in ns:
            obj = ns[parts[0]]
        elif hasattr(builtins, parts[0]):
            obj = getattr(builtins, parts[0])
        else:
            obj = None
            for i in range(len(parts), 0, -1):
                try:
                    obj = importlib.import_module(".".join(parts[:i]))
                    parts = [".".join(parts[:i])] + parts[i:]
                    break
                except Exception:
                    continue
            if obj is None:
                raise LookupError(name)
        for attr in parts[1:]:
            obj = getattr(obj, attr)
        return obj

    def show_help(self, name):
        name = (name or "").strip()
        if not name:
            return
        self.obj.setText(name)
        try:
            obj = self._resolve(name)
        except Exception:
            self.view.setHtml("<h3>%s</h3><p>Objekt nebyl nalezen. Pokud jde o proměnnou, nejdřív spusťte "
                              "kód, který ji vytvoří.</p>" % html.escape(name))
            return
        try:
            sig = str(inspect.signature(obj))
        except (TypeError, ValueError):
            sig = ""
        doc = inspect.getdoc(obj) or "(bez dokumentace)"
        kind = type(obj).__name__
        self.view.setHtml(
            "<h3 style='margin-bottom:2px'>%s<span style='font-weight:normal'>%s</span></h3>"
            "<p style='color:gray;margin-top:0'>Typ: %s</p><pre style='white-space:pre-wrap'>%s</pre>"
            % (html.escape(name), html.escape(sig), html.escape(kind), html.escape(doc)))


# ---------------------------------------------------------------------------
class PlotsPane(QtWidgets.QWidget):
    """Grafy z matplotlibu – po každém spuštění se zachytí otevřené obrázky."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.images = []
        self.label = QtWidgets.QLabel("Zatím žádné grafy.\nVykreslete graf pomocí matplotlib (plt.plot …).")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.label)
        self.thumbs = QtWidgets.QListWidget()
        self.thumbs.setViewMode(QtWidgets.QListView.ViewMode.IconMode)
        self.thumbs.setFlow(QtWidgets.QListView.Flow.LeftToRight)
        self.thumbs.setWrapping(False)
        self.thumbs.setIconSize(QtCore.QSize(72, 54))
        self.thumbs.setFixedHeight(80)
        self.thumbs.currentRowChanged.connect(self._show)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(_toolbar(_tool_button("save", "Uložit graf jako PNG", self.save_current),
                                  _tool_button("clear", "Smazat všechny grafy", self.clear_all), None))
        layout.addWidget(self.scroll, 1)
        layout.addWidget(self.thumbs)

    def capture(self):
        """Uloží otevřené obrázky matplotlibu (do data/tmp na flashce) a zavře je."""
        plt = sys.modules.get("matplotlib.pyplot")
        if plt is None:
            return 0
        count = 0
        for num in plt.get_fignums():
            fig = plt.figure(num)
            path = os.path.join(portable.DIRS["tmp"], "graf_%s.png" % uuid.uuid4().hex[:8])
            try:
                fig.savefig(path, dpi=110, bbox_inches="tight")
            except Exception as exc:
                logging.getLogger("stavpas").warning("Graf se nepodařilo uložit: %s", exc)
                continue
            self.images.append(path)
            item = QtWidgets.QListWidgetItem(QtGui.QIcon(path), "")
            self.thumbs.addItem(item)
            count += 1
        plt.close("all")
        if count:
            self.thumbs.setCurrentRow(self.thumbs.count() - 1)
        return count

    def _show(self, row):
        if 0 <= row < len(self.images):
            self._pixmap = QtGui.QPixmap(self.images[row])
            self._fit()

    def _fit(self):
        """Graf se zmenší na šířku panelu (nikdy nezvětšuje)."""
        pix = getattr(self, "_pixmap", None)
        if pix is None or pix.isNull():
            return
        avail = self.scroll.viewport().size() - QtCore.QSize(8, 8)
        if pix.width() > avail.width() or pix.height() > avail.height():
            pix = pix.scaled(avail, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        self.label.setPixmap(pix)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def save_current(self):
        row = self.thumbs.currentRow()
        if not 0 <= row < len(self.images):
            return
        path = dialogs.save_image(self, "Uložit graf", os.path.join(os.getcwd(), "graf.png"))
        if path:
            import shutil
            shutil.copyfile(self.images[row], path)

    def clear_all(self):
        self.thumbs.clear()
        for p in self.images:
            try:
                os.remove(p)
            except OSError:
                pass
        self.images = []
        self._pixmap = None
        self.label.setPixmap(QtGui.QPixmap())
        self.label.setText("Zatím žádné grafy.")


# ---------------------------------------------------------------------------
class FilesPane(QtWidgets.QWidget):
    """Průzkumník souborů – výchozí kořen je složka projektů na flashce."""

    open_requested = Signal(str)

    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.view = QtWidgets.QTreeView()
        self.view.setModel(self.model)
        self.view.setHeaderHidden(False)
        for col in (1, 2):
            self.view.hideColumn(col)
        self.view.setColumnWidth(0, 220)
        self.view.doubleClicked.connect(self._open)
        self.path_label = QtWidgets.QLabel()
        self.path_label.setObjectName("paneHint")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(_toolbar(
            _tool_button("folder_up", "O složku výš", self.go_up),
            _tool_button("home", "Projekty na flashce", lambda: self.set_root(portable.DIRS["projects"])),
            _tool_button("open", "Zvolit složku…", self.choose), None))
        layout.addWidget(self.path_label)
        layout.addWidget(self.view)
        self.set_root(root)

    def set_root(self, path):
        if not os.path.isdir(path):
            path = portable.DIRS["projects"]
        self.root = path
        self.view.setRootIndex(self.model.setRootPath(path))
        self.path_label.setText(path)
        self.path_label.setToolTip(path)

    def go_up(self):
        parent = os.path.dirname(self.root.rstrip("\\/"))
        if parent and parent != self.root:
            self.set_root(parent)

    def choose(self):
        path = dialogs.choose_dir(self, "Zvolit složku", self.root)
        if path:
            self.set_root(path)

    def _open(self, index):
        path = self.model.filePath(index)
        if os.path.isdir(path):
            self.set_root(path)
        elif os.path.splitext(path)[1].lower() in TEXT_EXT:
            self.open_requested.emit(path)


# ---------------------------------------------------------------------------
class HistoryPane(QtWidgets.QPlainTextEdit):
    """Historie příkazů konzole, ukládá se do data/historie.py na flashce."""

    MAX_LINES = 2000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setFont(monospace_font())
        try:
            with open(portable.HISTORY_FILE, encoding="utf-8") as fh:
                lines = fh.read().splitlines()[-self.MAX_LINES:]
            self.setPlainText("\n".join(lines))
        except OSError:
            pass
        self.add("\n## ---(%s)---" % datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S"))

    def add(self, text):
        self.appendPlainText(text)
        try:
            with open(portable.HISTORY_FILE, "a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError:
            pass
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def trim_file(self):
        """Při ukončení zkrátí soubor historie na posledních MAX_LINES řádků."""
        try:
            with open(portable.HISTORY_FILE, encoding="utf-8") as fh:
                lines = fh.read().splitlines()
            if len(lines) > self.MAX_LINES:
                with open(portable.HISTORY_FILE, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(lines[-self.MAX_LINES:]) + "\n")
        except OSError:
            pass


# ---------------------------------------------------------------------------
class _LogEmitter(QtCore.QObject):
    record = Signal(str, int)


class QtLogHandler(logging.Handler):
    """Posílá záznamy logu do panelu Log (bezpečně i z jiných vláken)."""

    def __init__(self):
        super().__init__()
        self.emitter = _LogEmitter()
        self.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%H:%M:%S"))

    def emit(self, record):
        try:
            self.emitter.record.emit(self.format(record), record.levelno)
        except Exception:
            pass


class LogPane(QtWidgets.QPlainTextEdit):
    COLORS = {logging.DEBUG: "#8A99A6", logging.INFO: None, logging.WARNING: "#E8B339",
              logging.ERROR: "#FF6B68", logging.CRITICAL: "#FF6B68"}

    def __init__(self, handler, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
        self.setFont(monospace_font(9))
        handler.emitter.record.connect(self.add)

    def add(self, text, level):
        fmt = QtGui.QTextCharFormat()
        color = self.COLORS.get(level)
        if color:
            fmt.setForeground(QtGui.QColor(color))
        c = self.textCursor()
        c.movePosition(QtGui.QTextCursor.MoveOperation.End)
        if not self.document().isEmpty():
            c.insertText("\n")
        c.insertText(text, fmt)
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())
