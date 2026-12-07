import math

import Draft
import FreeCAD as App


ALIASES = {
    "L": "LINE", "LINE": "LINE",
    "C": "CIRCLE", "CIRCLE": "CIRCLE",
    "REC": "RECTANG", "RECTANG": "RECTANG", "RECTANGLE": "RECTANG",
}
TOLERANCE = 1e-7


def number(text):
    try:
        value = float(text)
    except ValueError:
        raise ValueError("Inserisci un numero valido. Usa il punto per i decimali.") from None
    if not math.isfinite(value):
        raise ValueError("Inserisci un numero finito.")
    return value


def coordinates(text, reference, *, allow_z=False):
    relative = text.startswith("@")
    if relative and reference is None:
        raise ValueError("Per le coordinate relative serve prima un punto di riferimento.")
    body = text[1:] if relative else text
    if "<" in body:
        parts = body.split("<")
        if len(parts) != 2:
            raise ValueError("Usa la forma @distanza<angolo.")
        distance, degrees = map(number, parts)
        angle = math.radians(degrees)
        point = App.Vector(distance * math.cos(angle), distance * math.sin(angle), 0)
    else:
        parts = body.split(",")
        if len(parts) not in (2, 3):
            raise ValueError("Usa x,y oppure @dx,dy. Esempio: @100,0.")
        values = list(map(number, parts))
        z = values[2] if len(values) == 3 else 0
        if z and not allow_z:
            raise ValueError("Il piano di disegno di questo prototipo è XY, con Z = 0.")
        point = App.Vector(values[0], values[1], z)
    result = reference + point if relative else point
    if not all(math.isfinite(value) for value in (result.x, result.y, result.z)):
        raise ValueError("Le coordinate superano l'intervallo numerico.")
    return result


def rectangle_corners(first, opposite):
    return (first, App.Vector(opposite.x, first.y, 0), opposite,
            App.Vector(first.x, opposite.y, 0))


class Drawing:
    """One active drawing command, tied to the document where it started."""

    project_to_xy = True
    result = None

    def __init__(self, command, document):
        self.command = command
        self.document = document
        self.points = []
        self.diameter = False

    @property
    def last_point(self):
        return self.points[-1] if self.points else None

    @property
    def prompt(self):
        if self.command == "LINE":
            if not self.points:
                return "LINE · Primo punto"
            options = "Invio per terminare, C per chiudere" if len(self.points) > 2 else "Invio per terminare"
            return f"LINE · Punto successivo ({options})"
        if self.command == "RECTANG":
            return "RECTANG · Angolo opposto" if self.points else "RECTANG · Primo angolo"
        if not self.points:
            return "CIRCLE · Centro"
        return "CIRCLE · Diametro" if self.diameter else "CIRCLE · Raggio (D per diametro)"

    def feed(self, text):
        """Advance the command. Return True when it has finished."""
        if self.command == "LINE" and self.points:
            if not text:
                return True
            if text.upper() in ("C", "CLOSE", "CHIUDI") and len(self.points) > 2:
                if (self.last_point - self.points[0]).Length > TOLERANCE:
                    self._create(Draft.make_line, self.last_point, self.points[0])
                return True
        if self.command == "CIRCLE" and self.points:
            if text.upper() in ("D", "DIAMETER", "DIAMETRO"):
                self.diameter = True
                return False
            if text and not any(separator in text for separator in (",", "<", "@")):
                distance = number(text)
                self._circle(distance / 2 if self.diameter else distance)
                return True
        if not text:
            return False
        return self.accept_point(coordinates(text, self.last_point))

    def accept_point(self, point):
        if not self.points:
            self.points.append(point)
            return False
        start = self.last_point
        if self.command == "LINE":
            if (point - start).Length <= TOLERANCE:
                raise ValueError("Il punto successivo deve essere diverso dal precedente.")
            self._create(Draft.make_line, start, point)
            self.points.append(point)
            return False
        if self.command == "CIRCLE":
            distance = (point - start).Length
            self._circle(distance / 2 if self.diameter else distance)
        else:
            length = abs(point.x - start.x)
            height = abs(point.y - start.y)
            if min(length, height) <= TOLERANCE:
                raise ValueError("Il rettangolo deve avere larghezza e altezza maggiori di zero.")
            corner = App.Vector(min(point.x, start.x), min(point.y, start.y), 0)
            self._create(Draft.make_rectangle, length, height, placement=self._placement(corner), face=False)
        return True

    def preview(self, point):
        if self.last_point is None:
            return ()
        start = self.last_point
        if self.command == "LINE":
            return (start, point)
        if self.command == "RECTANG":
            return (*rectangle_corners(start, point), start)
        radius = (point - start).Length / (2 if self.diameter else 1)
        return tuple(start + App.Vector(radius * math.cos(angle), radius * math.sin(angle), 0)
                     for angle in (math.tau * index / 48 for index in range(49)))

    def _circle(self, radius):
        if not math.isfinite(radius) or radius <= TOLERANCE:
            raise ValueError("Il raggio deve essere maggiore di zero.")
        self._create(Draft.make_circle, radius, placement=self._placement(self.last_point), face=False)

    @staticmethod
    def _placement(point):
        return App.Placement(point, App.Rotation())

    def _create(self, factory, *args, **kwargs):
        if App.ActiveDocument != self.document:
            raise RuntimeError("Il documento attivo è cambiato.")
        self.document.openTransaction(self.command)
        try:
            obj = factory(*args, **kwargs)
            if obj is None:
                raise RuntimeError("FreeCAD non ha creato l'entità.")
            self.document.recompute()
            if obj.Shape.isNull():
                raise RuntimeError("FreeCAD non ha generato una geometria valida.")
            self.document.commitTransaction()
        except Exception:
            self.document.abortTransaction()
            raise
