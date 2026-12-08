import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets
from pivy import coin

from .regions import shape_of


VIEWER = "Gui::View3DInventorViewer"
DEGREES_PER_PIXEL = 0.35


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
        if self.drag is not None:
            if kind in (types.ApplicationDeactivate, types.WindowDeactivate, types.UngrabMouse):
                self.drag = None
            elif kind == types.MouseButtonRelease and event.button() == middle:
                self.drag = None
                return True
            elif kind == types.MouseMove:
                if not event.buttons() & middle:
                    self.drag = None
                elif event.modifiers() & shift:
                    self.move(event.globalPosition())
                    return True
                else:
                    self.drag = self.drag[:2] + (event.globalPosition(),)
                    return True
        if (kind == types.MouseButtonPress and isinstance(watched, QtWidgets.QWidget)
                and event.button() == middle and event.modifiers() & shift
                and (watched.inherits(VIEWER) or
                     (watched.inherits("QOpenGLWidget") and watched.parentWidget() is not None
                      and watched.parentWidget().inherits(VIEWER)))):
            view = self.parent().getActiveWindow()
            if view is not None and hasattr(view, "getCameraOrientation"):
                pivot = self.pivot(view)
                self.drag = view, pivot, event.globalPosition()
                return True
        return False

    @staticmethod
    def pivot(view):
        document = App.ActiveDocument
        camera_node = view.getCameraNode()
        if document is not None:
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
                try:
                    box = shape_of(obj).BoundBox
                except ValueError:
                    continue
                if box.isValid() and (frustum is None or frustum.intersect(coin.SbBox3f(
                        box.XMin, box.YMin, box.ZMin, box.XMax, box.YMax, box.ZMax))):
                    bounds.add(box)
            if bounds.isValid():
                return bounds.Center
        orientation = view.getCameraOrientation()
        position = App.Vector(*camera_node.position.getValue().getValue())
        return position + orientation.multVec(App.Vector(0, 0, -camera_node.focalDistance.getValue()))

    def move(self, point):
        view, pivot, previous = self.drag
        if self.parent().getActiveWindow() != view:
            self.drag = None
            return
        self.drag = view, pivot, point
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
