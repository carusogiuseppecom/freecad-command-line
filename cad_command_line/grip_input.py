"""Keep a Draft Edit node's numeric input independent of pointer tracking."""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from .navigation import primary_pointer_event


_FIELDS = ("xValue", "yValue", "zValue", "lengthValue", "angleValue")
_EVENT = QtCore.QEvent.Type
_KEY = QtCore.Qt.Key


class GripNumericInput(QtCore.QObject):
    def __init__(self):
        super().__init__(Gui.getMainWindow())
        self.node = None
        self.resume_canvas = None
        QtWidgets.QApplication.instance().installEventFilter(self)

    def close(self):
        QtWidgets.QApplication.instance().removeEventFilter(self)
        self.deleteLater()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in (_EVENT.MouseMove, _EVENT.MouseButtonPress, _EVENT.MouseButtonRelease,
                        _EVENT.ShortcutOverride, _EVENT.KeyPress):
            return False
        if kind == _EVENT.MouseMove and self.node is None:
            return False
        if (kind in (_EVENT.MouseMove, _EVENT.MouseButtonPress, _EVENT.MouseButtonRelease)
                and not primary_pointer_event(event)):
            self.resume_canvas = None
            return False
        if kind == _EVENT.MouseButtonRelease:
            if watched == self.resume_canvas and event.button() == QtCore.Qt.MouseButton.LeftButton:
                self.resume_canvas = None
                return True
            return False
        cmd = getattr(App, "activeDraftCommand", None)
        if getattr(cmd, "featureName", None) != "Edit" or getattr(cmd, "editing", None) is None:
            self.node = None
            return False
        # Draft creates a fresh node list for each grip, including when a user
        # finishes one node and then picks the same endpoint again.
        if self.node is not cmd.node:
            self.node = None
        if not isinstance(watched, QtWidgets.QWidget):
            return False
        name = watched.objectName()
        if name in _FIELDS and watched == getattr(cmd.ui, name):
            if kind == _EVENT.MouseButtonPress:
                self.node = cmd.node
            elif kind in (_EVENT.KeyPress, _EVENT.ShortcutOverride):
                if self.node is not None and event.key() in (_KEY.Key_Return, _KEY.Key_Enter):
                    event.accept()
                    if kind == _EVENT.KeyPress and watched.hasAcceptableInput() and watched.text().strip():
                        cmd.ui.validatePoint()
                    return True
                if kind == _EVENT.KeyPress:
                    self.node = cmd.node
            return False
        if kind == _EVENT.KeyPress and event.key() in (_KEY.Key_Tab, _KEY.Key_Backtab):
            viewer = cmd.view.graphicsView()
            if cmd.ui.baseWidget.isAncestorOf(watched) or watched == viewer or viewer.isAncestorOf(watched):
                self.node = cmd.node
            return False
        if self.node is not None and kind in (_EVENT.MouseMove, _EVENT.MouseButtonPress):
            viewer = cmd.view.graphicsView()
            if watched == viewer or (watched.inherits("QOpenGLWidget") and watched.parentWidget() == viewer):
                if kind == _EVENT.MouseMove:
                    return event.buttons() == QtCore.Qt.MouseButton.NoButton
                if event.button() == QtCore.Qt.MouseButton.LeftButton:
                    # The first click returns control to tracking. Draft must
                    # never place the node at the last pre-typing mouse point.
                    self.node = None
                    self.resume_canvas = watched
                    cmd.ui.acceptPointInput()  # Release Draft's automatic per-field locks.
                    return True
        return False
