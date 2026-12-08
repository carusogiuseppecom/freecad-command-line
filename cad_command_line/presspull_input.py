"""Distance entry and a transient outline of the face moved by PRESSPULL."""

import math

import FreeCAD as App
import FreeCADGui as Gui
import Part
from pivy import coin

from . import presspull
from .drawing import TOLERANCE, number


class PressPullPoints:
    command = "PRESSPULL"
    project_to_xy = False
    result = ""
    prompt = "PRESSPULL · Distanza in mm (+ verso la normale, − in senso opposto), oppure clicca"

    def __init__(self, document, source, face_name, picked_point=None):
        self.document = document
        self.source = source
        self.source_name = source.Name
        self.face_name = face_name
        self.face, self.normal = presspull.face_geometry(source, face_name)
        self.last_point = self.face.CenterOfMass
        if picked_point is not None and self.face.distToShape(Part.Vertex(picked_point))[0] < 1e-5:
            self.last_point = picked_point

    def feed(self, text):
        return self.finish(number(text.replace(",", ".")))

    def accept_point(self, point):
        return self.finish((point - self.last_point).dot(self.normal))

    def finish(self, distance):
        if self.document.getObject(self.source_name) != self.source:
            raise ValueError("La faccia di partenza è cambiata. Premi Esc e riselezionala.")
        result = presspull.apply(self.document, self.source, self.face_name, distance,
                                 expected=(self.face, self.normal))
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(result)
        self.result = f"PRESSPULL · {distance:+g} mm"
        return True

    def point_at(self, pointer, screen):
        base, normal = self.last_point, self.normal
        origin = pointer.view.getPointOnScreen(base)
        if math.hypot(screen[0] - origin[0], screen[1] - origin[1]) <= 1:
            return base
        _, sight = pointer.mouse_ray(origin)
        point, ray = pointer.mouse_ray(screen)
        # Intersect the mouse ray with the plane containing the normal and
        # facing the camera. Keep this plane fixed throughout the drag.
        plane_normal = sight - normal * sight.dot(normal)
        if plane_normal.Length < 0.14:
            # A normal pointing into the camera has no screen-space direction.
            up = pointer.view.getCameraOrientation().multVec(App.Vector(0, 1, 0))
            depth_scale = (base - point).dot(sight) / ray.dot(sight)
            distance = (point + ray * depth_scale - base).dot(up)
            if normal.dot(sight) > 0:
                distance = -distance
        else:
            denominator = ray.dot(plane_normal)
            if abs(denominator) < TOLERANCE:
                return None
            point = point + ray * ((base - point).dot(plane_normal) / denominator)
            distance = (point - base).dot(normal)
        return base + normal * distance if math.isfinite(distance) else None


class FacePreview:
    """Translate a cached outline, including holes, without touching the model."""

    def __init__(self, pointer):
        face = pointer.command.face
        self.scene = pointer.scene
        self.root = coin.SoAnnotation()
        self.root.setName("CadLinePressPullPreview")
        style = coin.SoPickStyle()
        style.style = coin.SoPickStyle.UNPICKABLE
        self.root.addChild(style)
        pen = coin.SoDrawStyle()
        pen.lineWidth = 2
        self.root.addChild(pen)
        color = coin.SoBaseColor()
        color.rgb = (0.25, 0.84, 1.0)
        self.root.addChild(color)
        self.translation = coin.SoTranslation()
        self.root.addChild(self.translation)
        coords = coin.SoCoordinate3()
        lines = coin.SoLineSet()
        tolerance = max(0.001, face.BoundBox.DiagonalLength / 1000)
        paths = [edge.discretize(Deflection=tolerance) for edge in face.Edges if not edge.Degenerated]
        points = [tuple(p) for path in paths for p in path]
        coords.point.setValues(0, len(points), points)
        lines.numVertices.setValues(0, len(paths), [len(path) for path in paths])
        self.root.addChild(coords)
        self.root.addChild(lines)
        self.scene.addChild(self.root)

    def update(self, delta):
        self.translation.translation.setValue(*delta)

    def close(self):
        if self.scene.findChild(self.root) >= 0:
            self.scene.removeChild(self.root)
