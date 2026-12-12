import math

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from .drawing import TOLERANCE, number


class OrthoMode(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.settings = App.ParamGet("User parameter:BaseApp/Preferences/Mod/FreeCADCommandLine")
        self.enabled = self.settings.GetBool("Ortho", False)

    def GetResources(self):
        return {
            "MenuText": "Orto",
            "ToolTip": "Orto (F8) · Assi per linee e oggetti, perpendicolare per spigoli, scatti di 90° per rotazioni 3D",
            "Pixmap": "Draft_Snap_Ortho",
            "Accel": "F8",
            "Checkable": self.enabled,
            "CmdType": "NoTransaction",
        }

    def IsActive(self):
        workbench = Gui.activeWorkbench()
        return bool(workbench and workbench.name() == "CommandLineWorkbench")

    def Activated(self, checked):
        self.enabled = bool(checked)
        self.settings.SetBool("Ortho", self.enabled)
        self.changed.emit()
        message = "Orto attivo" if self.enabled else "Orto disattivato"
        Gui.getMainWindow().statusBar().showMessage(message, 2000)

    def eventFilter(self, watched, event):
        types = QtCore.QEvent.Type
        if (event.type() not in (types.ShortcutOverride, types.KeyPress)
                or event.key() != QtCore.Qt.Key.Key_F8 or event.modifiers()
                or not self.IsActive() or QtWidgets.QApplication.activeModalWidget() is not None
                or not isinstance(watched, QtWidgets.QWidget)
                or watched.window() != Gui.getMainWindow()):
            return False
        event.accept()
        if event.type() == types.KeyPress and not event.isAutoRepeat():
            action, = Gui.Command.get("CadLine_Ortho").getAction()
            action.trigger()
        return True

    def constrain(self, command, point):
        if (not self.enabled or point is None or command.last_point is None
                or getattr(command, "command", "") not in ("LINE", "MOVE")):
            return point
        reference = command.last_point
        delta = point - reference
        components = [delta.x, delta.y, delta.z]
        axis = max(range(3), key=lambda index: abs(components[index]))
        steps = [0.0, 0.0, 0.0]
        steps[axis] = components[axis]
        return reference + App.Vector(*steps)


ortho_mode = OrthoMode()


class DimensionInput(QtCore.QObject):
    """Edit a rectangle or box's actual dimensions beside the viewport cursor."""

    def __init__(self, pointer):
        super().__init__()
        self.pointer = pointer
        self.frame = None
        self.edits = []
        self.point = None
        QtWidgets.QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event):
        event_type = QtCore.QEvent.Type
        if event.type() not in (event_type.ShortcutOverride, event_type.KeyPress):
            return False
        key = event.key()
        keys = QtCore.Qt.Key
        tab = key in (keys.Key_Tab, keys.Key_Backtab)
        editor_key = watched in self.edits and key in (keys.Key_Return, keys.Key_Enter, keys.Key_Escape)
        if not (tab or editor_key) or not self.pointer.active() or self.pointer.command.last_point is None:
            return False
        mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
        host = mdi.activeSubWindow() if mdi else None
        if host is None or (watched != self.pointer.panel.entry
                            and (not isinstance(watched, QtWidgets.QWidget)
                                 or (host != watched and not host.isAncestorOf(watched)))):
            return False
        event.accept()
        if event.type() == event_type.ShortcutOverride:
            return True
        if tab:
            direction = -1 if key == keys.Key_Backtab else 1
            self.focus_next(host, watched, direction)
        elif key == keys.Key_Escape:
            self.pointer.panel.cancel()
            self.pointer.panel.entry.setFocus()
        else:
            self.submit()
        return True

    def focus_next(self, host, current, direction):
        command = self.pointer.command
        if self.frame is None:
            self.make_frame(host, [(label, "mm") for label in command.side_labels], shared_unit="mm")
            self.position_frame(host)
            self.frame.show()
            self.frame.raise_()
        for index, value in enumerate(command.sides):
            self.edits[index].setText(f"{value:.8g}")
            self.edits[index].setReadOnly(True)
        self.update_placeholders()
        available = self.edits[len(command.sides):]
        index = (available.index(current) + direction) % len(available) if current in available else 0
        if current == self.pointer.panel.entry and current.text().strip():
            available[0].setText(current.text().strip())
            current.clear()
            index = min(1, len(available) - 1)
        available[index].setFocus()
        available[index].selectAll()

    def make_frame(self, host, fields, *, shared_unit=None):
        self.frame = QtWidgets.QFrame(host)
        self.frame.setObjectName("CadLineDimensions")
        self.frame.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self.frame.setAutoFillBackground(True)
        layout = QtWidgets.QHBoxLayout(self.frame)
        layout.setContentsMargins(5, 3, 5, 3)
        layout.setSpacing(5)
        for label, unit in fields:
            layout.addWidget(QtWidgets.QLabel(label, self.frame))
            edit = QtWidgets.QLineEdit(self.frame)
            edit.setAccessibleName(f"{label} in {'gradi' if unit == '°' else unit}")
            edit.setFixedWidth(edit.fontMetrics().horizontalAdvance("00000,000") + 12)
            edit.textEdited.connect(self.update_preview)
            layout.addWidget(edit)
            self.edits.append(edit)
            if shared_unit is None:
                layout.addWidget(QtWidgets.QLabel(unit, self.frame))
        if shared_unit is not None:
            layout.addWidget(QtWidgets.QLabel(shared_unit, self.frame))
        self.frame.destroyed.connect(self.forget_frame)
        self.frame.adjustSize()

    def position_frame(self, host):
        position = host.mapFromGlobal(QtGui.QCursor.pos())
        if not host.rect().contains(position):
            viewer = next((child for child in host.findChildren(QtWidgets.QWidget)
                           if child.inherits("Gui::View3DInventorViewer")), None)
            if viewer is not None:
                x, y = self.pointer.view.getPointOnScreen(self.pointer.command.last_point)
                ratio = viewer.devicePixelRatioF()
                position = viewer.mapTo(host, QtCore.QPoint(round(x / ratio), viewer.height() - round(y / ratio)))
        offset = position + QtCore.QPoint(16, 20)
        x = max(0, min(offset.x(), host.width() - self.frame.width()))
        y = max(0, min(offset.y(), host.height() - self.frame.height()))
        self.frame.move(x, y)

    def move(self, point):
        self.point = point
        if self.frame is not None:
            self.update_placeholders()
            self.update_preview()

    def update_placeholders(self):
        if self.point is None:
            return
        for edit, value in zip(self.edits, self.pointer.command.cursor_dimensions(self.point)):
            edit.setPlaceholderText(f"{value:.8g}")

    def values(self):
        return [number((edit.text().strip() or edit.placeholderText()).replace(",", ".")) for edit in self.edits]

    def update_preview(self, *_):
        try:
            values = self.values()
        except ValueError:
            return
        self.pointer.show_preview(self.pointer.command.preview_dimensions(values))

    def submit(self):
        panel = self.pointer.panel
        try:
            done = self.pointer.command.accept_dimensions(self.values())
        except (ValueError, RuntimeError) as error:
            panel.report(str(error))
            return
        panel.advance(done)
        panel.entry.setFocus()

    def forget_frame(self, *_):
        self.frame = None
        self.edits.clear()

    def close(self):
        QtWidgets.QApplication.instance().removeEventFilter(self)
        if self.frame is not None:
            self.frame.hide()
            self.frame.deleteLater()


class LineDimensions(DimensionInput):
    """Live length and XY azimuth, with typed values locking either measurement."""

    def sync_stage(self):
        if not self.pointer.active():
            return
        self.point = self.pointer.command.last_point
        if self.point is None or ortho_mode.enabled:
            if self.frame is not None:
                if any(edit.hasFocus() for edit in self.edits):
                    self.pointer.panel.entry.setFocus()
                self.frame.hide()
            return
        host = self.pointer.view.graphicsView()
        if self.frame is None:
            self.make_frame(host, (("Lunghezza", "mm"), ("Angolo", "°")))
        for edit in self.edits:
            edit.clear()
        self.update_placeholders()
        self.position_frame(host)
        self.frame.show()
        self.frame.raise_()

    def eventFilter(self, watched, event):
        if ortho_mode.enabled or self.frame is None or self.frame.isHidden():
            return False
        return super().eventFilter(watched, event)

    def focus_next(self, host, current, direction):
        super().focus_next(host, current, direction)
        self.update_preview()

    def position_frame(self, host):
        x, y = self.pointer.view.getPointOnScreen(self.point)
        canvas = self.pointer.move_clicks.canvas
        ratio = canvas.devicePixelRatioF()
        position = canvas.mapTo(host, QtCore.QPoint(round(x / ratio), canvas.height() - 1 - round(y / ratio)))
        offset = position + QtCore.QPoint(16, 20)
        self.frame.move(max(0, min(offset.x(), host.width() - self.frame.width())),
                        max(0, min(offset.y(), host.height() - self.frame.height())))

    def update_placeholders(self):
        delta = self.point - self.pointer.command.last_point
        horizontal = math.hypot(delta.x, delta.y)
        azimuth = math.degrees(math.atan2(delta.y, delta.x)) % 360 if horizontal > TOLERANCE else None
        self.edits[0].setPlaceholderText(f"{delta.Length:.8g}")
        self.edits[1].setPlaceholderText(f"{azimuth:.8g}" if azimuth is not None else "—")

    def destination(self, point):
        if self.frame is None or self.frame.isHidden():
            return point
        length_text, angle_text = (edit.text().strip() for edit in self.edits)
        if not length_text and not angle_text:
            return point
        start = self.pointer.command.last_point
        delta = point - start
        length = number(length_text.replace(",", ".")) if length_text else delta.Length
        if length < 0:
            raise ValueError("La lunghezza deve essere positiva.")
        if not angle_text:
            direction = delta / delta.Length if delta.Length > TOLERANCE else App.Vector(1, 0, 0)
            return start + direction * length
        angle = math.radians(number(angle_text.replace(",", ".")) % 360)
        return start + App.Vector(length * math.cos(angle), length * math.sin(angle), 0)

    def move(self, point):
        self.point = point
        if self.frame is None or self.frame.isHidden() or point is None:
            return point
        self.update_placeholders()
        if not any(edit.hasFocus() for edit in self.edits):
            self.position_frame(self.frame.parentWidget())
        try:
            return self.destination(point)
        except ValueError:
            return point

    def update_preview(self, *_):
        if self.point is None:
            return
        try:
            point = self.destination(self.point)
        except ValueError:
            return
        self.pointer.command.aim(point)
        self.pointer.drawing_cursor.draw(point)

    def submit(self):
        if self.point is None:
            return
        try:
            point = self.destination(self.point)
        except ValueError as error:
            self.pointer.panel.report(str(error))
            return
        self.pointer.panel.accept_click(self.pointer, point)
