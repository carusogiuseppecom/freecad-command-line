import math

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from .drawing import number
from .input_tools import DimensionInput
from .navigation import VIEWER


class BoxDimensions(DimensionInput):
    """Keep the live base lengths on their edges, then edit the normal depth."""

    def __init__(self, pointer):
        super().__init__(pointer)
        self.viewer = None
        self.canvas = None
        self.fields = []
        self.stage = ""
        self.axes = ()
        self.live = []
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.position_fields)

    def bind_view(self):
        mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
        host = mdi.activeSubWindow() if mdi is not None else None
        if host is None:
            return False
        self.viewer = next((w for w in host.findChildren(QtWidgets.QWidget) if w.inherits(VIEWER)), None)
        if self.viewer is None:
            return False
        self.canvas = next((w for w in self.viewer.findChildren(QtWidgets.QWidget)
                            if w.inherits("QOpenGLWidget")), self.viewer)
        self.viewer.destroyed.connect(self.forget_view)
        self.timer.start()
        return True

    def forget_view(self, *_):
        self.timer.stop()
        self.viewer = self.canvas = self.frame = None
        self.fields.clear()
        self.edits.clear()

    def add_field(self):
        frame = QtWidgets.QFrame(self.viewer)
        frame.setObjectName("CadLineBoxDimension")
        frame.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        frame.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        frame.setAutoFillBackground(True)
        layout = QtWidgets.QHBoxLayout(frame)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(3)
        label = QtWidgets.QLabel(frame)
        edit = QtWidgets.QLineEdit(frame)
        edit.setFixedWidth(edit.fontMetrics().horizontalAdvance("-0000,000") + 12)
        edit.textEdited.connect(self.update_preview)
        layout.addWidget(label)
        layout.addWidget(edit)
        layout.addWidget(QtWidgets.QLabel("mm", frame))
        self.fields.append((frame, label))
        self.edits.append(edit)
        frame.show()
        frame.raise_()

    def remove_fields(self):
        for frame, _ in self.fields:
            frame.hide()
            frame.deleteLater()
        self.fields.clear()
        self.edits.clear()
        self.frame = None

    def sync_stage(self):
        command = self.pointer.command
        if command.last_point is None or not self.pointer.active():
            return
        if self.viewer is None and not self.bind_view():
            return
        height = len(command.sides) == 2
        stage = "depth" if height else "base"
        changed = self.stage != stage
        if changed:
            self.remove_fields()
            self.stage = stage
            self.axes = ()
            for _ in range(1 if height else 2):
                self.add_field()
            self.frame = self.fields[0][0]
            self.point = command.last_point
        if self.axes != tuple(command.box_axes):
            if self.axes and command.box_plane_locked:
                # Rotate the live dimensions about the first corner, even if the
                # mouse stays still while the plane name is entered.
                delta = self.point - command.last_point
                self.point = command.last_point + App.Vector(*command.extents([delta[i] for i in self.axes]))
            self.axes = tuple(command.box_axes)
            labels = command.side_labels[2:] if height else command.side_labels[:2]
            for (frame, label), edit, caption in zip(self.fields, self.edits, labels):
                label.setText(caption)
                edit.setAccessibleName(caption + " in mm")
                frame.adjustSize()
        if not height:
            for index, value in enumerate(command.sides):
                self.edits[index].setText(f"{value:.8g}")
                self.edits[index].setReadOnly(True)
        self.refresh_values()
        if changed and height:
            self.edits[0].setFocus()
            self.edits[0].selectAll()

    def refresh_values(self):
        command = self.pointer.command
        self.live = command.cursor_dimensions(self.point)
        self.live = self.live[:2] if self.stage == "base" else self.live[2:]
        for edit, value in zip(self.edits, self.live):
            edit.setPlaceholderText(f"{value:.8g}")
        self.update_preview()

    def move(self, point):
        if self.pointer.command.last_point is None:
            return
        self.sync_stage_if_needed()
        if self.frame is not None:
            self.point = point
            self.refresh_values()

    def sync_stage_if_needed(self):
        command = self.pointer.command
        stage = "depth" if len(command.sides) == 2 else "base"
        if self.stage != stage or self.axes != tuple(command.box_axes):
            self.sync_stage()

    def values(self):
        command = self.pointer.command
        values = list(command.sides)
        for i, (edit, live) in enumerate(zip(self.edits, self.live)):
            if self.stage == "base" and i < len(command.sides):
                continue
            text = edit.text().strip()
            values.append(number(text.replace(",", ".")) if text else live)
        return values

    def update_preview(self, *_):
        try:
            values = self.values()
        except ValueError:
            return
        self.pointer.show_preview(self.pointer.command.preview_dimensions(values))
        self.position_fields(values)

    def position_fields(self, values=None):
        if self.frame is None or not self.pointer.active():
            return
        if values is None:
            try:
                values = self.values()
            except ValueError:
                return
        offsets = [App.Vector(*(v if i == axis else 0.0 for i in range(3)))
                   for axis, v in zip(self.axes, values)]
        if len(offsets) < 2:
            return
        start = self.pointer.command.last_point
        a, b = offsets[:2]
        center = start + (a + b) * 0.5
        if self.stage == "depth":
            half = offsets[2] * 0.5
            center += half
            anchors = [(start + a + b + half, (1.0, 0.0))]
        else:
            anchors = [(start + a * 0.5, (0.0, 1.0)), (start + a + b * 0.5, (1.0, 0.0))]
        cx, cy = self.screen(center)
        previous = None
        for (frame, _), (anchor, fallback) in zip(self.fields, anchors):
            x, y = self.screen(anchor)
            nx, ny = x - cx, y - cy
            length = math.hypot(nx, ny)
            nx, ny = (nx / length, ny / length) if length > 2 else fallback
            w, h = frame.width(), frame.height()
            distance = abs(nx) * w / 2 + abs(ny) * h / 2 + 5
            left = round(x + distance * nx - w / 2)
            top = round(y + distance * ny - h / 2)
            limit_x, limit_y = max(0, self.viewer.width() - w), max(0, self.viewer.height() - h)
            left, top = max(0, min(left, limit_x)), max(0, min(top, limit_y))
            if previous is not None and QtCore.QRect(left, top, w, h).intersects(previous):
                top = previous.bottom() + 4
                if top > limit_y:
                    top = max(0, previous.top() - h - 4)
            frame.move(left, top)
            previous = frame.geometry()

    def screen(self, point):
        x, y = self.pointer.view.getPointOnScreen(point)
        ratio = self.canvas.devicePixelRatioF()
        local = QtCore.QPoint(round(x / ratio), self.canvas.height() - 1 - round(y / ratio))
        mapped = self.canvas.mapTo(self.viewer, local)
        return mapped.x(), mapped.y()

    def eventFilter(self, watched, event):
        types = QtCore.QEvent.Type
        keys = QtCore.Qt.Key
        if event.type() not in (types.ShortcutOverride, types.KeyPress):
            return False
        entry = self.pointer.panel.entry
        axis_key = event.key() in (keys.Key_X, keys.Key_Y, keys.Key_Z)
        if (axis_key and event.modifiers() in (QtCore.Qt.KeyboardModifier.NoModifier,
                                                QtCore.Qt.KeyboardModifier.ShiftModifier)
                and (watched in self.edits or watched in (self.canvas, self.viewer, entry))
                and self.pointer.active()):
            if event.type() == types.ShortcutOverride:
                event.accept()
                return True
            if watched != entry:
                entry.setFocus()
                entry.insert(event.text())
                return True
        if self.frame is None:
            return False
        if (event.key() in (keys.Key_Return, keys.Key_Enter)
                and (watched in (self.canvas, self.viewer) or (watched == entry and not entry.text().strip()))
                and self.pointer.active()):
            event.accept()
            if event.type() == types.KeyPress:
                self.submit()
            return True
        return super().eventFilter(watched, event)

    def focus_next(self, host, current, direction):
        command = self.pointer.command
        command.lock_box_plane()
        available = [edit for edit in self.edits if not edit.isReadOnly()]
        if not available:
            return
        index = (available.index(current) + direction) % len(available) if current in available else 0
        if current == self.pointer.panel.entry and current.text().strip():
            available[0].setText(current.text().strip())
            current.clear()
            index = min(1, len(available) - 1)
            self.update_preview()
        available[index].setFocus()
        available[index].selectAll()

    def submit(self):
        panel = self.pointer.panel
        try:
            done = self.pointer.command.accept_dimensions(self.values())
        except (ValueError, RuntimeError) as error:
            panel.report(str(error))
            return
        panel.entry.setFocus()
        panel.advance(done)

    def close(self):
        QtWidgets.QApplication.instance().removeEventFilter(self)
        self.timer.stop()
        self.remove_fields()
        if self.viewer is not None:
            self.viewer.destroyed.disconnect(self.forget_view)
        self.viewer = self.canvas = None
