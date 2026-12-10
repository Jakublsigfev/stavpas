"""Jednotný import Qt (PySide6, záložně PyQt6)."""

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    Signal = QtCore.Signal
    API = "PySide6"
except ImportError:
    from PyQt6 import QtCore, QtGui, QtWidgets
    Signal = QtCore.pyqtSignal
    API = "PyQt6"

QAction = QtGui.QAction
QShortcut = QtGui.QShortcut
QFileSystemModel = getattr(QtGui, "QFileSystemModel", None) or QtWidgets.QFileSystemModel
Qt = QtCore.Qt
