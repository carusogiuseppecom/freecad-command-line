"""Rotate a selection around a world-space pivot with axis rings or a trackball."""

import math

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets
try:
    from shiboken6 import isValid
except ImportError:
    from shiboken2 import isValid

from .cartesian import AXES, screen_axes, selection_center
from .drawing import coordinates, number
from .editing import get_objects, transaction
from .input_tools import ortho_mode
from .move_preview import MovePreview, parent_placement
from .navigation import VIEWER, primary_pointer_event
from .regions import shape_of
from .selection_filter import selected_objects


VECTORS = {name: axis for name, axis, _ in AXES}
# Counterclockwise parameter around each positive world axis.
BASIS = {"X": (1, 2), "Y": (2, 0), "Z": (0, 1)}
RADIUS = 64.0  # Logical pixels, independent of model extent and display scale.
FREE = "LIBERA"


def selection_names(document):
    return [obj.Name for obj in selected_objects(document, whole_bodies=True)]


def _roots(document, names):
    objects = get_objects(document, names)
    roots = []
    for obj in objects:
        parent = obj.getParentGeoFeatureGroup()
        while parent is not None and parent not in objects:
            if not parent.Visibility:
                raise ValueError(f"{obj.Label} si trova in un contenitore nascosto.")
            parent = parent.getParentGeoFeatureGroup()
        if parent is not None:
            continue
        prop = "LinkPlacement" if obj.isDerivedFrom("App::Link") else "Placement"
        if (not obj.Visibility or prop not in obj.PropertiesList or "ReadOnly" in obj.getEditorMode(prop)
                or getattr(obj, "MapMode", "Deactivated") != "Deactivated"
                or any(path.split(".")[0] in ("Placement", prop) for path, _ in obj.ExpressionEngine)):
            raise ValueError(f"{obj.Label} è nascosto o ha una posizione vincolata.")
        roots.append((obj, prop))
    if not roots:
        raise ValueError("Seleziona almeno un oggetto visibile e ruotabile.")
    return roots


def pivot_transform(center, rotation):
    return App.Placement(center - rotation.multVec(center), rotation)


def rotation_center(roots):
    objects = [obj for obj, _ in roots]
    if all(hasattr(obj, "getGlobalPlacement") for obj in objects):
        return selection_center(objects)
    bounds = App.BoundBox()
    for obj, prop in roots:
        try:
            shape = shape_of(obj)
        except ValueError:
            bounds.add(parent_placement(obj).multVec(getattr(obj, prop).Base))
            continue
        if not hasattr(obj, "getGlobalPlacement"):
            shape = shape.copy()
            shape.Placement = parent_placement(obj) * shape.Placement
        bounds.add(shape.BoundBox)
    return bounds.Center


class RotatePoints:
    command = "3DROTATE"
    project_to_xy = False

    def __init__(self, document, names):
        self.document = document
        roots = _roots(document, list(dict.fromkeys(names)))
        self.names = [obj.Name for obj, _ in roots]
        self.default_center = rotation_center(roots)
        self.last_point = None
        self.axis_name = None
        self.referenced = False
        self.raw_angle = 0.0
        self.free_axis = None
        self.result = ""

    @property
    def angle(self):
        if not ortho_mode.enabled:
            return self.raw_angle
        # Midpoints go to the next quarter turn in the direction of rotation.
        turns = (int(abs(self.raw_angle)) + 45) // 90
        return turns * (90 if self.raw_angle >= 0 else -90)

    @property
    def orientation(self):
        axis = self.free_axis if self.axis_name == FREE else VECTORS.get(self.axis_name)
        if axis is None:
            return App.Rotation()
        degrees = self.angle
        if abs(degrees) >= 360:
            degrees %= 360
        return App.Rotation(axis, math.remainder(degrees, 360.0))

    @property
    def center(self):
        return self.last_point if self.last_point is not None else self.default_center

    @property
    def prompt(self):
        if self.last_point is None:
            return "3DROTATE · Indica il punto base, Invio per il centro della selezione o scegli un anello"
        if self.axis_name is None:
            return "3DROTATE · Scegli un anello o digita X, Y, Z o LIBERA"
        if self.axis_name == FREE:
            return "3DROTATE · Rotazione libera: trascina, oppure clicca il riferimento e poi la destinazione"
        if self.referenced:
            return f"3DROTATE · Asse {self.axis_name} · Clicca la destinazione o digita l’angolo in gradi"
        return f"3DROTATE · Asse {self.axis_name} · Digita l’angolo in gradi o scegli un punto di riferimento"

    def accept_point(self, point):
        if self.last_point is not None:
            raise ValueError("Scegli un asse e indica un angolo.")
        if not all(math.isfinite(x) for x in point):
            raise ValueError("Indica un punto base finito.")
        self.last_point = point
        return False

    def choose(self, name):
        self.last_point = self.center
        self.axis_name = name
        self.free_axis = None
        self.raw_angle = 0.0
        self.referenced = False

    def feed(self, text):
        word = text.strip().upper()
        if word in (*BASIS, FREE, "FREE"):
            self.choose(FREE if word == "FREE" else word)
            return False
        if self.last_point is None:
            return self.accept_point(coordinates(word, None, allow_z=True) if word else self.default_center)
        if self.axis_name is None:
            raise ValueError("Scegli X, Y, Z o LIBERA.")
        if word:
            degrees = number(word.replace(",", "."))
            if self.axis_name == FREE and self.free_axis is None:
                raise ValueError("Indica prima una direzione con il mouse o scegli X, Y, Z.")
            self.raw_angle = degrees
        elif not self.referenced:
            raise ValueError("Digita un angolo o indica il riferimento con il mouse.")
        return self.finish()

    def finish(self):
        roots = _roots(self.document, self.names)
        orientation = self.orientation
        transform = pivot_transform(self.center, orientation)
        if abs(orientation.Angle) > 1e-10:
            with transaction(self.document, self.command):
                expected = []
                for obj, prop in roots:
                    parent = parent_placement(obj)
                    local = parent.inverse() * transform * parent * getattr(obj, prop)
                    setattr(obj, prop, local)
                    expected.append((obj, prop, local))
                self.document.recompute()
                for obj, prop, local in expected:
                    actual = getattr(obj, prop)
                    if (actual.Base - local.Base).Length > 1e-7 or not actual.Rotation.isSame(local.Rotation, 1e-8):
                        raise ValueError(f"{obj.Label} ha una posizione controllata dal modello; scegli il corpo.")
        self.result = f"3DROTATE · {self.axis_name} · {self.angle:g}°"
        return True

    def preview(self, point):
        return ()


class RotateGizmo(QtWidgets.QWidget):
    """Draw the on-screen handles and own their press/drag/release sequence."""

    def __init__(self, pointer):
        mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
        viewer = next(w for w in mdi.activeSubWindow().findChildren(QtWidgets.QWidget) if w.inherits(VIEWER))
        super().__init__(viewer)
        self.setObjectName("CadLineRotationGizmo")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.pointer = pointer
        self.command = pointer.command
        self.canvas = next((w for w in viewer.findChildren(QtWidgets.QWidget) if w.inherits("QOpenGLWidget")), viewer)
        self.tracking = self.canvas.hasMouseTracking()
        self.ghost = MovePreview(pointer.view, self.command.document, self.command.names)
        self.ghost.scene.ref()  # Keep the Coin group alive if the document closes mid-gesture.
        self.canvas.setMouseTracking(True)
        self.canvas.installEventFilter(self)
        self.canvas.destroyed.connect(self.canvas_closed)
        self.center_px = QtCore.QPointF()
        self.axes = self.depths = ()
        self.rings = {}
        self.draw_state = self.ghost_state = None
        self.hot = self.press = self.reference = None
        self.dragged = False
        self.previous = 0.
        self.pending_axis = None
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(45)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        ortho_mode.changed.connect(self.update_state)
        self.show()
        self.raise_()
        menu = viewer.findChild(QtWidgets.QToolButton, "CadLineViewStyle")
        if menu is not None:
            self.stackUnder(menu)
        self.refresh()

    def canvas_closed(self, *_):
        self.canvas = None

    def refresh(self):
        if self.canvas is None or not self.pointer.active():
            return
        view = self.pointer.view
        origin = self.canvas.mapTo(self.parentWidget(), QtCore.QPoint())
        geometry = QtCore.QRect(origin, self.canvas.size())
        if self.geometry() != geometry:
            self.setGeometry(geometry)
        x, y = view.getPointOnScreen(self.command.center)
        ratio = self.canvas.devicePixelRatioF()
        center = QtCore.QPointF(x / ratio, (view.getSize()[1] - 1 - y) / ratio)
        axes = tuple(QtCore.QPointF(x, y) for x, y, _ in screen_axes(view, self.command.center))
        inverse = view.getCameraOrientation().inverted()
        self.depths = tuple(inverse.multVec(axis).z for _, axis, _ in AXES)
        if (center, axes) != (self.center_px, self.axes):
            self.center_px, self.axes = center, axes
            self.rings = {name: QtGui.QPolygonF(self.outline(name)) for name in (*BASIS, FREE)}
            self.draw_state = None
        if not self.command.referenced:
            self.reference = None
        self.update_state()

    def update_state(self):
        orientation = self.command.orientation
        transform = tuple(self.command.center), orientation.Q
        if self.ghost_state != transform:
            self.ghost_state = transform
            self.ghost.rotate(pivot_transform(self.command.center, orientation))
        visual = self.command.axis_name, self.command.angle, self.hot, ortho_mode.enabled
        if self.draw_state != visual:
            self.draw_state = visual
            self.update()

    def ring_point(self, name, t):
        i, j = BASIS[name]
        return self.center_px + (self.axes[i] * math.cos(t) + self.axes[j] * math.sin(t)) * RADIUS

    def outline(self, name):
        if name == FREE:
            return [self.center_px + QtCore.QPointF(math.cos(t * math.tau / 72), math.sin(t * math.tau / 72))
                    * (RADIUS + 12) for t in range(73)]
        return [self.ring_point(name, t * math.tau / 72) for t in range(73)]

    def pick(self, pos):
        closest, result = 8.0, None
        if (pos - self.center_px).manhattanLength() > 2 * (RADIUS + 20):
            return None
        for name, ring in self.rings.items():
            for a, b in zip(ring, list(ring)[1:]):
                u = b - a
                size = QtCore.QPointF.dotProduct(u, u)
                t = min(1.0, max(0.0, QtCore.QPointF.dotProduct(pos - a, u) / size)) if size else 0.0
                delta = pos - (a + u * t)
                distance = math.hypot(delta.x(), delta.y())
                if distance < closest:
                    closest, result = distance, name
        return result

    def direction(self, pos):
        delta = (pos - self.center_px) / RADIUS
        if self.command.axis_name == FREE:
            x, y = delta.x(), -delta.y()
            squared = x * x + y * y
            v = App.Vector(x, y, math.sqrt(max(0.0, 1.0 - squared)))
            return self.pointer.view.getCameraOrientation().multVec(v / v.Length)
        if math.hypot(delta.x(), delta.y()) < 0.045:
            return None
        i, j = BASIS[self.command.axis_name]
        u, v = self.axes[i], self.axes[j]
        det = u.x() * v.y() - u.y() * v.x()
        if abs(det) < 0.075:
            # An edge-on ring projects to a segment. Its near semicircle has
            # a well-defined angle even when the mouse stays on this segment.
            line = u if math.hypot(u.x(), u.y()) >= math.hypot(v.x(), v.y()) else v
            unit = line / math.hypot(line.x(), line.y())
            a = QtCore.QPointF.dotProduct(u, unit)
            b = QtCore.QPointF.dotProduct(v, unit)
            offset = QtCore.QPointF.dotProduct(delta, unit) / math.hypot(a, b)
            phase = math.atan2(b, a)
            arc = math.acos(max(-1.0, min(1.0, offset)))
            near = self.depths[j] * math.cos(phase) - self.depths[i] * math.sin(phase)
            return phase + math.copysign(arc, near)
        a = (delta.x() * v.y() - delta.y() * v.x()) / det
        b = (u.x() * delta.y() - u.y() * delta.x()) / det
        return math.atan2(b, a)

    def start_reference(self, pos):
        direction = self.direction(pos)
        if direction is None:
            return False
        self.reference = direction
        self.previous = direction
        self.command.referenced = True
        self.command.raw_angle = 0.0
        self.command.free_axis = None
        self.pointer.panel.update_prompt()
        return True

    def aim(self, pos):
        direction = self.direction(pos)
        if self.reference is None or direction is None:
            return
        if self.command.axis_name == FREE:
            rotation = App.Rotation(self.reference, direction)
            self.command.free_axis = rotation.Axis if abs(rotation.Angle) > 1e-10 else None
            self.command.raw_angle = math.degrees(rotation.Angle)
        else:
            delta = math.remainder(direction - self.previous, math.tau)
            self.command.raw_angle += math.degrees(delta)
            self.previous = direction
        self.update_state()

    def paintEvent(self, event):
        if not self.axes:
            return
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        for name, _, color in (*AXES, (FREE, None, QtGui.QColor("#c6cbd3"))):
            chosen = self.command.axis_name == name or self.hot == name
            pen = QtGui.QPen(color, 3.2 if chosen else 1.6)
            if name == FREE:
                pen.setStyle(QtCore.Qt.PenStyle.DashLine)
            if self.command.axis_name and not chosen:
                muted = QtGui.QColor(color)
                muted.setAlpha(115)
                pen.setColor(muted)
            painter.setPen(pen)
            painter.drawPolyline(self.rings[name])
        painter.setPen(QtGui.QPen(QtGui.QColor("white"), 2))
        painter.drawEllipse(self.center_px, 2.4, 2.4)
        if self.command.axis_name:
            ortho = " · Orto 90°" if ortho_mode.enabled else ""
            painter.drawText(self.center_px + QtCore.QPointF(9, -9),
                             f"{self.command.axis_name}  {self.command.angle:.1f}°{ortho}")

    def eventFilter(self, watched, event):
        types = QtCore.QEvent.Type
        kind = event.type()
        if kind in (types.UngrabMouse, types.Hide):
            self.press = self.pending_axis = None
            return False
        if kind not in (types.MouseMove, types.MouseButtonPress, types.MouseButtonRelease):
            return False
        if not primary_pointer_event(event):
            self.press = self.pending_axis = None
            return False
        if not self.pointer.active():
            return False
        self.refresh()
        pos = event.position()
        if kind == types.MouseMove:
            if self.press is not None or not event.buttons():
                if self.press is not None and (pos - self.press).manhattanLength() >= 5:
                    self.dragged = True
                self.hot = self.pick(pos) if not self.command.axis_name else None
                if self.reference is not None:
                    self.aim(pos)
                elif self.command.last_point is None and self.hot is None:
                    self.pointer.point(self.screen(pos))
                self.update_state()
            return self.press is not None
        try:
            if kind == types.MouseButtonPress:
                self.mouse_down(pos)
            elif self.press is not None:
                self.mouse_up(pos)
            else:
                return False
        except (ValueError, RuntimeError) as error:
            self.press = None
            self.pointer.panel.report(str(error))
        return True

    def screen(self, pos):
        ratio = self.canvas.devicePixelRatioF()
        return round(pos.x() * ratio), self.pointer.view.getSize()[1] - 1 - round(pos.y() * ratio)

    def mouse_down(self, pos):
        self.press = QtCore.QPointF(pos)
        self.dragged = False
        self.pending_axis = None
        if self.command.axis_name is None:
            ring = self.pick(pos)
            if ring:
                self.command.choose(ring)
                self.pending_axis = "ring"
                self.start_reference(pos)
            elif self.command.last_point is None:
                self.pending_axis = "base"
            else:
                self.pending_axis = "miss"
        elif self.reference is None:
            self.pending_axis = "reference" if self.start_reference(pos) else "miss"
        else:
            self.pending_axis = "confirm"

    def mouse_up(self, pos):
        action, start = self.pending_axis, self.press
        self.press = self.pending_axis = None
        panel = self.pointer.panel
        if action == "base":
            screen = self.screen(pos)
            point = self.pointer.point(screen)
            snapper = Gui.Snapper
            if snapper.cursorMode in (None, "passive") and not (snapper.isEnabled("Near") and snapper.snapInfo):
                hit = self.pointer.view.getObjectInfo(screen)
                if hit and hit.get("Object"):
                    point = App.Vector(hit["x"], hit["y"], hit["z"])
            if point is not None:
                panel.accept_click(self.pointer, point)
            return
        if action == "miss":
            panel.report(self.command.prompt)
            return
        if action == "confirm" or self.dragged or (pos - start).manhattanLength() >= 5:
            if self.reference is not None:
                self.aim(pos)
                # Defer cleanup until Qt has finished dispatching this event.
                pointer = self.pointer
                QtCore.QTimer.singleShot(0, lambda: self.confirm() if pointer.active() else None)
            return
        if action == "ring":
            self.command.choose(self.command.axis_name)
            self.reference = None
        panel.entry.setFocus()
        panel.update_prompt()
        panel.report(self.command.prompt)

    def confirm(self):
        try:
            self.pointer.panel.advance(self.command.finish())
        except (ValueError, RuntimeError) as error:
            self.pointer.panel.report(str(error))

    def close(self):
        if isValid(self):
            ortho_mode.changed.disconnect(self.update_state)
        if isValid(self.timer):
            self.timer.stop()
        if self.canvas is not None and isValid(self.canvas):
            self.canvas.removeEventFilter(self)
            self.canvas.setMouseTracking(self.tracking)
            self.canvas.destroyed.disconnect(self.canvas_closed)
            self.canvas = None
        if self.ghost is not None:
            scene = self.ghost.scene
            self.ghost.close()
            scene.unref()
            self.ghost = None
        if isValid(self):
            self.hide()
            self.deleteLater()
