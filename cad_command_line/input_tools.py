import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from .drawing import number


class OrthoMode(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.settings = App.ParamGet("User parameter:BaseApp/Preferences/Mod/FreeCADCommandLine")
        self.enabled = self.settings.GetBool("Ortho", False)

    def GetResources(self):
        return {
            "MenuText": "Orto",
            "ToolTip": "Vincola linee e spostamenti agli assi e le rotazioni 3D a scatti di 90° (F8)",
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
            self.frame = QtWidgets.QFrame(host)
            self.frame.setObjectName("CadLineDimensions")
            self.frame.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
            self.frame.setAutoFillBackground(True)
            layout = QtWidgets.QHBoxLayout(self.frame)
            layout.setContentsMargins(5, 3, 5, 3)
            layout.setSpacing(5)
            for label in command.side_labels:
                layout.addWidget(QtWidgets.QLabel(label, self.frame))
                edit = QtWidgets.QLineEdit(self.frame)
                edit.setAccessibleName(f"{label} in mm")
                edit.setFixedWidth(edit.fontMetrics().horizontalAdvance("00000,000") + 12)
                edit.textEdited.connect(self.update_preview)
                layout.addWidget(edit)
                self.edits.append(edit)
            layout.addWidget(QtWidgets.QLabel("mm", self.frame))
            self.frame.destroyed.connect(self.forget_frame)
            self.frame.adjustSize()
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
