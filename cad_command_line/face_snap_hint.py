"""Name the current attachment point next to the pointer during a face move."""

from PySide import QtCore, QtGui, QtWidgets

from .navigation import primary_pointer_event


_LABELS = {
    "endpoint": "Estremità", "midpoint": "Punto medio", "center": "Centro",
    "intersection": "Intersezione", "perpendicular": "Perpendicolare",
    "near": "Punto vicino", "passive": "Punto vicino", "grid": "Griglia",
    "extension": "Estensione", "parallel": "Parallelo", "angle": "Angolo",
    "ortho": "Ortogonale", "special": "Punto speciale",
}


class FaceSnapHint(QtCore.QObject):
    def __init__(self, view, canvas):
        super().__init__()
        self.view = view
        self.canvas = canvas
        self.label = QtWidgets.QLabel(canvas)
        self.label.setObjectName("CadLineFaceSnapHint")
        self.label.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.label.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.label.setAutoFillBackground(True)
        self.label.setBackgroundRole(QtGui.QPalette.ColorRole.ToolTipBase)
        self.label.setForegroundRole(QtGui.QPalette.ColorRole.ToolTipText)
        self.label.setFrameShape(QtWidgets.QFrame.Shape.Box)
        self.label.setMargin(2)
        self.label.setContentsMargins(2, 0, 2, 0)
        self.label.hide()
        canvas.destroyed.connect(self._canvas_gone)
        # Observe navigation before the orbit handler consumes a middle press.
        QtWidgets.QApplication.instance().installEventFilter(self)

    def _canvas_gone(self, *_):
        self.canvas = self.label = None

    def update(self, screen, kind):
        if self.canvas is None:
            return
        text = _LABELS.get((kind or "").lower())
        if not text:
            self.hide()
            return
        if self.label.text() != text:
            self.label.setText(text)
            self.label.adjustSize()
        ratio = self.canvas.devicePixelRatioF()
        x = round(screen[0] / ratio)
        y = round((self.view.getSize()[1] - 1 - screen[1]) / ratio)
        if not self.canvas.rect().contains(x, y):
            self.hide()
            return
        w, h = self.label.width(), self.label.height()
        left = x + 12 if x + 12 + w <= self.canvas.width() else x - 12 - w
        top = y + 16 if y + 16 + h <= self.canvas.height() else y - 10 - h
        self.label.move(max(0, left), max(0, top))
        if self.label.isHidden():
            self.label.show()
            self.label.raise_()

    def hide(self):
        if self.label is not None:
            self.label.hide()

    def eventFilter(self, watched, event):
        if self.label is not None and not self.label.isHidden():
            kind = event.type()
            types = QtCore.QEvent.Type
            if watched is self.canvas:
                if kind in (types.Leave, types.Hide, types.Wheel, types.FocusOut, types.UngrabMouse):
                    self.hide()
                elif kind in (types.MouseButtonPress, types.MouseMove) and not primary_pointer_event(event):
                    self.hide()
            elif kind in (types.ApplicationDeactivate, types.WindowDeactivate):
                self.hide()
        return False

    def close(self):
        QtWidgets.QApplication.instance().removeEventFilter(self)
        if self.canvas is not None:
            self.canvas.destroyed.disconnect(self._canvas_gone)
            self.label.hide()
            self.label.deleteLater()
        self.canvas = self.label = self.view = None
