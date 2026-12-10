"""Barevné motivy podobné Spyderu (tmavý = Spyder Dark / QDarkStyle, světlý = Spyder Light)."""

import os

DARK = {
    "name": "dark",
    "bg": "#19232D",
    "panel": "#37414F",
    "border": "#455364",
    "text": "#DFE1E2",
    "text_dim": "#9DA9B5",
    "accent": "#1A72BB",
    "selection": "#346792",
    "hover": "#54687A",
    # editor (schéma "Spyder Dark")
    "ed_bg": "#19232D",
    "ed_text": "#FFFFFF",
    "ed_current_line": "#3A424A",
    "ed_side": "#222B35",
    "ed_side_text": "#8A99A6",
    "ed_cell_line": "#5A6B7A",
    "keyword": "#C670E0",
    "builtin": "#FAB16C",
    "definition": "#57D6E4",
    "comment": "#999999",
    "string": "#B0E686",
    "number": "#FAED5C",
    "instance": "#EE6772",
    "decorator": "#C670E0",
    # konzole
    "con_out": "#DFE1E2",
    "con_err": "#FF6B68",
    "con_prompt_in": "#4EC94E",
    "con_prompt_out": "#E35D5D",
    "con_info": "#8A99A6",
}

LIGHT = {
    "name": "light",
    "bg": "#FAFAFA",
    "panel": "#E0E1E3",
    "border": "#C9CDD0",
    "text": "#19232D",
    "text_dim": "#54687A",
    "accent": "#1A72BB",
    "selection": "#9FCBFF",
    "hover": "#CED1D4",
    "ed_bg": "#FFFFFF",
    "ed_text": "#000000",
    "ed_current_line": "#F7ECF8",
    "ed_side": "#EFEFEF",
    "ed_side_text": "#888888",
    "ed_cell_line": "#B0B0B0",
    "keyword": "#0000FF",
    "builtin": "#900090",
    "definition": "#000000",
    "comment": "#ADADAD",
    "string": "#00AA00",
    "number": "#800000",
    "instance": "#924900",
    "decorator": "#805000",
    "con_out": "#19232D",
    "con_err": "#C80000",
    "con_prompt_in": "#008800",
    "con_prompt_out": "#C80000",
    "con_info": "#6A6A6A",
}

THEMES = {"dark": DARK, "light": LIGHT}

# Ikony pro styly (jen se čtou, leží vedle zdrojáků na flashce).
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "res").replace("\\", "/")


def stylesheet(t):
    return """
QWidget {{ background-color: {bg}; color: {text}; selection-background-color: {selection};
          selection-color: {text}; }}
QMainWindow::separator {{ background: {border}; width: 3px; height: 3px; }}
QMainWindow::separator:hover {{ background: {accent}; }}
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: {panel}; padding: 4px 6px; border-bottom: 1px solid {border}; }}
QMenuBar {{ background: {panel}; border-bottom: 1px solid {border}; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: {selection}; }}
QMenu {{ background: {panel}; border: 1px solid {border}; padding: 4px; }}
QMenu::item {{ padding: 4px 24px 4px 24px; }}
QMenu::item:selected {{ background: {selection}; }}
QMenu::item:disabled {{ color: {text_dim}; }}
QMenu::separator {{ height: 1px; background: {border}; margin: 4px 8px; }}
QToolBar {{ background: {panel}; border: none; border-bottom: 1px solid {border}; spacing: 2px; padding: 2px; }}
QToolBar::separator {{ background: {border}; width: 1px; margin: 4px 4px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 3px; }}
QToolButton:hover {{ background: {hover}; border-color: {border}; }}
QToolButton:pressed, QToolButton:checked {{ background: {selection}; }}
QPushButton {{ background: {panel}; border: 1px solid {border}; border-radius: 4px; padding: 4px 12px; }}
QPushButton:hover {{ background: {hover}; }}
QPushButton:pressed {{ background: {selection}; }}
QStatusBar {{ background: {panel}; border-top: 1px solid {border}; }}
QStatusBar QLabel {{ background: transparent; padding: 0 8px; border-left: 1px solid {border}; }}
QTabWidget::pane {{ border: 1px solid {border}; top: -1px; }}
QTabBar::tab {{ background: {panel}; border: 1px solid {border}; padding: 5px 12px;
               margin-right: 1px; border-bottom: none; }}
QTabBar::tab:selected {{ background: {bg}; border-bottom: 2px solid {accent}; }}
QTabBar::tab:!selected:hover {{ background: {hover}; }}
QTabBar::close-button {{ image: url("{res}/close.svg"); subcontrol-position: right; margin: 2px; }}
QTabBar::close-button:hover {{ image: url("{res}/close_hover.svg"); }}
QLineEdit, QComboBox, QSpinBox {{ background: {bg}; border: 1px solid {border}; border-radius: 4px;
                                 padding: 3px 5px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
QComboBox QAbstractItemView {{ background: {panel}; border: 1px solid {border}; }}
QPlainTextEdit, QTextEdit, QTextBrowser, QListWidget, QTreeView, QTableWidget {{
    border: none; background: {bg}; alternate-background-color: {panel}; }}
QHeaderView::section {{ background: {panel}; border: none; border-right: 1px solid {border};
                       border-bottom: 1px solid {border}; padding: 4px; }}
QTableWidget {{ gridline-color: {border}; }}
QScrollBar:vertical {{ background: {bg}; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: {bg}; height: 12px; margin: 0; }}
QScrollBar::handle {{ background: {border}; border-radius: 4px; min-height: 24px; min-width: 24px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {hover}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QToolTip {{ background: {panel}; color: {text}; border: 1px solid {border}; padding: 4px; }}
QLabel#paneHint {{ color: {text_dim}; padding: 2px 6px; }}
""".format(res=RES, **t)
