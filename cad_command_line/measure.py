import math

import FreeCADGui as Gui
import Part
from PySide import QtCore
from pivy import coin

from .drawing import TOLERANCE, coordinates
from .regions import planar_faces
from .view_styles import _model_root


OPTIONS = {
    "D": "distance", "DISTANZA": "distance", "DISTANCE": "distance",
    "R": "radius", "RAGGIO": "radius", "RADIUS": "radius",
    "A": "angle", "ANGOLO": "angle", "ANGLE": "angle",
    "AR": "area", "AREA": "area",
    "AR P": "polygon", "AREA P": "polygon",
    "V": "volume", "VOLUME": "volume",
    "Q": "quick", "RAPIDA": "quick", "QUICK": "quick",
}
MEASURE_PROMPT = "MEA · D Distanza / R Raggio / A Angolo / AR Area / V Volume / Q Rapida"


class MeasureView:
    """Temporarily suppress the 3D view's native hover highlight during MEA."""

    def __init__(self, panel, view):
        if not hasattr(view, "getSceneGraph"):
            raise ValueError("Per misurare, attiva prima una vista 3D.")
        self.panel = panel
        self.view = view
        field = _model_root(view).getField("preselectionMode")
        self.previous = field.getValue()
        self.event_type = coin.SoKeyboardEvent.getClassTypeId()
        Gui.Selection.clearPreselection()
        try:
            if not field.set("OFF"):
                raise RuntimeError("Impossibile sospendere la pre-evidenziazione della vista.")
            self.handle = view.addEventCallbackPivy(self.event_type, self.key)
        except Exception:
            field.setValue(self.previous)
            raise

    def key(self, callback):
        # The options prompt has no point or selection handler of its own.
        event = callback.getEvent()
        if (self.panel.measure_menu and event.getState() == coin.SoButtonEvent.DOWN
                and event.getKey() == coin.SoKeyboardEvent.ESCAPE):
            callback.setHandled()
            QtCore.QTimer.singleShot(0, lambda: self.panel.cancel() if self.panel.measure_view is self else None)

    def close(self):
        try:
            if self.view.getSceneGraph() is None:
                return
            try:
                _model_root(self.view).getField("preselectionMode").setValue(self.previous)
            finally:
                self.view.removeEventCallbackPivy(self.event_type, self.handle)
        except (ReferenceError, RuntimeError):
            pass  # The 3D view can be destroyed before its document's change signal.


def format_area(faces):
    area = sum(face.Area for face in faces)
    perimeter = sum(face.Length for face in faces)
    return f"Area {area:.7g} mm² · Perimetro {perimeter:.7g} mm"


def measure_shapes(kind, shapes):
    if not shapes:
        raise ValueError("Seleziona la geometria da misurare e premi Invio.")
    if kind == "radius":
        edges = [edge for shape in shapes for edge in shape.Edges]
        if len(edges) != 1 or not isinstance(edges[0].Curve, Part.Circle):
            raise ValueError("Seleziona un solo cerchio o il bordo di un arco circolare.")
        return format_radius(edges[0].Curve.Radius)
    if kind == "volume":
        if any(not shape.Solids for shape in shapes):
            raise ValueError("Seleziona solo solidi chiusi per misurare il volume.")
        return f"Volume {sum(shape.Volume for shape in shapes):.7g} mm³"

    faces, boundaries = [], []
    for shape in shapes:
        if shape.ShapeType == "Face" and isinstance(shape.Surface, Part.Plane) and shape.isValid():
            faces.append(shape)
        else:
            boundaries.append(shape)
    if boundaries:
        faces.extend(planar_faces(boundaries))
    return format_area(faces)


def format_radius(radius):
    return f"Raggio {radius:.7g} mm · Diametro {2 * radius:.7g} mm"


def quick_measure(shape):
    if shape.ShapeType == "Edge":
        if isinstance(shape.Curve, Part.Circle):
            return format_radius(shape.Curve.Radius)
        return f"Lunghezza {shape.Length:.7g} mm"
    if shape.ShapeType == "Face":
        return format_area([shape])
    return ""


class PointMeasure:
    def __init__(self, mode, document):
        self.mode = mode
        self.document = document
        self.points = []
        self.result = None
        self.project_to_xy = mode == "polygon"

    @property
    def last_point(self):
        return self.points[-1] if self.points else None

    @property
    def prompt(self):
        if self.mode == "distance":
            return "MEA D · Secondo punto" if self.points else "MEA D · Primo punto"
        if self.mode == "angle":
            return ("MEA A · Vertice", "MEA A · Punto sul primo lato", "MEA A · Punto sul secondo lato")[len(self.points)]
        return "MEA AR P · Punto del perimetro (Invio per chiudere)"

    def feed(self, text):
        if text:
            return self.accept_point(coordinates(text, self.last_point, allow_z=not self.project_to_xy))
        if self.mode != "polygon":
            return False
        if len(self.points) < 3:
            raise ValueError("Servono almeno tre punti per delimitare un'area.")
        points = self.points if (self.points[0] - self.points[-1]).Length <= TOLERANCE else [*self.points, self.points[0]]
        self.result = format_area(planar_faces([Part.makePolygon(points)]))
        return True

    def accept_point(self, point):
        if self.mode == "distance" and self.points:
            delta = point - self.points[0]
            self.result = f"Distanza {delta.Length:.7g} mm · ΔX {delta.x:.7g} · ΔY {delta.y:.7g} · ΔZ {delta.z:.7g} mm"
            return True
        if self.mode == "angle" and self.points:
            direction = point - self.points[0]
            if direction.Length <= TOLERANCE:
                raise ValueError("Il punto del lato deve essere diverso dal vertice.")
            if len(self.points) == 2:
                angle = math.degrees((self.points[1] - self.points[0]).getAngle(direction))
                self.result = f"Angolo {angle:.7g}°"
                return True
        if self.mode == "polygon" and self.points and (point - self.last_point).Length <= TOLERANCE:
            raise ValueError("Scegli un punto diverso dal precedente.")
        self.points.append(point)
        return False

    def preview(self, point):
        if not self.points:
            return ()
        if self.mode == "angle" and len(self.points) == 2:
            return (self.points[1], self.points[0], point)
        return (*self.points, point)
