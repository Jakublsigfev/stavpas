"""Editor kódu: zvýraznění syntaxe Pythonu, čísla řádků, buňky # %% jako ve Spyderu."""

import builtins
import keyword
import os
import re
import uuid
import json

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from . import portable, dialogs

CELL_RE = re.compile(r"^\s*#\s*(%%|In\[\d*\])")


def monospace_font(size=10):
    font = QtGui.QFont()
    for family in ("Consolas", "Cascadia Mono", "DejaVu Sans Mono", "Courier New"):
        if family in QtGui.QFontDatabase.families():
            font = QtGui.QFont(family)
            break
    else:
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
    font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
    font.setPointSize(size)
    return font


def _fmt(color, bold=False, italic=False):
    f = QtGui.QTextCharFormat()
    f.setForeground(QtGui.QColor(color))
    if bold:
        f.setFontWeight(QtGui.QFont.Weight.Bold)
    f.setFontItalic(italic)
    return f


class PythonHighlighter(QtGui.QSyntaxHighlighter):
    KEYWORDS = keyword.kwlist + list(getattr(keyword, "softkwlist", []))
    BUILTINS = [n for n in dir(builtins) if not n.startswith("_") and n not in keyword.kwlist]

    def __init__(self, document, scheme):
        super().__init__(document)
        self.set_scheme(scheme)

    def set_scheme(self, t):
        self.formats = {
            "keyword": _fmt(t["keyword"], bold=True),
            "builtin": _fmt(t["builtin"]),
            "definition": _fmt(t["definition"], bold=True),
            "comment": _fmt(t["comment"], italic=True),
            "cell": _fmt(t["comment"], bold=True),
            "string": _fmt(t["string"]),
            "number": _fmt(t["number"]),
            "instance": _fmt(t["instance"], italic=True),
            "decorator": _fmt(t["decorator"]),
        }
        self.rules = [
            (re.compile(r"\b(%s)\b" % "|".join(self.KEYWORDS)), 0, "keyword"),
            (re.compile(r"\b(%s)\b" % "|".join(self.BUILTINS)), 0, "builtin"),
            (re.compile(r"\b(self|cls)\b"), 0, "instance"),
            (re.compile(r"\b(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+|"
                        r"\d[\d_]*\.?[\d_]*(?:[eE][+-]?\d+)?[jJ]?)\b"), 0, "number"),
            (re.compile(r"\b(?:def|class)\s+(\w+)"), 1, "definition"),
            (re.compile(r"^\s*@[\w.]+"), 0, "decorator"),
        ]
        self.rehighlight()

    def highlightBlock(self, text):
        for pattern, group, name in self.rules:
            for m in pattern.finditer(text):
                self.setFormat(m.start(group), m.end(group) - m.start(group), self.formats[name])

        # Řetězce a komentáře (včetně víceřádkových ''' / """).
        n = len(text)
        i = 0
        string_fmt = self.formats["string"]
        state = self.previousBlockState()
        self.setCurrentBlockState(0)
        if state in (1, 2):
            delim = "'''" if state == 1 else '"""'
            end = text.find(delim)
            if end == -1:
                self.setFormat(0, n, string_fmt)
                self.setCurrentBlockState(state)
                return
            self.setFormat(0, end + 3, string_fmt)
            i = end + 3
        while i < n:
            c = text[i]
            if c == "#":
                name = "cell" if CELL_RE.match(text) else "comment"
                self.setFormat(i, n - i, self.formats[name])
                break
            if c in "'\"":
                triple = text[i:i + 3]
                if triple in ("'''", '"""'):
                    end = text.find(triple, i + 3)
                    if end == -1:
                        self.setFormat(i, n - i, string_fmt)
                        self.setCurrentBlockState(1 if triple == "'''" else 2)
                        return
                    self.setFormat(i, end + 3 - i, string_fmt)
                    i = end + 3
                    continue
                j = i + 1
                while j < n:
                    if text[j] == "\\":
                        j += 2
                        continue
                    if text[j] == c:
                        break
                    j += 1
                self.setFormat(i, min(j + 1, n) - i, string_fmt)
                i = j + 1
                continue
            i += 1


class _LineNumberArea(QtWidgets.QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QtCore.QSize(self.editor.line_number_width(), 0)

    def paintEvent(self, event):
        self.editor.paint_line_numbers(event)


class CodeEditor(QtWidgets.QPlainTextEdit):
    cursor_moved = Signal(int, int)

    def __init__(self, scheme, font_size=10, parent=None):
        super().__init__(parent)
        self.scheme = scheme
        self.setFont(monospace_font(font_size))
        self.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))
        self.line_area = _LineNumberArea(self)
        self.highlighter = PythonHighlighter(self.document(), scheme)
        self.blockCountChanged.connect(self._update_margin)
        self.updateRequest.connect(self._update_line_area)
        self.cursorPositionChanged.connect(self._on_cursor)
        self._update_margin()
        self.set_scheme(scheme)

    # ---- vzhled -------------------------------------------------------
    def set_scheme(self, t):
        self.scheme = t
        self.setStyleSheet("QPlainTextEdit {{ background: {ed_bg}; color: {ed_text}; "
                           "selection-background-color: {selection}; border: none; }}".format(**t))
        self.highlighter.set_scheme(t)
        self._highlight_current_line()
        self.line_area.update()

    def line_number_width(self):
        digits = max(3, len(str(self.blockCount())))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_margin(self, *_):
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)

    def _update_line_area(self, rect, dy):
        if dy:
            self.line_area.scroll(0, dy)
        else:
            self.line_area.update(0, rect.y(), self.line_area.width(), rect.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_area.setGeometry(QtCore.QRect(cr.left(), cr.top(), self.line_number_width(), cr.height()))

    def paint_line_numbers(self, event):
        t = self.scheme
        p = QtGui.QPainter(self.line_area)
        p.fillRect(event.rect(), QtGui.QColor(t["ed_side"]))
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        current = self.textCursor().blockNumber()
        h = self.fontMetrics().height()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                color = t["ed_text"] if number == current else t["ed_side_text"]
                p.setPen(QtGui.QColor(color))
                p.drawText(0, top, self.line_area.width() - 6, h,
                           Qt.AlignmentFlag.AlignRight, str(number + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            number += 1
        p.end()

    def paintEvent(self, event):
        super().paintEvent(event)
        # Oddělovače buněk "# %%" jako ve Spyderu.
        p = QtGui.QPainter(self.viewport())
        p.setPen(QtGui.QPen(QtGui.QColor(self.scheme["ed_cell_line"]), 1))
        block = self.firstVisibleBlock()
        offset = self.contentOffset()
        while block.isValid():
            geo = self.blockBoundingGeometry(block).translated(offset)
            if geo.top() > event.rect().bottom():
                break
            if CELL_RE.match(block.text()):
                y = int(geo.top())
                p.drawLine(0, y, self.viewport().width(), y)
            block = block.next()
        p.end()

    def _highlight_current_line(self):
        sel = QtWidgets.QTextEdit.ExtraSelection()
        sel.format.setBackground(QtGui.QColor(self.scheme["ed_current_line"]))
        sel.format.setProperty(QtGui.QTextFormat.Property.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        self.setExtraSelections([sel])

    def _on_cursor(self):
        self._highlight_current_line()
        c = self.textCursor()
        self.cursor_moved.emit(c.blockNumber() + 1, c.positionInBlock() + 1)

    # ---- psaní --------------------------------------------------------
    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        cursor = self.textCursor()
        if key == Qt.Key.Key_Tab and not mods & Qt.KeyboardModifier.ControlModifier:
            if cursor.hasSelection():
                self.indent_selection(1)
            else:
                cursor.insertText(" " * (4 - cursor.positionInBlock() % 4))
            return
        if key == Qt.Key.Key_Backtab:
            self.indent_selection(-1)
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not mods & (
                Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier):
            line = cursor.block().text()[:cursor.positionInBlock()]
            indent = len(line) - len(line.lstrip(" "))
            stripped = line.split("#")[0].rstrip()
            if stripped.endswith(":"):
                indent += 4
            elif stripped.split(" ")[-1:] and stripped.lstrip().split(" ")[0] in (
                    "return", "pass", "break", "continue", "raise"):
                indent = max(0, indent - 4)
            cursor.insertText("\n" + " " * indent)
            self.ensureCursorVisible()
            return
        if key == Qt.Key.Key_Backspace and not cursor.hasSelection():
            before = cursor.block().text()[:cursor.positionInBlock()]
            if before and not before.strip(" ") and len(before) % 4 == 0:
                for _ in range(4):
                    cursor.deletePreviousChar()
                return
        super().keyPressEvent(event)

    def _selected_blocks(self):
        c = self.textCursor()
        doc = self.document()
        start = doc.findBlock(c.selectionStart()).blockNumber()
        end_pos = c.selectionEnd()
        end_block = doc.findBlock(end_pos)
        end = end_block.blockNumber()
        if c.hasSelection() and end_pos == end_block.position() and end > start:
            end -= 1
        return start, end

    def indent_selection(self, direction):
        start, end = self._selected_blocks()
        c = self.textCursor()
        c.beginEditBlock()
        for n in range(start, end + 1):
            block = self.document().findBlockByNumber(n)
            bc = QtGui.QTextCursor(block)
            if direction > 0:
                bc.insertText("    ")
            else:
                text = block.text()
                remove = min(4, len(text) - len(text.lstrip(" ")))
                for _ in range(remove):
                    bc.deleteChar()
        c.endEditBlock()

    def toggle_comment(self):
        start, end = self._selected_blocks()
        blocks = [self.document().findBlockByNumber(n) for n in range(start, end + 1)]
        texts = [b.text() for b in blocks if b.text().strip()]
        uncomment = texts and all(t.lstrip().startswith("#") for t in texts)
        c = self.textCursor()
        c.beginEditBlock()
        for b in blocks:
            text = b.text()
            if not text.strip():
                continue
            bc = QtGui.QTextCursor(b)
            indent = len(text) - len(text.lstrip())
            bc.setPosition(b.position() + indent)
            if uncomment:
                n = 2 if text.lstrip().startswith("# ") else 1
                for _ in range(n):
                    bc.deleteChar()
            else:
                bc.insertText("# ")
        c.endEditBlock()

    # ---- kód ke spuštění -------------------------------------------------
    def current_cell(self):
        """Vrátí (první_řádek, poslední_řádek, text) aktuální buňky # %%."""
        doc = self.document()
        cur = self.textCursor().blockNumber()
        start = cur
        while start > 0 and not CELL_RE.match(doc.findBlockByNumber(start).text()):
            start -= 1
        end = cur + 1
        while end < doc.blockCount() and not CELL_RE.match(doc.findBlockByNumber(end).text()):
            end += 1
        lines = [doc.findBlockByNumber(n).text() for n in range(start, end)]
        return start, end - 1, "\n".join(lines)

    def goto_line(self, number):
        block = self.document().findBlockByNumber(max(0, number))
        c = QtGui.QTextCursor(block)
        self.setTextCursor(c)
        self.centerCursor()

    def selection_or_line(self):
        c = self.textCursor()
        if c.hasSelection():
            return c.selection().toPlainText()
        text = c.block().text()
        if c.block().next().isValid():
            self.moveCursor(QtGui.QTextCursor.MoveOperation.NextBlock)
        return text

    def word_under_cursor(self):
        c = self.textCursor()
        if c.hasSelection():
            return c.selectedText().strip()
        block = c.block().text()
        pos = c.positionInBlock()
        left = re.search(r"[\w.]*$", block[:pos]).group(0)
        right = re.match(r"\w*", block[pos:]).group(0)
        return (left + right).strip(".")


class EditorTab(CodeEditor):
    def __init__(self, scheme, font_size, path=None, title=None, encoding="utf-8"):
        super().__init__(scheme, font_size)
        self.path = path
        self.title = title
        self.encoding = encoding
        self.autosave_id = uuid.uuid4().hex[:12]

    def display_name(self):
        return os.path.basename(self.path) if self.path else self.title


def read_text(path):
    """Načte soubor; zkusí UTF-8, pak Windows-1250 (české Windows)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            return raw.decode(enc), ("utf-8" if enc == "utf-8-sig" else enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace"), "utf-8"


class EditorStack(QtWidgets.QWidget):
    """Panel Editor: záložky souborů + vyhledávací lišta."""

    cursor_moved = Signal(int, int)
    file_changed = Signal(object)  # EditorTab nebo None

    def __init__(self, settings, scheme, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.scheme = scheme
        self._untitled = 0
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_current)

        self.find_bar = QtWidgets.QWidget()
        fl = QtWidgets.QHBoxLayout(self.find_bar)
        fl.setContentsMargins(4, 2, 4, 2)
        self.find_edit = QtWidgets.QLineEdit()
        self.find_edit.setPlaceholderText("Hledat…")
        self.find_edit.returnPressed.connect(lambda: self.find(forward=True))
        self.find_case = QtWidgets.QCheckBox("Aa")
        self.find_case.setToolTip("Rozlišovat velká a malá písmena")
        prev_btn = QtWidgets.QPushButton("Předchozí")
        prev_btn.clicked.connect(lambda: self.find(forward=False))
        next_btn = QtWidgets.QPushButton("Další")
        next_btn.clicked.connect(lambda: self.find(forward=True))
        close_btn = QtWidgets.QToolButton()
        close_btn.setText("✕")
        close_btn.clicked.connect(self.find_bar.hide)
        for w in (QtWidgets.QLabel("Hledat:"), self.find_edit, self.find_case, prev_btn, next_btn, close_btn):
            fl.addWidget(w)
        self.find_bar.hide()

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.tabs)
        layout.addWidget(self.find_bar)

    # ---- záložky ------------------------------------------------------
    def current(self):
        return self.tabs.currentWidget()

    def editors(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def _add(self, ed, text=""):
        ed.setPlainText(text)
        ed.document().setModified(False)
        ed.document().modificationChanged.connect(lambda _m, e=ed: self._refresh_title(e))
        ed.cursor_moved.connect(self.cursor_moved)
        idx = self.tabs.addTab(ed, ed.display_name())
        self.tabs.setTabToolTip(idx, ed.path or ed.title)
        self.tabs.setCurrentIndex(idx)
        ed.setFocus()
        return ed

    def new_file(self, text=None, title=None):
        self._untitled += 1
        if title:
            existing = {e.display_name() for e in self.editors()}
            base, ext = os.path.splitext(title)
            n = 1
            while title in existing:
                n += 1
                title = "%s_%d%s" % (base, n, ext)
        else:
            title = "bez_nazvu%d.py" % self._untitled
        if text is None:
            text = ('# -*- coding: utf-8 -*-\n"""\nVytvořeno v Stavpas Studio.\n"""\n\n'
                    "# %% Buňka 1\nprint(\"Ahoj z flashky!\")\n")
        ed = EditorTab(self.scheme, self.settings.get("font_size", 10), title=title)
        return self._add(ed, text)

    def open_file(self, path):
        path = os.path.abspath(path)
        for i, ed in enumerate(self.editors()):
            if ed.path and os.path.normcase(ed.path) == os.path.normcase(path):
                self.tabs.setCurrentIndex(i)
                return ed
        text, enc = read_text(path)
        ed = EditorTab(self.scheme, self.settings.get("font_size", 10), path=path, encoding=enc)
        self._add(ed, text)
        self._remember_recent(path)
        return ed

    def open_dialog(self):
        start = os.path.dirname(self.current().path) if self.current() and self.current().path else os.getcwd()
        paths = dialogs.open_files(self, "Otevřít soubor", start)
        for p in paths:
            self.open_file(p)

    def _remember_recent(self, path):
        recent = [p for p in self.settings.get("recent_files", []) if p != path]
        recent.insert(0, path)
        self.settings.set("recent_files", recent[:15])

    def _refresh_title(self, ed):
        i = self.tabs.indexOf(ed)
        if i >= 0:
            mark = "*" if ed.document().isModified() else ""
            self.tabs.setTabText(i, ed.display_name() + mark)
            self.tabs.setTabToolTip(i, ed.path or ed.title)
        if ed is self.current():
            self.file_changed.emit(ed)

    def _on_current(self, _i):
        self.file_changed.emit(self.current())
        ed = self.current()
        if ed:
            c = ed.textCursor()
            self.cursor_moved.emit(c.blockNumber() + 1, c.positionInBlock() + 1)

    def save(self, ed=None):
        ed = ed or self.current()
        if ed is None:
            return False
        if not ed.path:
            return self.save_as(ed)
        try:
            with open(ed.path, "w", encoding=ed.encoding, newline="") as fh:
                fh.write(ed.toPlainText().replace("\n", os.linesep))
        except (OSError, UnicodeEncodeError) as exc:
            QtWidgets.QMessageBox.critical(self, "Uložení selhalo", "%s\n\n%s" % (ed.path, exc))
            return False
        ed.document().setModified(False)
        self._discard_autosave(ed)
        self._refresh_title(ed)
        return True

    def save_as(self, ed=None):
        ed = ed or self.current()
        if ed is None:
            return False
        start = ed.path or os.path.join(os.getcwd(), ed.title)
        path = dialogs.save_file(self, "Uložit jako", start)
        if not path:
            return False
        ed.path = os.path.abspath(path)
        self._remember_recent(ed.path)
        return self.save(ed)

    def save_all(self):
        for ed in self.editors():
            if ed.document().isModified():
                self.save(ed)

    def close_tab(self, index=None):
        if index is None:
            index = self.tabs.currentIndex()
        ed = self.tabs.widget(index)
        if ed is None:
            return True
        if ed.document().isModified():
            btn = QtWidgets.QMessageBox.question(
                self, "Neuložené změny", "Soubor %s obsahuje neuložené změny.\nUložit?" % ed.display_name(),
                QtWidgets.QMessageBox.StandardButton.Save | QtWidgets.QMessageBox.StandardButton.Discard
                | QtWidgets.QMessageBox.StandardButton.Cancel)
            if btn == QtWidgets.QMessageBox.StandardButton.Cancel:
                return False
            if btn == QtWidgets.QMessageBox.StandardButton.Save and not self.save(ed):
                return False
        self._discard_autosave(ed)
        self.tabs.removeTab(index)
        ed.deleteLater()
        if self.tabs.count() == 0:
            self.new_file()
        return True

    # ---- hledání ------------------------------------------------------
    def show_find(self):
        ed = self.current()
        if ed and ed.textCursor().hasSelection():
            self.find_edit.setText(ed.textCursor().selectedText())
        self.find_bar.show()
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def find(self, forward=True):
        ed = self.current()
        text = self.find_edit.text()
        if not ed or not text:
            return
        flags = QtGui.QTextDocument.FindFlag(0)
        if not forward:
            flags |= QtGui.QTextDocument.FindFlag.FindBackward
        if self.find_case.isChecked():
            flags |= QtGui.QTextDocument.FindFlag.FindCaseSensitively
        if not ed.find(text, flags):
            c = ed.textCursor()
            c.movePosition(QtGui.QTextCursor.MoveOperation.Start if forward
                           else QtGui.QTextCursor.MoveOperation.End)
            ed.setTextCursor(c)
            ed.find(text, flags)

    # ---- rozpracované soubory (autosave na flashku) ----------------------
    def _autosave_path(self, ed):
        return os.path.join(portable.DIRS["autosave"], ed.autosave_id + ".py")

    def _discard_autosave(self, ed):
        try:
            os.remove(self._autosave_path(ed))
        except OSError:
            pass

    def save_session(self):
        """Uloží seznam otevřených souborů a neuložený obsah do data/rozpracovane."""
        entries = []
        for ed in self.editors():
            entry = {"id": ed.autosave_id, "path": ed.path, "title": ed.title,
                     "encoding": ed.encoding, "line": ed.textCursor().blockNumber(),
                     "modified": ed.document().isModified()}
            if entry["modified"] or not ed.path:
                with open(self._autosave_path(ed), "w", encoding="utf-8") as fh:
                    fh.write(ed.toPlainText())
            entries.append(entry)
        index = os.path.join(portable.DIRS["autosave"], "index.json")
        with open(index + ".tmp", "w", encoding="utf-8") as fh:
            json.dump({"files": entries, "current": self.tabs.currentIndex()}, fh, ensure_ascii=False, indent=1)
        os.replace(index + ".tmp", index)
        # Smaže osiřelé zálohy.
        keep = {e["id"] + ".py" for e in entries} | {"index.json"}
        for name in os.listdir(portable.DIRS["autosave"]):
            if name not in keep:
                try:
                    os.remove(os.path.join(portable.DIRS["autosave"], name))
                except OSError:
                    pass

    def restore_session(self):
        index = os.path.join(portable.DIRS["autosave"], "index.json")
        try:
            with open(index, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return False
        for entry in data.get("files", []):
            backup = os.path.join(portable.DIRS["autosave"], entry["id"] + ".py")
            text = None
            if os.path.exists(backup):
                with open(backup, encoding="utf-8") as fh:
                    text = fh.read()
            if text is None and entry.get("path") and os.path.exists(entry["path"]):
                ed = self.open_file(entry["path"])
            elif text is not None:
                if entry.get("path"):
                    ed = EditorTab(self.scheme, self.settings.get("font_size", 10), path=entry["path"],
                                   encoding=entry.get("encoding", "utf-8"))
                else:
                    self._untitled += 1
                    ed = EditorTab(self.scheme, self.settings.get("font_size", 10),
                                   title=entry.get("title") or "bez_nazvu%d.py" % self._untitled)
                ed.autosave_id = entry["id"]
                self._add(ed, text)
                if entry.get("modified", True):
                    ed.document().setModified(True)
            else:
                continue
            ed.goto_line(entry.get("line", 0))
        if self.tabs.count():
            self.tabs.setCurrentIndex(min(data.get("current", 0), self.tabs.count() - 1))
            return True
        return False

    def set_scheme(self, scheme):
        self.scheme = scheme
        for ed in self.editors():
            ed.set_scheme(scheme)
