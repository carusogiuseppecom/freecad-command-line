"""A constant-width vertical wall along an open or closed polyline."""

import math

import FreeCAD as App
import Part

from .drawing import TOLERANCE, coordinates, number
from .editing import transaction


_ALIGNMENTS = {
    "C": "center", "CENTRO": "center", "CENTER": "center",
    "S": "left", "SINISTRA": "left", "L": "left", "LEFT": "left",
    "D": "right", "DESTRA": "right", "R": "right", "RIGHT": "right",
}
_LABELS = {"center": "Centro", "left": "Sinistra", "right": "Destra"}
_OPTIONS = {
    "H": "height", "A": "height", "ALTEZZA": "height", "HEIGHT": "height",
    "W": "width", "L": "width", "LARGHEZZA": "width", "WIDTH": "width",
    "J": "alignment", "ALLINEAMENTO": "alignment", "GIUSTIFICAZIONE": "alignment",
}


def _boundaries(points, width, alignment, closed):
    """Intersect the two offset lines at each joint for a mitered outline."""
    starts = points if closed else points[:-1]
    ends = [*points[1:], points[0]] if closed else points[1:]
    normals = []
    for a, b in zip(starts, ends):
        delta = b - a
        if delta.Length <= TOLERANCE:
            raise ValueError("Il percorso contiene due vertici consecutivi coincidenti.")
        normals.append(App.Vector(-delta.y, delta.x, 0) / delta.Length)
    if not normals:
        raise ValueError("Indica almeno due punti del percorso.")

    left = {"left": width, "center": width / 2, "right": 0.0}[alignment]
    sides = ([], [])
    for i, point in enumerate(points):
        if not closed and i in (0, len(points) - 1):
            miter = normals[0 if i == 0 else -1]
        else:
            previous, following = normals[i - 1], normals[i]
            bisector = previous + following
            denom = bisector.dot(previous)
            if denom <= 1e-12:
                raise ValueError("Il percorso inverte la direzione nello stesso giunto.")
            miter = bisector / denom
        sides[0].append(point + miter * left)
        sides[1].append(point + miter * (left - width))
    return sides


def _wall_shape(points, width, height, alignment, closed):
    left, right = _boundaries(points, width, alignment, closed)
    # An offset that runs backwards through a joint has consumed an entire
    # wall segment. Building its face would silently introduce an overlap.
    for i in range(len(points) if closed else len(points) - 1):
        j = (i + 1) % len(points)
        delta = points[j] - points[i]
        if any((side[j] - side[i]).dot(delta) <= TOLERANCE * delta.Length for side in (left, right)):
            raise ValueError("La larghezza è eccessiva per i giunti del percorso.")
    if closed:
        loops = [Part.makePolygon([*side, side[0]]) for side in (left, right)]
        face = Part.makeFace(loops, "Part::FaceMakerBullseye")
    else:
        face = Part.Face(Part.makePolygon([*left, *reversed(right), left[0]]))
    if (face.isNull() or not face.isValid() or len(face.Faces) != 1 or
            (closed and len(face.Faces[0].Wires) != 2)):
        raise ValueError("Il contorno della parete si interseca. Controlla percorso e larghezza.")
    solid = face.Faces[0].extrude(App.Vector(0, 0, height))
    if solid.isNull() or len(solid.Solids) != 1 or not solid.isValid():
        raise ValueError("Il percorso non genera un unico solido valido.")
    if solid.Volume < 0:
        solid.reverse()
    return solid


class PolySolidPoints:
    command = "POLYSOLID"
    project_to_xy = False

    def __init__(self, document):
        self.document = document
        self.points = []
        self.height = 100.0
        self.width = 10.0
        self.alignment = "center"
        self.stage = "path"
        self.result = None
        self.created_object = None

    @property
    def last_point(self):
        return self.points[-1] if self.points else None

    @property
    def prompt(self):
        if self.stage == "height":
            return f"POLYSOLID · Altezza in mm <{self.height:g}> (negativa verso il basso)"
        if self.stage == "width":
            return f"POLYSOLID · Larghezza in mm <{self.width:g}>"
        if self.stage == "alignment":
            return f"POLYSOLID · Allineamento C/Centro, S/Sinistra o D/Destra <{_LABELS[self.alignment]}>"
        step = "Primo punto" if not self.points else "Punto successivo"
        if len(self.points) >= 2:
            step += ", Invio per creare"
        if len(self.points) >= 3:
            step += ", C per chiudere"
        return (f"POLYSOLID · {step} · H Altezza {self.height:g} mm · "
                f"W Larghezza {self.width:g} mm · J Allineamento {_LABELS[self.alignment]}")

    def _on_path_plane(self, point):
        return App.Vector(point.x, point.y, self.points[0].z if self.points else point.z)

    def accept_point(self, point):
        if self.stage != "path":
            raise ValueError("Completa l'opzione sulla riga di comando.")
        point = self._on_path_plane(point)
        if not all(math.isfinite(v) for v in point):
            raise ValueError("Scegli un punto con coordinate finite.")
        if self.points and (point - self.last_point).Length <= TOLERANCE:
            raise ValueError("Il nuovo punto coincide con il vertice precedente.")
        if len(self.points) >= 3 and (point - self.points[0]).Length <= TOLERANCE:
            return self._finish(closed=True)
        if len(self.points) >= 2:
            incoming = self.points[-1] - self.points[-2]
            outgoing = point - self.points[-1]
            if (incoming / incoming.Length + outgoing / outgoing.Length).Length <= 1e-6:
                raise ValueError("Il percorso inverte la direzione nello stesso giunto.")
        self.points.append(point)
        return False

    def feed(self, text):
        text = text.strip().upper()
        if self.stage != "path" and not text:
            self.stage = "path"
            return False
        if self.stage == "alignment":
            try:
                self.alignment = _ALIGNMENTS[text]
            except KeyError:
                raise ValueError("Scegli Centro, Sinistra o Destra.") from None
            self.stage = "path"
            return False
        if self.stage in ("height", "width"):
            value = number(text.replace(",", "."))
            if self.stage == "height" and abs(value) <= TOLERANCE:
                raise ValueError("L'altezza deve essere diversa da zero.")
            if self.stage == "width" and value <= TOLERANCE:
                raise ValueError("La larghezza deve essere positiva.")
            setattr(self, self.stage, value)
            self.stage = "path"
            return False
        if not text:
            return self._finish(closed=False)
        if text in ("C", "CHIUDI", "CLOSE"):
            return self._finish(closed=True)
        if text in ("U", "UNDO", "ANNULLA"):
            if self.points:
                self.points.pop()
            return False
        words = text.split(maxsplit=1)
        if words[0] in _OPTIONS:
            self.stage = _OPTIONS[words[0]]
            return self.feed(words[1]) if len(words) == 2 else False
        return self.accept_point(coordinates(text, self.last_point, allow_z=True))

    def _preview_points(self, point):
        points = self.points[:]
        if point is not None and self.stage == "path":
            candidate = self._on_path_plane(point)
            if not points or (candidate - points[-1]).Length > TOLERANCE:
                points.append(candidate)
        return points

    def preview(self, point):
        return self._preview_points(point)

    def preview_paths(self, point):
        points = self._preview_points(point)
        if len(points) < 2:
            return []
        closed = len(points) > 3 and (points[0] - points[-1]).Length <= TOLERANCE
        if closed:
            points.pop()
        try:
            left, right = _boundaries(points, self.width, self.alignment, closed)
        except ValueError:
            return [points]
        loops = [[*left, left[0]], [*right, right[0]]] if closed else [
            [*left, *reversed(right), left[0]]]
        elevation = App.Vector(0, 0, self.height)
        paths = []
        for loop in loops:
            roof = [vertex + elevation for vertex in loop]
            paths.extend((loop, roof))
            paths.extend([base, top] for base, top in zip(loop[:-1], roof[:-1]))
        return paths

    def _finish(self, closed):
        if len(self.points) < (3 if closed else 2):
            raise ValueError("Servono almeno tre punti per chiudere." if closed else
                             "Indica almeno due punti del percorso prima di premere Invio.")
        try:
            shape = _wall_shape(self.points, self.width, self.height, self.alignment, closed)
        except Part.OCCError as error:
            raise ValueError("Il contorno della parete non è valido. Controlla percorso e larghezza.") from error
        with transaction(self.document, self.command):
            obj = self.document.addObject("Part::Feature", "PolySolid")
            obj.Shape = shape
        self.created_object = obj
        self.result = f"POLYSOLID · Parete creata · H {self.height:g} mm · W {self.width:g} mm"
        return True
