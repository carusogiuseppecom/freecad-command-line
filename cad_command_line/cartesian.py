"""Drawing crosshairs and world-axis translation handles in the active 3D view."""

import math

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

from .move_preview import parent_placement
from .face_move import EdgeMoveTarget, edge_target, face_targets
from .navigation import NAVIGATION_BUTTONS, VIEWER, primary_pointer_event
from .reference_edge import world_shape
from .selection_filter import selected_objects


AXES = (
    ("X", App.Vector(1, 0, 0), QtGui.QColor("#fa6262")),
    ("Y", App.Vector(0, 1, 0), QtGui.QColor("#60d877")),
    ("Z", App.Vector(0, 0, 1), QtGui.QColor("#67a9ff")),
)
OUTLINE = QtGui.QColor(27, 31, 36, 235)


class GizmoOriginPoints:
    command = "GIZMOORIGIN"
    prompt = "Origine delle frecce · Clicca un punto sulla selezione · Esc annulla"
    result = "Origine delle frecce aggiornata."
    last_point = None
    project_to_xy = False

    def __init__(self, tool, document, names):
        self.tool = tool
        self.document = document
        self.names = names
        self.preview_point = None
        self.valid = True

    def feed(self, text):
        if text:
            raise ValueError(self.prompt)
        return False

    def hover(self, point):
        self.preview_point = point
        self.tool.schedule_refresh()

    def accept_point(self, point):
        if not self.valid:
            raise ValueError("La selezione delle frecce è cambiata.")
        self.tool.origin = App.Vector(point)
        self.tool.schedule_refresh()
        return True


def selection_center(objects):
    bounds = App.BoundBox()
    for obj in objects:
        if not hasattr(obj, "Placement"):
            continue
        shape = getattr(obj, "Shape", None)
        box = world_shape(obj).BoundBox if shape is not None and not shape.isNull() else None
        if box is not None and box.isValid():
            bounds.add(box)
        else:
            bounds.add(parent_placement(obj).multVec(obj.Placement.Base))
    return bounds.Center if bounds.isValid() else None


def screen_axes(view, center=None):
    inverse = view.getCameraOrientation().inverted()
    offset_x = offset_y = 0.0
    if center is not None and view.getCameraType() == "Perspective":
        position = App.Vector(*view.getCameraNode().position.getValue().getValue())
        local = inverse.multVec(center - position)
        if local.z < -1e-8:
            offset_x, offset_y = local.x / -local.z, local.y / -local.z
    directions = []
    for _, axis, _ in AXES:
        local = inverse.multVec(axis)
        directions.append((round(local.x + offset_x * local.z, 3),
                           round(-local.y - offset_y * local.z, 3), local.z >= 0))
    return tuple(directions)


def stroke(painter, start, end, color, width):
    for ink, size in ((OUTLINE, width + 2), (color, width)):
        painter.setPen(QtGui.QPen(ink, size, QtCore.Qt.PenStyle.SolidLine,
                                  QtCore.Qt.PenCapStyle.RoundCap))
        painter.drawLine(start, end)


def _arrowhead(center, unit, reach):
    tip = center + unit * reach
    base = tip - unit * 13
    wing = QtCore.QPointF(-unit.y(), unit.x()) * 5.3
    return QtGui.QPolygonF([tip, base + wing, base - wing])


def _handle_ink(center, unit, reach, label_bounds):
    """Filled contour of the on-screen handle in Qt logical pixels."""
    path = QtGui.QPainterPath()
    path.setFillRule(QtCore.Qt.FillRule.WindingFill)
    if unit is None:
        path.addEllipse(center, 6.75, 6.75)
    else:
        spine = QtGui.QPainterPath(center + unit * 7)
        spine.lineTo(center + unit * (reach - 13))
        stroke = QtGui.QPainterPathStroker()
        stroke.setWidth(5)
        stroke.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        path.addPath(stroke.createStroke(spine))
        head = QtGui.QPainterPath()
        head.addPolygon(_arrowhead(center, unit, reach))
        head.closeSubpath()
        path = path.united(head)
    # Include the space between the strokes of X, Y and Z.
    path.addRect(label_bounds.adjusted(-1, -1, 1, 1))
    return path


def crosshair(directions, ratio, snap_icon):
    size = 51
    pixmap = QtGui.QPixmap(round(size * ratio), round(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    center = QtCore.QPointF(size // 2, size // 2)
    for (_, _, color), (dx, dy, _) in zip(AXES, directions):
        length = math.hypot(dx, dy)
        if length < 0.14:
            continue
        unit = QtCore.QPointF(dx / length, dy / length)
        reach = 22 * min(length, 1)
        stroke(painter, center + unit * 4, center + unit * reach, color, 1.5)
        stroke(painter, center - unit * 4, center - unit * reach, color, 1)
    painter.setPen(QtGui.QPen(OUTLINE, 2.8))
    painter.drawRect(QtCore.QRectF(center.x()-2.5, center.y()-2.5, 5, 5))
    painter.setPen(QtGui.QPen(QtGui.QColor("white"), 1))
    painter.drawRect(QtCore.QRectF(center.x()-2.5, center.y()-2.5, 5, 5))
    if snap_icon:
        QtGui.QIcon(snap_icon).paint(painter, QtCore.QRect(35, 34, 15, 15))
    painter.end()
    return QtGui.QCursor(pixmap, size // 2, size // 2)


class AxisGizmo(QtWidgets.QWidget):
    def __init__(self, viewer):
        super().__init__(viewer)
        self.setObjectName("CadLineTranslationAxes")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.center = QtCore.QPointF()
        self.directions = ()
        self.hit_regions = []
        self.letter_paths = {}
        self.active_axis = self.hover_axis = None
        self.allowed_axes = None
        self.show_origin = self.hover_origin = False
        self.hide()

    def place(self, center, directions, active_axis, show_origin, allowed_axes=None):
        changed = ((self.center, self.directions, self.active_axis, self.allowed_axes)
                   != (center, directions, active_axis, allowed_axes))
        self.center, self.directions, self.active_axis = center, directions, active_axis
        self.allowed_axes = allowed_axes
        if changed:
            self.build_handles()
        cursor = self.mapFromGlobal(QtGui.QCursor.pos())
        hover_origin = show_origin and self.hits_origin(cursor)
        hover = None
        if not hover_origin and active_axis is None and self.rect().contains(cursor):
            hover = self.pick(cursor)
        if changed or (self.hover_axis, self.show_origin, self.hover_origin) != (hover, show_origin, hover_origin):
            self.hover_axis = hover
            self.show_origin, self.hover_origin = show_origin, hover_origin
            self.update()
        if self.isHidden():
            self.show()
            self.raise_()
            button = self.parentWidget().findChild(QtWidgets.QToolButton, "CadLineViewStyle")
            if button is not None:
                self.stackUnder(button)

    def segments(self):
        for index, (axis, (dx, dy, forward)) in enumerate(zip(AXES, self.directions)):
            if self.allowed_axes is not None and index not in self.allowed_axes:
                continue
            length = math.hypot(dx, dy)
            unit = QtCore.QPointF(dx / length, dy / length) if length >= 0.14 else None
            reach = 35 + 22 * min(1, length)
            yield axis, self.center, unit, reach, forward

    def build_handles(self):
        font = self.font()
        font.setPixelSize(12)
        font.setBold(True)
        self.hit_regions = []
        self.letter_paths = {}
        margin = QtGui.QPainterPathStroker()
        margin.setWidth(8)  # Four logical pixels outside the painted handle.
        margin.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
        for (letter, axis, _), center, unit, reach, _ in self.segments():
            if self.active_axis is not None and axis != self.active_axis:
                continue
            offset = QtCore.QPointF(9, -9) if unit is None else unit * (reach + 10)
            path = QtGui.QPainterPath()
            path.addText(center + offset + QtCore.QPointF(-4, 4), font, letter)
            self.letter_paths[letter] = path
            ink = _handle_ink(center, unit, reach, path.boundingRect())
            self.hit_regions.append((axis, ink, margin.createStroke(ink)))

    def hits_origin(self, point):
        return math.hypot(point.x() - self.center.x(), point.y() - self.center.y()) <= 4

    def pick(self, point, *, preserve_origin=False):
        p = QtCore.QPointF(point)
        # MOVE may use the origin itself as a face's base snap. Only reserve
        # the small central disk; the shaft starts seven logical pixels out.
        if preserve_origin and math.hypot(p.x() - self.center.x(), p.y() - self.center.y()) <= 3:
            return None
        near = None
        # A painted arrow wins over another arrow's tolerance. Where two
        # painted handles overlap, the last one drawn is visible on top.
        for axis, ink, margin in reversed(self.hit_regions):
            if ink.contains(p):
                return axis
            if near is None and margin.contains(p):
                near = axis
        return near

    def draw_guides(self, painter):
        for (_, axis, color), center, unit, _, _ in self.segments():
            if unit is None or (self.active_axis is not None and axis != self.active_axis):
                continue
            # Span the viewport through the same projected center as the arrow.
            if abs(unit.x()) >= abs(unit.y()):
                start = center - unit * (center.x() / unit.x())
                end = start + unit * (self.width() / unit.x())
            else:
                start = center - unit * (center.y() / unit.y())
                end = start + unit * (self.height() / unit.y())
            ink = QtGui.QColor(color)
            highlighted = axis == self.active_axis or axis == self.hover_axis
            ink.setAlpha(235 if highlighted else 110 if self.hover_axis is None else 60)
            painter.setPen(QtGui.QPen(ink, 1.5 if highlighted else 1))
            painter.drawLine(start, end)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.draw_guides(painter)
        for (letter, axis, color), center, unit, reach, forward in self.segments():
            if self.active_axis is not None and axis != self.active_axis:
                continue
            painter.setBrush(color)
            if unit is None:
                painter.setPen(QtGui.QPen(OUTLINE, 1.5))
                painter.drawEllipse(center, 6, 6)
                if forward:
                    painter.setBrush(OUTLINE)
                    painter.drawEllipse(center, 1.7, 1.7)
                else:
                    for dx in (-2.5, 2.5):
                        diagonal = QtCore.QPointF(dx, 2.5)
                        painter.drawLine(center - diagonal, center + diagonal)
            else:
                base = center + unit * (reach - 13)
                stroke(painter, center + unit * 7, base, color, 3)
                painter.setPen(QtGui.QPen(OUTLINE, 1.1))
                painter.drawPolygon(_arrowhead(center, unit, reach))
            path = self.letter_paths[letter]
            painter.setPen(QtGui.QPen(OUTLINE, 2))
            painter.setBrush(color)
            painter.drawPath(path)
            painter.fillPath(path, color)
        if self.show_origin:
            painter.setPen(QtGui.QPen(OUTLINE, 1.5))
            painter.setBrush(QtGui.QColor("#ffe18f" if self.hover_origin else "white"))
            painter.drawRect(QtCore.QRectF(self.center.x() - 3, self.center.y() - 3, 6, 6))


class CartesianTools(QtCore.QObject):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.main = Gui.getMainWindow()
        self.mdi = self.main.findChild(QtWidgets.QMdiArea)
        self.canvas = self.view = self.gizmo = None
        self.saved_cursor = None
        self.cursor_key = None
        self.center = None
        self.selection_bounds = None
        self.picked_points = ()
        self.edge_axes = None
        self.display_anchor = None
        self.origin = None
        self.dirty = True
        self.consume_release = False
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(32)
        self.timer.timeout.connect(self.refresh)
        self.panel.entry.textChanged.connect(self.schedule_refresh)
        self.panel.selection_filter.changed.connect(self.reset_origin)
        Gui.Selection.addObserver(self)
        App.addDocumentObserver(self)
        self.mdi.subWindowActivated.connect(self.schedule_attach)
        self.schedule_attach()

    def schedule_attach(self, *_):
        QtCore.QTimer.singleShot(0, self.attach)

    def attach(self):
        if self.mdi is None:
            return
        view = self.main.getActiveWindow()
        subwindow = self.mdi.activeSubWindow()
        if subwindow is None or not hasattr(view, "getCameraOrientation"):
            self.detach()
            return
        if view == self.view and self.canvas is not None:
            return
        self.detach()
        viewer = next((w for w in subwindow.findChildren(QtWidgets.QWidget) if w.inherits(VIEWER)), None)
        if viewer is None:
            return
        canvas = next((w for w in viewer.findChildren(QtWidgets.QWidget) if w.inherits("QOpenGLWidget")), viewer)
        self.view, self.canvas = view, canvas
        self.gizmo = AxisGizmo(viewer)
        self.saved_cursor = canvas.cursor() if canvas.testAttribute(QtCore.Qt.WidgetAttribute.WA_SetCursor) else None
        canvas.installEventFilter(self)
        canvas.destroyed.connect(self.canvas_destroyed)
        self.refresh()

    def canvas_destroyed(self, *_):
        self.canvas = self.gizmo = self.view = None
        self.cursor_key = self.saved_cursor = self.center = None
        self.selection_bounds = self.display_anchor = self.edge_axes = None
        self.picked_points = ()
        self.consume_release = False
        self.reset_origin()

    def detach(self):
        if self.canvas is not None:
            self.canvas.destroyed.disconnect(self.canvas_destroyed)
            self.canvas.removeEventFilter(self)
            self.restore_cursor()
            self.gizmo.hide()
            self.gizmo.deleteLater()
        self.canvas_destroyed()

    def restore_cursor(self):
        if self.cursor_key is None:
            return
        if self.saved_cursor is not None:
            self.canvas.setCursor(self.saved_cursor)
        else:
            self.canvas.unsetCursor()
        self.cursor_key = None

    def schedule_refresh(self, *_):
        if self.canvas is not None and not self.timer.isActive():
            self.timer.start()

    def mark_dirty(self, *_):
        self.dirty = True
        self.schedule_refresh()

    def reset_origin(self, *_):
        self.origin = None
        panel = self.panel
        command = panel.point_command
        if isinstance(command, GizmoOriginPoints):
            command.valid = False
            QtCore.QTimer.singleShot(0, lambda: panel.stop_input() if panel.point_command is command else None)
        self.mark_dirty()

    addSelection = removeSelection = clearSelection = setSelection = reset_origin
    slotUndoDocument = slotRedoDocument = reset_origin
    slotRecomputedDocument = mark_dirty

    def idle(self):
        panel = self.panel
        return not any((panel.point_command, panel.selection, panel.fillet,
                        panel.measure_menu, panel.dwg.busy))

    def selection_anchor(self):
        self.selection_bounds = self.edge_axes = None
        self.picked_points = ()
        document = App.ActiveDocument
        mode = self.panel.selection_filter.currentData()
        if mode not in ("Face", "Edge"):
            return selection_center(selected_objects(document, whole_bodies=True))
        selection = Gui.Selection.getSelectionEx(document.Name, 0)
        try:
            if mode == "Edge":
                target = edge_target(document, selection)
                self.edge_axes = target.axes
                subshapes = (target.edge,)
            else:
                target = face_targets(document, selection)
                subshapes = target.world_faces
        except (ValueError, RuntimeError, Part.OCCError):
            return None
        bounds = App.BoundBox()
        for shape in subshapes:
            bounds.add(shape.BoundBox)
        self.selection_bounds = bounds
        bounds.enlarge(1e-6)
        self.picked_points = tuple(point for item in selection for point in item.PickedPoints if bounds.isInside(point))
        return target.center

    def project_anchor(self, anchor, ratio):
        x, y = self.view.getPointOnScreen(anchor)
        return QtCore.QPointF(x / ratio, (self.view.getSize()[1] - 1 - y) / ratio)

    def keep_selection_handles_visible(self, anchor, center, ratio, *, idle):
        viewport = QtCore.QRectF(self.gizmo.rect())
        if idle and self.origin is None:
            for point in reversed(self.picked_points):
                projected = self.project_anchor(point, ratio)
                if viewport.contains(projected):
                    return point, projected
        if self.edge_axes is not None:
            return anchor, center
        corners = [self.project_anchor(self.selection_bounds.getPoint(i), ratio) for i in range(8)]
        xs, ys = [p.x() for p in corners], [p.y() for p in corners]
        outline = QtCore.QRectF(QtCore.QPointF(min(xs), min(ys)), QtCore.QPointF(max(xs), max(ys)))
        if not outline.adjusted(-1, -1, 1, 1).intersects(viewport):
            return anchor, center
        margin = min(66, viewport.width() / 3, viewport.height() / 3)
        inset = viewport.adjusted(margin, margin, -margin, -margin)
        return anchor, QtCore.QPointF(max(inset.left(), min(center.x(), inset.right())),
                                      max(inset.top(), min(center.y(), inset.bottom())))

    def refresh(self):
        if self.canvas is None or not self.canvas.isVisible() or self.view != self.main.getActiveWindow():
            return
        app = QtWidgets.QApplication
        buttons = app.mouseButtons()
        navigation = buttons & NAVIGATION_BUTTONS
        doc = Gui.activeDocument()
        if navigation or app.activePopupWidget() or app.activeModalWidget() or doc is None or doc.getInEdit():
            self.restore_cursor()
            self.gizmo.hide()
            return
        directions = screen_axes(self.view)
        ratio = self.canvas.devicePixelRatioF()
        snapper = getattr(Gui, "Snapper", None)
        mode = getattr(snapper, "cursorMode", None) if self.panel.point_command else None
        snap_icon = snapper.cursors.get(mode) if mode and mode != "passive" else None
        key = directions, ratio, snap_icon
        if self.cursor_key != key:
            self.canvas.setCursor(crosshair(directions, ratio, snap_icon))
            self.cursor_key = key
        command = self.panel.point_command
        axis = getattr(command, "axis", None)
        face_target = getattr(command, "target", None) if getattr(command, "command", "") == "MOVE" else None
        picking_origin = isinstance(command, GizmoOriginPoints) and command.valid
        idle = self.idle()
        if (axis is not None or face_target is not None) and self.panel.pointer is not None and self.panel.pointer.active():
            anchor = command.last_point if command.last_point is not None else face_target.center
        elif idle or picking_origin:
            if self.dirty:
                self.center = self.selection_anchor()
                self.dirty = False
            anchor = self.origin if self.origin is not None else self.center
            if picking_origin and command.preview_point is not None:
                anchor = command.preview_point
        else:
            anchor = None
        if anchor is None:
            self.gizmo.hide()
            return
        origin = self.canvas.mapTo(self.gizmo.parentWidget(), QtCore.QPoint(0, 0))
        self.gizmo.setGeometry(QtCore.QRect(origin, self.canvas.size()))
        center = self.project_anchor(anchor, ratio)
        if (self.selection_bounds is not None and (idle or face_target is not None)
                and not self.gizmo.rect().contains(center.toPoint())):
            anchor, center = self.keep_selection_handles_visible(anchor, center, ratio, idle=idle)
        self.display_anchor = anchor
        if axis is not None or self.gizmo.rect().contains(center.toPoint()):
            show_origin = picking_origin or idle
            allowed = face_target.axes if isinstance(face_target, EdgeMoveTarget) else self.edge_axes if idle else None
            self.gizmo.place(center, screen_axes(self.view, anchor), axis, show_origin, allowed)
        else:
            self.gizmo.hide()

    def axis_at_screen(self, screen, *, preserve_origin=False):
        self.refresh()
        if self.gizmo is None or not self.gizmo.isVisible():
            return None
        ratio = self.canvas.devicePixelRatioF()
        pos = QtCore.QPointF(screen[0] / ratio, (self.view.getSize()[1] - 1 - screen[1]) / ratio)
        return self.gizmo.pick(self.gizmo.mapFromGlobal(self.canvas.mapToGlobal(pos)),
                               preserve_origin=preserve_origin)

    def press_handle(self, view, event):
        if (event.type() != QtCore.QEvent.Type.MouseButtonPress
                or event.button() != QtCore.Qt.MouseButton.LeftButton
                or event.modifiers() or not primary_pointer_event(event) or not self.idle()
                or self.gizmo is None or view != self.view or view != self.main.getActiveWindow()):
            return False
        self.refresh()
        if not self.gizmo.isVisible():
            return False
        point = self.gizmo.mapFromGlobal(event.globalPosition())
        if self.gizmo.show_origin and self.gizmo.hits_origin(point):
            self.consume_release = True
            if self.edge_axes is not None:
                self.panel.start_axis_move(None, event.globalPosition().toPoint(), base=self.display_anchor)
            else:
                self.start_origin_pick()
            return True
        axis = self.gizmo.pick(point)
        if axis is None:
            return False
        self.consume_release = True
        self.panel.start_axis_move(axis, event.globalPosition().toPoint(), base=self.display_anchor)
        return True

    def start_origin_pick(self):
        try:
            document = App.ActiveDocument
            objects = selected_objects(document, whole_bodies=True)
            if objects:
                command = GizmoOriginPoints(self, document, [obj.Name for obj in objects])
                self.panel.start_points(command)
                self.panel.entry.setFocus()
        except (ValueError, RuntimeError) as error:
            self.panel.report(str(error))

    def eventFilter(self, watched, event):
        types = QtCore.QEvent.Type
        kind = event.type()
        # A camera change repaints the GL canvas. Coalesce those updates with
        # hover/selection changes instead of polling the view while it is idle.
        if kind in (types.Paint, types.MouseMove, types.Enter, types.Resize, types.Show, types.Wheel,
                    types.FocusIn, types.FocusOut):
            self.schedule_refresh()
            return False
        if kind not in (types.MouseButtonPress, types.MouseButtonRelease):
            return False
        self.schedule_refresh()
        if not primary_pointer_event(event):
            self.consume_release = False
            return False
        if kind == types.MouseButtonRelease:
            if self.consume_release:
                self.consume_release = False
                return True
            return False
        self.consume_release = False
        return self.press_handle(self.view, event)

    def close(self):
        self.timer.stop()
        self.panel.entry.textChanged.disconnect(self.schedule_refresh)
        self.panel.selection_filter.changed.disconnect(self.reset_origin)
        self.mdi.subWindowActivated.disconnect(self.schedule_attach)
        self.mdi = None
        Gui.Selection.removeObserver(self)
        App.removeDocumentObserver(self)
        self.detach()
        self.deleteLater()
