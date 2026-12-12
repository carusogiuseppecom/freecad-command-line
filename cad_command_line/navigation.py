import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtWidgets
from pivy import coin

from .reference_edge import world_shape
from .regions import shape_of


VIEWER = "Gui::View3DInventorViewer"
NAVIGATION_BUTTONS = QtCore.Qt.MouseButton.MiddleButton | QtCore.Qt.MouseButton.RightButton
DEGREES_PER_PIXEL = 0.35
# Coin boxes use single precision; an empty box starts with FLT_MAX as its minimum.
_COIN_FLOAT_MAX = coin.SbBox3f().getMin()[0]


def _coin_box(bounds):
    if not bounds.isValid():
        return None
    corners = (bounds.XMin, bounds.YMin, bounds.ZMin, bounds.XMax, bounds.YMax, bounds.ZMax)
    if not all(abs(value) <= _COIN_FLOAT_MAX for value in corners):
        return None  # OCC represents unbounded axes and planes with coordinates of ±1e100.
    return coin.SbBox3f(*corners)


def primary_pointer_event(event):
    """A mouse event for hover or left picking, including the release's changed button."""
    buttons = event.button() | event.buttons()
    return buttons in (QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.LeftButton)


def _object_center(view, document, screen):
    hit = view.getObjectInfo(screen) or {}
    root = hit.get("ParentObject") or document.getObject(hit.get("Object", ""))
    if root is None or root.Document != document:
        return None
    path = hit.get("SubName") or hit.get("Component") or ""
    # Strip the element name (including any topological mapping) to use the
    # whole displayed instance of the clicked component, in world coordinates.
    prefix, separator, _ = path.split(";", 1)[0].rpartition(".")
    try:
        shape = world_shape(root, prefix + separator) if prefix else shape_of(root)
        bounds = shape.BoundBox
    except (Part.OCCError, ReferenceError, RuntimeError, ValueError):
        return None
    return bounds.Center if _coin_box(bounds) is not None else None


class WorkbenchOrbit(QtCore.QObject):
    """Orbit the camera with Shift and the middle button in the 3D viewport."""

    def __init__(self):
        super().__init__(Gui.getMainWindow())
        self.drag = None
        self.parent().mainWindowClosed.connect(self.disable)

    def enable(self):
        QtWidgets.QApplication.instance().installEventFilter(self)

    def disable(self):
        QtWidgets.QApplication.instance().removeEventFilter(self)
        self.drag = None

    def eventFilter(self, watched, event):
        kind = event.type()
        middle = QtCore.Qt.MouseButton.MiddleButton
        shift = QtCore.Qt.KeyboardModifier.ShiftModifier
        types = QtCore.QEvent.Type
        if kind in (types.ApplicationDeactivate, types.WindowDeactivate, types.UngrabMouse):
            self.drag = None
            return False
        if kind not in (types.MouseButtonPress, types.MouseButtonDblClick, types.MouseMove, types.MouseButtonRelease):
            return False
        # QApplication sees each platform mouse event at the QWindow level
        # before Qt forwards it to the widget and manages its implicit grab.
        if not isinstance(watched, QtWidgets.QWidget):
            return False
        # A fresh middle press starts an independent gesture, even if a popup
        # or a window switch prevented delivery of the previous release.
        if kind in (types.MouseButtonPress, types.MouseButtonDblClick) and event.button() == middle:
            self.drag = None
        if self.drag is not None:
            owner = self.drag[3]
            if kind == types.MouseButtonRelease and event.button() == middle:
                self.drag = None
                return watched == owner
            if kind == types.MouseMove and watched == owner:
                if not event.buttons() & middle:
                    self.drag = None
                else:
                    # The press belongs to the orbit; native pan needs its own
                    # middle press. Finish this gesture even if Shift comes up first.
                    self.move(event.globalPosition())
                    return True
        if (kind not in (types.MouseButtonPress, types.MouseButtonDblClick) or event.button() != middle or
                event.buttons() != middle or event.modifiers() != shift):
            return False
        view = self.parent().getActiveWindow()
        if not hasattr(view, "graphicsView"):
            return False
        viewer = view.graphicsView()
        if watched != viewer and not (watched.inherits("QOpenGLWidget") and watched.parentWidget() == viewer):
            return False
        local = event.position()
        ratio = watched.devicePixelRatioF()
        screen = round(local.x() * ratio), view.getSize()[1] - 1 - round(local.y() * ratio)
        self.drag = view, self.pivot(view, screen), event.globalPosition(), watched
        return True

    @staticmethod
    def pivot(view, screen=None):
        document = App.ActiveDocument
        camera_node = view.getCameraNode()
        if document is not None:
            if screen is not None:
                center = _object_center(view, document, screen)
                if center is not None:
                    return center
            objects = Gui.Selection.getSelection(document.Name)
            frustum = None
            if not objects:
                width, height = view.getSize()
                frustum = camera_node.getViewVolume(width / max(1, height))
                objects = document.Objects
            bounds = App.BoundBox()
            for obj in objects:
                if not getattr(obj, "Visibility", False) or not hasattr(obj, "Shape"):
                    continue
                if obj.Parents and not any(all(member.Visibility for member in root.getSubObjectList(path))
                                           for root, path in obj.Parents):
                    continue  # Origin's children can report Visibility=True while Origin itself is hidden.
                try:
                    box = shape_of(obj).BoundBox
                except ValueError:
                    continue
                projected = _coin_box(box)
                if projected is not None and (frustum is None or frustum.intersect(projected)):
                    bounds.add(box)
            if bounds.isValid():
                return bounds.Center
        orientation = view.getCameraOrientation()
        position = App.Vector(*camera_node.position.getValue().getValue())
        return position + orientation.multVec(App.Vector(0, 0, -camera_node.focalDistance.getValue()))

    def move(self, point):
        view, pivot, previous, owner = self.drag
        if self.parent().getActiveWindow() != view:
            self.drag = None
            return
        self.drag = view, pivot, point, owner
        delta = point - previous
        if delta.isNull():
            return
        current = view.getCameraOrientation()
        # Horizontal drags orbit around drawing Z, even in an isometric view.
        azimuth = App.Rotation(App.Vector(0, 0, 1), -delta.x() * DEGREES_PER_PIXEL)
        tilt = App.Rotation(App.Vector(1, 0, 0), -delta.y() * DEGREES_PER_PIXEL)
        updated = azimuth * current * tilt
        camera = view.getCameraNode()
        position = App.Vector(*camera.position.getValue().getValue())
        position = pivot + (updated * current.inverted()).multVec(position - pivot)
        camera.orientation.setValue(updated.Q)
        camera.position.setValue(position.x, position.y, position.z)
        view.redraw()
