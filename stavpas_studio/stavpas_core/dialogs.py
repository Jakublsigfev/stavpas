"""Souborové dialogy.

Používá se záměrně vestavěný dialog Qt, ne nativní dialog Windows: nativní
dialog si ukládá naposledy otevřené soubory a složky do registru
(HKCU\\...\\ComDlg32\\OpenSavePidlMRU) a do seznamu Recent. Qt dialog nic
takového nedělá.
"""

from .qt import QtWidgets

FILTERS = "Python (*.py *.pyw);;Text (*.txt *.md *.csv *.json *.ini *.cfg);;Všechny soubory (*)"
_OPTIONS = QtWidgets.QFileDialog.Option.DontUseNativeDialog


def open_files(parent, title, start_dir):
    paths, _ = QtWidgets.QFileDialog.getOpenFileNames(parent, title, start_dir, FILTERS, options=_OPTIONS)
    return paths


def save_file(parent, title, start_path):
    path, _ = QtWidgets.QFileDialog.getSaveFileName(parent, title, start_path, FILTERS, options=_OPTIONS)
    if path and "." not in path.replace("\\", "/").rsplit("/", 1)[-1]:
        path += ".py"
    return path


def save_image(parent, title, start_path):
    path, _ = QtWidgets.QFileDialog.getSaveFileName(parent, title, start_path, "PNG (*.png)", options=_OPTIONS)
    return path


def choose_dir(parent, title, start_dir):
    return QtWidgets.QFileDialog.getExistingDirectory(
        parent, title, start_dir, QtWidgets.QFileDialog.Option.ShowDirsOnly | _OPTIONS)
