"""Hlavní okno s rozložením jako Spyder:

    +-------------------------+----------------------------------+
    |                         | Nápověda | Proměnné | Grafy | Soubory |
    |        Editor           +----------------------------------+
    |                         | Konzole | Historie | Log          |
    +-------------------------+----------------------------------+
"""

import logging
import logging.handlers
import os
import sys

from .qt import QtCore, QtGui, QtWidgets, Qt, QAction, API
from . import APP_NAME, APP_VERSION, portable, theme, icons, dialogs
from .config import Settings
from .editor import EditorStack
from .console import Interpreter, ConsoleWidget
from .ai import AIEngine, AIPane
from .flowchart import FlowchartPane
from . import codegen
from .panes import (VariableExplorer, HelpPane, PlotsPane, FilesPane, HistoryPane,
                    LogPane, QtLogHandler)

log = logging.getLogger("stavpas")


def setup_logging():
    handler = QtLogHandler()
    log.setLevel(logging.DEBUG)
    file_handler = logging.handlers.RotatingFileHandler(
        portable.LOG_FILE, maxBytes=512_000, backupCount=2, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(file_handler)
    log.addHandler(handler)
    return handler


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, log_handler):
        super().__init__()
        self.settings = Settings()
        self.t = theme.THEMES.get(self.settings.get("theme"), theme.DARK)
        self.setWindowIcon(icons.icon("app"))
        self.resize(1360, 820)
        self.setDockOptions(QtWidgets.QMainWindow.DockOption.AnimatedDocks
                            | QtWidgets.QMainWindow.DockOption.AllowTabbedDocks)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self.setCorner(Qt.Corner.TopRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)

        # Pracovní složka = složka projektů na flashce (pokud není uložena jiná).
        wd = self.settings.get("working_dir")
        os.chdir(wd if wd and os.path.isdir(wd) else portable.DIRS["projects"])

        self.interp = Interpreter(self)
        self.editor = EditorStack(self.settings, self.t)
        self.console = ConsoleWidget(self.interp, self.t, self.settings.get("font_size", 10))
        self.variables = VariableExplorer(lambda: self.interp.namespace)
        self.help = HelpPane(lambda: self.interp.namespace)
        self.plots = PlotsPane()
        self.files = FilesPane(self.settings.get("files_root") or portable.DIRS["projects"])
        self.history = HistoryPane()
        self.log_pane = LogPane(log_handler)
        self.ai_engine = AIEngine(self.settings, self)
        self.ai = AIPane(self.ai_engine, self.editor, self.interp, self.t)
        self.flow = FlowchartPane(self.t)
        self.ai.diagram_getter = lambda: codegen.describe(self.flow.to_dict())

        self.center = QtWidgets.QTabWidget()
        self.center.setDocumentMode(True)
        self.center.addTab(self.editor, "Editor")
        self.center.addTab(self.flow, "Vývojový diagram")
        self.setCentralWidget(self.center)
        self.docks = {}
        top = [("help", "Nápověda", self.help), ("variables", "Průzkumník proměnných", self.variables),
               ("plots", "Grafy", self.plots), ("files", "Soubory", self.files),
               ("ai", "AI asistent", self.ai)]
        bottom = [("console", "Konzole", self.console), ("history", "Historie", self.history),
                  ("log", "Log", self.log_pane)]
        for key, title, widget in top + bottom:
            self.docks[key] = self._dock(key, title, widget)
        self._default_layout(top, bottom)

        self._build_actions()
        self._build_menus()
        self._build_toolbars()
        self._build_statusbar()

        self.editor.cursor_moved.connect(self._on_cursor)
        self.editor.file_changed.connect(self._on_file_changed)
        self.files.open_requested.connect(self.editor.open_file)
        self.console.command_executed.connect(self.history.add)
        self.console.execution_finished.connect(self._after_run)
        self.variables.reset_requested.connect(self.reset_namespace)
        self.interp.started.connect(lambda: self.act["stop"].setEnabled(True))
        self.flow.code_ready.connect(self.open_generated)
        self.flow.ai_requested.connect(self.diagram_to_ai)
        self.ai.program_ready.connect(self.open_generated)
        self.ai.checked.connect(self._diagram_checked)

        self.apply_theme(self.t["name"])
        self._restore_window()
        if not self.editor.restore_session():
            self.editor.new_file()
        self._on_file_changed(self.editor.current())

        if self.settings.get("ai_preload", True):
            # model se začne načítat hned, aby první odpověď byla rychlá
            QtCore.QTimer.singleShot(1500, self.ai_engine.preload)

        self.autosave_timer = QtCore.QTimer(self)
        self.autosave_timer.setInterval(30_000)
        self.autosave_timer.timeout.connect(self._autosave)
        self.autosave_timer.start()

        log.info("%s %s spuštěno (Python %s, %s %s)", APP_NAME, APP_VERSION,
                 sys.version.split()[0], API, QtCore.qVersion())
        log.info("Složka aplikace: %s – %s", portable.APP_DIR, portable.drive_description())
        bad = [r for r in portable.portability_report() if not r[2] and r[0] != "Interpret Pythonu"]
        for name, path, _ in bad:
            log.warning("Cesta mimo flashku: %s = %s", name, path)
        if not portable.is_inside_app(sys.executable):
            log.info("Používá se Python z tohoto PC: %s", sys.executable)

    # ---- stavba okna ------------------------------------------------------
    def _dock(self, key, title, widget):
        dock = QtWidgets.QDockWidget(title, self)
        dock.setObjectName("dock_" + key)
        dock.setWidget(widget)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetClosable
                         | QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable
                         | QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        return dock

    def _default_layout(self, top, bottom):
        for d in self.docks.values():
            d.setFloating(False)
            d.show()
            self.removeDockWidget(d)
        first_top, first_bottom = self.docks[top[0][0]], self.docks[bottom[0][0]]
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, first_top)
        self.splitDockWidget(first_top, first_bottom, Qt.Orientation.Vertical)
        for key, _, _ in top[1:]:
            self.tabifyDockWidget(first_top, self.docks[key])
            self.docks[key].show()
        for key, _, _ in bottom[1:]:
            self.tabifyDockWidget(first_bottom, self.docks[key])
            self.docks[key].show()
        for d in self.docks.values():
            d.show()
        self.docks["variables"].raise_()
        self.docks["console"].raise_()
        QtCore.QTimer.singleShot(0, self.docks["variables"].raise_)
        QtCore.QTimer.singleShot(0, self.docks["console"].raise_)
        QtCore.QTimer.singleShot(0, lambda: self.resizeDocks(
            [first_top], [max(420, self.width() // 2)], Qt.Orientation.Horizontal))
        QtCore.QTimer.singleShot(0, lambda: self.resizeDocks(
            [first_top, first_bottom], [self.height() // 2, self.height() // 2], Qt.Orientation.Vertical))

    def reset_layout(self):
        self._default_layout(
            [("help", 0, 0), ("variables", 0, 0), ("plots", 0, 0), ("files", 0, 0), ("ai", 0, 0)],
            [("console", 0, 0), ("history", 0, 0), ("log", 0, 0)])

    def _action(self, key, text, slot, shortcut=None, icon=None, tip=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QtGui.QKeySequence(shortcut))
            a.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        if icon:
            a.setIcon(icons.icon(icon))
        a.setToolTip((tip or text.replace("&", "")) + ("  (%s)" % shortcut if shortcut else ""))
        a.triggered.connect(slot)
        self.act[key] = a
        return a

    def _build_actions(self):
        self.act = {}
        e = self.editor
        A = self._action
        A("new", "&Nový soubor", lambda: e.new_file(), "Ctrl+N", "new")
        A("open", "&Otevřít…", e.open_dialog, "Ctrl+O", "open")
        A("save", "&Uložit", lambda: e.save(), "Ctrl+S", "save")
        A("save_as", "Uložit &jako…", lambda: e.save_as(), "Ctrl+Shift+S")
        A("save_all", "Uložit &vše", e.save_all, "Ctrl+Alt+S", "save_all")
        A("close", "&Zavřít soubor", lambda: e.close_tab(), "Ctrl+W")
        A("quit", "&Konec", self.close, "Ctrl+Q")
        A("comment", "Zakomentovat / odkomentovat", lambda: e.current() and e.current().toggle_comment(), "Ctrl+1")
        A("find", "&Hledat…", e.show_find, "Ctrl+F", "find")
        A("find_next", "Hledat další", lambda: e.find(True), "F3")
        A("run", "&Spustit soubor", self.run_file, "F5", "run", "Spustit soubor")
        A("run_cell", "Spustit &buňku", self.run_cell, "Ctrl+Return", "run_cell", "Spustit aktuální buňku")
        A("run_cell_adv", "Spustit buňku a &posunout", lambda: self.run_cell(advance=True), "Shift+Return",
          "run_cell_advance", "Spustit buňku a přejít na další")
        A("run_sel", "Spustit &výběr nebo řádek", self.run_selection, "F9", "run_selection")
        A("stop", "&Přerušit běh", self.interp.interrupt, "Ctrl+Shift+F12", "stop", "Přerušit běžící kód")
        self.act["stop"].setEnabled(False)
        A("clear_console", "&Vymazat konzoli", self.console.clear, "Ctrl+L", "clear")
        A("reset_ns", "&Odstranit všechny proměnné", self.reset_namespace)
        A("help_obj", "Nápověda k &objektu", self.inspect_current, "Ctrl+I")
        A("ai_ask", "Zeptat se &AI na kód", self.ask_ai, "Ctrl+Shift+A")
        A("ai_task", "Napsat program ze &zadání…", self.ask_task, "Ctrl+Shift+Z")
        A("diagram", "&Vývojový diagram", lambda: self.center.setCurrentWidget(self.flow), "Ctrl+D")
        A("diagram_code", "Vytvořit &kód z diagramu", self.flow.generate, "F6")
        A("ai_stop", "&Vypnout AI model (uvolnit paměť)", self.ai_engine.stop_server)
        A("layout", "Výchozí &rozložení panelů", self.reset_layout)
        A("theme_dark", "&Tmavý motiv", lambda: self.apply_theme("dark"))
        A("theme_light", "&Světlý motiv", lambda: self.apply_theme("light"))
        A("portability", "&Kontrola přenositelnosti…", self.show_portability)
        A("about", "&O aplikaci", self.show_about)
        for key in ("theme_dark", "theme_light"):
            self.act[key].setCheckable(True)
        # Zkratky buněk a výběru platí jen v editoru (Enter v konzoli zůstane konzoli).
        for key in ("comment", "run_cell", "run_cell_adv", "run_sel"):
            self.act[key].setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.editor.addAction(self.act[key])

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&Soubor")
        for k in ("new", "open"):
            m.addAction(self.act[k])
        self.recent_menu = m.addMenu("Nedávné soubory")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        for k in ("save", "save_as", "save_all"):
            m.addAction(self.act[k])
        m.addSeparator()
        m.addAction(self.act["close"])
        m.addAction(self.act["quit"])

        m = mb.addMenu("Ú&pravy")
        undo = m.addAction("Zpět", lambda: self.editor.current() and self.editor.current().undo())
        undo.setShortcut(QtGui.QKeySequence.StandardKey.Undo)
        redo = m.addAction("Znovu", lambda: self.editor.current() and self.editor.current().redo())
        redo.setShortcut(QtGui.QKeySequence.StandardKey.Redo)
        m.addSeparator()
        m.addAction(self.act["comment"])
        m.addAction("Odsadit", lambda: self.editor.current() and self.editor.current().indent_selection(1))
        m.addAction("Zrušit odsazení", lambda: self.editor.current() and self.editor.current().indent_selection(-1))

        m = mb.addMenu("&Hledat")
        m.addAction(self.act["find"])
        m.addAction(self.act["find_next"])

        m = mb.addMenu("Sp&ustit")
        for k in ("run", "run_cell", "run_cell_adv", "run_sel"):
            m.addAction(self.act[k])
        m.addSeparator()
        m.addAction(self.act["stop"])

        m = mb.addMenu("&Konzole")
        m.addAction(self.act["clear_console"])
        m.addAction(self.act["reset_ns"])
        m.addAction(self.act["help_obj"])

        m = mb.addMenu("&AI")
        m.addAction(self.act["ai_task"])
        m.addAction(self.act["diagram"])
        m.addAction(self.act["diagram_code"])
        m.addSeparator()
        m.addAction(self.act["ai_ask"])
        m.addAction(self.act["ai_stop"])

        m = mb.addMenu("&Zobrazit")
        panes = m.addMenu("Panely")
        for d in self.docks.values():
            panes.addAction(d.toggleViewAction())
        m.addAction(self.act["layout"])
        m.addSeparator()
        m.addAction(self.act["theme_dark"])
        m.addAction(self.act["theme_light"])

        m = mb.addMenu("&Nápověda")
        m.addAction(self.act["portability"])
        m.addAction(self.act["about"])

    def _build_toolbars(self):
        size = QtCore.QSize(22, 22)
        tb = self.addToolBar("Soubor")
        tb.setObjectName("tb_file")
        tb.setIconSize(size)
        for k in ("new", "open", "save", "save_all"):
            tb.addAction(self.act[k])
        tb = self.addToolBar("Spustit")
        tb.setObjectName("tb_run")
        tb.setIconSize(size)
        for k in ("run", "run_cell", "run_cell_adv", "run_sel"):
            tb.addAction(self.act[k])
        tb.addSeparator()
        tb.addAction(self.act["stop"])

        # Pracovní složka vpravo – jako ve Spyderu.
        tb = self.addToolBar("Pracovní složka")
        tb.setObjectName("tb_wd")
        tb.setIconSize(size)
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        spacer.setStyleSheet("background: transparent;")
        tb.addWidget(spacer)
        self.wd_combo = QtWidgets.QComboBox()
        self.wd_combo.setEditable(True)
        self.wd_combo.setMinimumWidth(360)
        self.wd_combo.setToolTip("Pracovní složka konzole")
        self.wd_combo.lineEdit().returnPressed.connect(lambda: self.set_working_dir(self.wd_combo.currentText()))
        self.wd_combo.activated.connect(lambda i: self.set_working_dir(self.wd_combo.itemText(i)))
        tb.addWidget(self.wd_combo)
        browse = QAction(icons.icon("open"), "Zvolit pracovní složku", self)
        browse.triggered.connect(self._browse_wd)
        tb.addAction(browse)
        to_file = QAction(icons.icon("folder_up"), "Nastavit na složku aktuálního souboru", self)
        to_file.triggered.connect(self._wd_from_file)
        tb.addAction(to_file)
        self._refresh_wd()

    def _build_statusbar(self):
        sb = self.statusBar()
        self.st_portable = QtWidgets.QLabel()
        self.st_python = QtWidgets.QLabel("Python %s" % sys.version.split()[0])
        self.st_encoding = QtWidgets.QLabel("UTF-8")
        self.st_cursor = QtWidgets.QLabel("Řádek 1, Sloupec 1")
        on_usb = portable.is_inside_app(sys.executable)
        self.st_portable.setText("Přenosný režim · %s · Python %s" % (
            portable.drive_description(), "z flashky" if on_usb else "z PC"))
        for w in (self.st_portable, self.st_python, self.st_encoding, self.st_cursor):
            sb.addPermanentWidget(w)

    # ---- motiv ------------------------------------------------------------
    def apply_theme(self, name):
        self.t = theme.THEMES[name]
        self.settings.set("theme", name)
        QtWidgets.QApplication.instance().setStyleSheet(theme.stylesheet(self.t))
        self.editor.set_scheme(self.t)
        self.console.set_scheme(self.t)
        self.ai.set_scheme(self.t)
        self.flow.set_scheme(self.t)
        self.act["theme_dark"].setChecked(name == "dark")
        self.act["theme_light"].setChecked(name == "light")

    # ---- spouštění --------------------------------------------------------
    def _editor_or_none(self):
        ed = self.editor.current()
        if ed is None:
            return None
        self.docks["console"].raise_()
        return ed

    def run_file(self):
        ed = self._editor_or_none()
        if ed is None:
            return
        if ed.path and ed.document().isModified():
            self.editor.save(ed)
        filename = ed.path or ed.title
        wdir = os.path.dirname(ed.path) if ed.path else os.getcwd()
        if ed.path:
            self.set_working_dir(wdir)
        echo = "runfile('%s', wdir='%s')" % (filename.replace("\\", "/"), wdir.replace("\\", "/"))
        sys.argv = [filename]
        self.console.run_source(ed.toPlainText(), echo=echo, filename=filename,
                                extra_ns={"__file__": filename, "__name__": "__main__"})

    def run_cell(self, advance=False):
        ed = self._editor_or_none()
        if ed is None:
            return
        start, end, text = ed.current_cell()
        name = ed.path or ed.title
        # Číslování řádků v chybových hláškách odpovídá souboru.
        source = "\n" * start + text
        echo = "runcell(%d, '%s')" % (start + 1, name.replace("\\", "/"))
        self.console.run_source(source, echo=echo, filename=name, extra_ns={"__file__": name})
        if advance:
            ed.goto_line(min(end + 1, ed.document().blockCount() - 1))

    def run_selection(self):
        ed = self._editor_or_none()
        if ed is None:
            return
        text = ed.selection_or_line()
        import textwrap
        text = textwrap.dedent(text)
        if text.strip():
            self.console.run_source(text)

    def _after_run(self, ok):
        self.act["stop"].setEnabled(False)
        self.variables.refresh()
        if self.plots.capture():
            self.docks["plots"].raise_()
        self._refresh_wd()

    def reset_namespace(self):
        if self.interp.busy:
            return
        self.interp.reset_namespace()
        self.variables.refresh()
        self.console.append("Všechny proměnné byly odstraněny.\n\n", "info")
        log.info("Jmenný prostor konzole vyprázdněn")

    def inspect_current(self):
        if self.console.input.hasFocus():
            word = self.console.input.text().strip().rstrip("(")
        else:
            ed = self.editor.current()
            word = ed.word_under_cursor() if ed else ""
        if word:
            self.help.show_help(word)
            self.docks["help"].raise_()

    def open_generated(self, code, title):
        """Hotový program (z diagramu nebo od AI) otevře v editoru jako nový soubor."""
        ed = self.editor.new_file(code, title=title)
        ed.document().setModified(True)
        self.center.setCurrentWidget(self.editor)
        ed.setFocus()
        log.info("Vytvořen program %s (%d řádků)", ed.display_name(), code.count("\n"))

    def diagram_to_ai(self, description, draft, mode):
        self.docks["ai"].show()
        self.docks["ai"].raise_()
        task = self.ai.task.toPlainText().strip()  # případné slovní zadání pomůže AI s kontextem
        title = "diagram_ai.py" if mode == "check" else "diagram.py"
        if mode == "check" and self.ai.engine.check():
            self.flow.hint("Kód vytvořen. Kontrola pomocí AI neproběhla: model není na flashce.", error=True)
            return
        if not self.ai.generate_program(task=task, diagram=description, draft=draft, title=title,
                                        mode=mode or "todo"):
            self.flow.hint("Kód vytvořen. AI je teď zaneprázdněná, kontrolu spusťte znovu klávesou F6.")

    def _diagram_checked(self, same, title):
        if same:
            self.flow.hint("✔ AI potvrdila, že kód odpovídá diagramu.")
        else:
            self.flow.hint("AI navrhla úpravu kódu – je otevřená v editoru jako %s." % title, error=True)

    def ask_task(self):
        self.docks["ai"].show()
        self.docks["ai"].raise_()
        self.ai.tabs.setCurrentIndex(0)
        self.ai.task.setFocus()

    def ask_ai(self):
        self.docks["ai"].show()
        self.docks["ai"].raise_()
        self.ai.ask_about_selection()

    # ---- pracovní složka --------------------------------------------------
    def set_working_dir(self, path):
        path = os.path.abspath(os.path.expanduser(path.strip()))
        if not os.path.isdir(path):
            log.warning("Složka neexistuje: %s", path)
            self._refresh_wd()
            return
        os.chdir(path)
        self.settings.set("working_dir", path if portable.is_inside_app(path) else None)
        self._refresh_wd()

    def _refresh_wd(self):
        cwd = os.getcwd()
        items = [self.wd_combo.itemText(i) for i in range(self.wd_combo.count())]
        if cwd in items:
            self.wd_combo.removeItem(items.index(cwd))
        self.wd_combo.insertItem(0, cwd)
        while self.wd_combo.count() > 10:
            self.wd_combo.removeItem(self.wd_combo.count() - 1)
        self.wd_combo.setCurrentIndex(0)

    def _browse_wd(self):
        path = dialogs.choose_dir(self, "Pracovní složka", os.getcwd())
        if path:
            self.set_working_dir(path)

    def _wd_from_file(self):
        ed = self.editor.current()
        if ed and ed.path:
            self.set_working_dir(os.path.dirname(ed.path))

    # ---- stav -------------------------------------------------------------
    def _on_cursor(self, line, col):
        self.st_cursor.setText("Řádek %d, Sloupec %d" % (line, col))

    def _on_file_changed(self, ed):
        name = (ed.path or ed.title) if ed else ""
        self.setWindowTitle("%s (Python %s)%s" % (APP_NAME, "%d.%d" % sys.version_info[:2],
                                                    " – " + name if name else ""))
        if ed:
            self.st_encoding.setText(ed.encoding.upper().replace("CP1250", "Windows-1250"))

    def _fill_recent(self):
        self.recent_menu.clear()
        recent = [p for p in self.settings.get("recent_files", []) if os.path.exists(p)]
        if not recent:
            self.recent_menu.addAction("(žádné)").setEnabled(False)
        for p in recent:
            self.recent_menu.addAction(p, lambda p=p: self.editor.open_file(p))

    def _autosave(self):
        try:
            self.editor.save_session()
        except OSError as exc:
            log.warning("Automatické uložení selhalo: %s", exc)

    def _restore_window(self):
        geo = self.settings.get("geometry")
        state = self.settings.get("window_state")
        if geo:
            self.restoreGeometry(QtCore.QByteArray.fromBase64(geo.encode()))
        if state and self.settings.get("state_version") == APP_VERSION:
            self.restoreState(QtCore.QByteArray.fromBase64(state.encode()))

    def closeEvent(self, event):
        if self.interp.busy:
            self.interp.interrupt()
        self.ai_engine.cancel()
        self.ai_engine.stop_server()
        # Neuložené soubory se neztratí – zůstanou v data/rozpracovane a obnoví se při dalším spuštění.
        try:
            self.editor.save_session()
        except OSError as exc:
            log.error("Uložení rozpracovaných souborů selhalo: %s", exc)
        self.settings.set("geometry", bytes(self.saveGeometry().toBase64()).decode())
        self.settings.set("window_state", bytes(self.saveState().toBase64()).decode())
        self.settings.set("state_version", APP_VERSION)
        self.settings.set("files_root", self.files.root if portable.is_inside_app(self.files.root) else None)
        try:
            self.settings.save()
        except OSError as exc:
            log.error("Uložení nastavení selhalo: %s", exc)
        self.history.trim_file()
        log.info("Aplikace ukončena")
        event.accept()

    # ---- dialogy ----------------------------------------------------------
    def show_portability(self):
        rows = portable.portability_report()
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Kontrola přenositelnosti")
        dlg.resize(860, 520)
        table = QtWidgets.QTableWidget(len(rows), 3)
        table.setHorizontalHeaderLabels(["", "Položka", "Cesta"])
        table.verticalHeader().hide()
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 30)
        table.setColumnWidth(1, 200)
        for r, (name, path, ok) in enumerate(rows):
            mark = QtWidgets.QTableWidgetItem("✔" if ok else "✖")
            mark.setForeground(QtGui.QColor("#3DB35A" if ok else "#E04848"))
            table.setItem(r, 0, mark)
            table.setItem(r, 1, QtWidgets.QTableWidgetItem(name))
            table.setItem(r, 2, QtWidgets.QTableWidgetItem(path))
        info = QtWidgets.QLabel(
            "Disk: <b>%s</b><br>✔ = zápis jde na flashku. Interpret Pythonu mimo flashku znamená, že se "
            "použil Python nainstalovaný na tomto PC (jen se čte, nic se do něj nezapisuje).<br>"
            "<i>Známé omezení: Windows si i tak samy vedou záznamy o spuštění programu a připojení USB "
            "(Prefetch, seznam USB zařízení, protokol událostí). Aplikace do nich nezapisuje.</i>"
            % portable.drive_description())
        info.setWordWrap(True)
        btn = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        btn.rejected.connect(dlg.reject)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(info)
        lay.addWidget(table)
        lay.addWidget(btn)
        dlg.exec()

    def show_about(self):
        QtWidgets.QMessageBox.about(
            self, "O aplikaci",
            "<h3>%s %s</h3><p>Přenosné vývojové prostředí pro Python ve stylu Spyderu.<br>"
            "Spouští se z flashky bez instalace, všechna data ukládá na flashku.</p>"
            "<p>Python %s · %s %s</p><p>Složka aplikace:<br>%s</p>"
            % (APP_NAME, APP_VERSION, sys.version.split()[0], API, QtCore.qVersion(), portable.APP_DIR))


def run(argv):
    QtCore.QCoreApplication.setApplicationName(APP_NAME)
    app = QtWidgets.QApplication(argv)
    app.setStyle("Fusion")
    handler = setup_logging()

    def excepthook(etype, value, tb):
        log.error("Neošetřená chyba v aplikaci", exc_info=(etype, value, tb))
        QtWidgets.QMessageBox.critical(None, "Chyba", "%s: %s\n\nPodrobnosti jsou v panelu Log a v souboru\n%s"
                                       % (etype.__name__, value, portable.LOG_FILE))
    sys.excepthook = excepthook

    win = MainWindow(handler)
    for path in argv[1:]:
        if os.path.isfile(path):
            win.editor.open_file(path)
    win.show()
    try:
        return app.exec()
    finally:
        portable.cleanup()
