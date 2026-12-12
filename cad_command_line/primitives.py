"""Interactive solids with dimensions in millimetres."""

import math
import re

import FreeCAD as App
import Part

from .drawing import BOX_AXES, TOLERANCE, coordinates, number
from .editing import transaction


ALIASES = {
    "CYLINDER": "CYLINDER", "CILINDRO": "CYLINDER",
    "CONE": "CONE", "CONO": "CONE",
    "PYRAMID": "PYRAMID", "PIRAMIDE": "PYRAMID",
    "WEDGE": "WEDGE", "CUNEO": "WEDGE",
    "TORUS": "TORUS", "TORO": "TORUS",
}
X = App.Vector(1, 0, 0)
Y = App.Vector(0, 1, 0)
Z = App.Vector(0, 0, 1)
_AXES = (X, Y, Z)


def _ring(center, radius, count=48, angle=0, u=X, v=Y):
    points = []
    for i in range(count):
        theta = angle + math.tau * i / count
        points.append(center + u * (radius * math.cos(theta)) + v * (radius * math.sin(theta)))
    return (*points, points[0])


class PrimitivePoints:
    project_to_xy = False

    def __init__(self, name, document):
        self.command = ALIASES[name]
        self.document = document
        self.origin = None
        self.stage = "origin"
        self.base_plane = "XY"
        self.choosing_sides = False
        self.side_count = 4
        self.angle = 0.0
        self.radius = 0.0
        self.top_radius = 0.0
        self.width = self.depth = 0.0
        self.diameter = False
        self.result = None

    @property
    def last_point(self):
        if self.command == "WEDGE" and self.stage == "height":
            return self.origin + App.Vector(self.width, self.depth, 0)
        return self.origin

    @property
    def height_origin(self):
        return self.last_point if self.stage == "height" else None

    @property
    def height_axis(self):
        return _AXES[BOX_AXES[self.base_plane][2]]

    @property
    def prompt(self):
        stage = self.stage
        if self.choosing_sides:
            request = f"Numero di lati 3–32 (Invio per {self.side_count})"
        elif stage == "origin":
            request = "Primo angolo della base" if self.command == "WEDGE" else "Centro"
            if self.command == "PYRAMID":
                request += f" o L per cambiare i {self.side_count} lati"
        elif stage == "radius":
            size = "Diametro" if self.diameter else "Raggio"
            if self.command == "PYRAMID":
                request = f"{size} ai vertici o L per scegliere i lati"
            elif self.command == "TORUS":
                request = f"{size} della circonferenza centrale"
            else:
                request = f"{size} della base"
            if not self.diameter:
                request += " (D per diametro)"
        elif stage == "corner":
            request = "Angolo opposto della base o lato X in mm"
        elif stage == "depth":
            request = "Lato Y in mm o punto opposto"
        elif stage == "top":
            request = "Raggio superiore in mm (0 per il vertice)"
        elif stage == "tube":
            request = "Raggio del tubo in mm o punto sulla superficie"
        else:
            axis = "XYZ"[BOX_AXES[self.base_plane][2]]
            request = f"Altezza lungo {axis} in mm o punto di quota"
            if self.command == "CONE":
                request += " (T per il raggio superiore)"
        if self.command == "CYLINDER" and stage in ("origin", "radius"):
            request = f"Base {self.base_plane} · {request} · XY/XZ/YZ per cambiare piano"
        return f"{self.command} · {request}"

    def feed(self, text):
        option = text.strip().upper()
        if self.choosing_sides:
            if option:
                value = number(option)
                if not value.is_integer() or not 3 <= value <= 32:
                    raise ValueError("Scegli un numero intero di lati da 3 a 32.")
                self.side_count = int(value)
            self.choosing_sides = False
            return False
        if not option:
            return False
        if self.command == "CYLINDER" and self.stage in ("origin", "radius") and len(option) == 2:
            plane = "".join(sorted(option))
            if plane in BOX_AXES:
                self.base_plane = plane
                return False
        if self.command == "PYRAMID" and self.stage in ("origin", "radius") and option in ("L", "LATI", "S", "SIDES"):
            self.choosing_sides = True
            return False
        if self.stage == "radius" and option in ("D", "DIAMETRO", "DIAMETER"):
            self.diameter = True
            return False
        if self.command == "CONE" and self.stage == "height" and option in ("T", "TOP", "SUPERIORE"):
            self.stage = "top"
            return False
        decimal_comma = self.stage not in ("origin", "corner") and re.fullmatch(r"[+-]?\d+,\d+(?:E[+-]?\d+)?", option)
        if self.stage != "origin" and (decimal_comma or not any(c in option for c in ",<@")):
            return self._size(number(option.replace(",", ".")))
        return self.accept_point(coordinates(option, self.last_point, allow_z=True))

    def accept_point(self, point):
        if not all(math.isfinite(value) for value in point):
            raise ValueError("Le coordinate devono essere finite.")
        if self.choosing_sides:
            raise ValueError("Digita il numero dei lati e premi Invio.")
        if self.stage == "origin":
            self.origin = App.Vector(point)
            self.stage = "corner" if self.command == "WEDGE" else "radius"
            return False
        delta = point - self.origin
        if self.stage == "corner":
            if min(abs(delta.x), abs(delta.y)) <= TOLERANCE:
                raise ValueError("I due lati della base devono essere diversi da zero.")
            self.width, self.depth = delta.x, delta.y
            self.stage = "height"
            return False
        if self.stage == "depth":
            return self._size(delta.y)
        a, b, normal = BOX_AXES[self.base_plane]
        if self.stage == "height":
            return self._size(delta[normal])
        radial = math.hypot(delta[a], delta[b])
        if self.stage == "tube":
            return self._size(math.hypot(radial - self.radius, delta.z))
        if self.stage == "radius":
            self.angle = math.atan2(delta[b], delta[a])
        return self._size(radial)

    def _size(self, value):
        if not math.isfinite(value):
            raise ValueError("Inserisci una misura finita.")
        if self.stage == "top":
            if value < 0 or abs(value - self.radius) <= TOLERANCE:
                raise ValueError("Il raggio superiore deve essere ≥ 0 e diverso dal raggio di base.")
            self.top_radius = value
            self.stage = "height"
            return False
        if abs(value) <= TOLERANCE:
            raise ValueError("Inserisci una misura diversa da zero.")
        if self.stage == "radius":
            radius = value / 2 if self.diameter else value
            if radius <= TOLERANCE:
                raise ValueError("Il raggio deve essere positivo.")
            self.radius = radius
            self.stage = "tube" if self.command == "TORUS" else "height"
        elif self.stage == "corner":
            self.width = value
            self.stage = "depth"
        elif self.stage == "depth":
            self.depth = value
            self.stage = "height"
        else:
            if self.stage == "tube" and not TOLERANCE < value < self.radius - TOLERANCE:
                raise ValueError("Il raggio del tubo deve essere positivo e minore del raggio centrale.")
            self._create(value)
            return True
        return False

    def _create(self, dimension):
        doc = self.document
        try:
            with transaction(doc, self.command):
                if self.command == "PYRAMID":
                    solid = self._pyramid(dimension)
                elif self.command == "WEDGE":
                    solid = self._wedge(dimension)
                elif self.command == "TORUS":
                    solid = doc.addObject("Part::Torus", "Torus")
                    solid.Radius1, solid.Radius2 = self.radius, dimension
                    solid.Placement.Base = self.origin
                else:
                    if self.command == "CYLINDER":
                        solid = doc.addObject("Part::Cylinder", "Cylinder")
                        solid.Radius = self.radius
                    else:
                        solid = doc.addObject("Part::Cone", "Cone")
                        solid.Radius1, solid.Radius2 = self.radius, self.top_radius
                    solid.Height = abs(dimension)
                    a, b, _ = BOX_AXES[self.base_plane]
                    direction = -self.height_axis if dimension < 0 else self.height_axis
                    rotation = App.Rotation(_AXES[a], _AXES[b], direction, "ZXY")
                    solid.Placement = App.Placement(self.origin, rotation)
                doc.recompute()
                shape = solid.Shape
                if shape.isNull() or len(shape.Solids) != 1 or not shape.isValid() or shape.Volume <= 0:
                    raise ValueError("FreeCAD non ha prodotto un solido valido. Controlla le dimensioni.")
        except Part.OCCError as error:
            raise ValueError("FreeCAD non riesce a costruire il solido con queste dimensioni.") from error
        self.result = f"{self.command} · Creato {solid.Label}"

    def _pyramid(self, height):
        doc = self.document
        base = doc.addObject("Part::RegularPolygon", "PyramidBase")
        base.Polygon, base.Circumradius = self.side_count, self.radius
        base.Placement = App.Placement(self.origin, App.Rotation(Z, math.degrees(self.angle)))
        apex = doc.addObject("Part::Vertex", "PyramidApex")
        apex.X, apex.Y, apex.Z = self.origin.x, self.origin.y, self.origin.z + height
        result = doc.addObject("Part::Loft", "Pyramid")
        result.Sections = [base, apex]
        result.Solid = True
        result.Ruled = True
        base.Visibility = apex.Visibility = False
        return result

    def _wedge(self, height):
        result = self.document.addObject("Part::Wedge", "Wedge")
        result.Xmin = result.X2min = 0
        result.Xmax = result.X2max = abs(self.width)
        result.Ymin, result.Ymax = 0, abs(self.depth)
        result.Zmin, result.Zmax = min(0, height), max(0, height)
        result.Z2min = result.Z2max = 0
        # The high edge starts at the picked Y even when the base runs towards -Y.
        backward = self.depth < 0
        offset_x = max(0, self.width) if backward else min(0, self.width)
        origin = self.origin + X * offset_x
        result.Placement = App.Placement(origin, App.Rotation(Z, 180 if backward else 0))
        return result

    def preview_paths(self, point):
        if self.origin is None or point is None or self.choosing_sides:
            return ()
        delta = point - self.origin
        if self.command == "WEDGE":
            dx = delta.x if self.stage == "corner" else self.width
            dy = self.depth if self.stage == "height" else delta.y
            a = self.origin
            b, d = a + X * dx, a + Y * dy
            c = b + Y * dy
            base = (a, b, c, d, a)
            if self.stage != "height":
                return (base,)
            lift = Z * delta.z
            return base, (a, a + lift, d), (b, b + lift, c), (a + lift, b + lift)
        a, b, normal = BOX_AXES[self.base_plane]
        u, v = _AXES[a], _AXES[b]
        radial = math.hypot(delta[a], delta[b])
        radius = radial / (2 if self.diameter else 1) if self.stage == "radius" else self.radius
        if radius <= TOLERANCE:
            return ()
        polygon = self.command == "PYRAMID"
        count = self.side_count if polygon else 48
        angle = math.atan2(delta[b], delta[a]) if self.stage == "radius" else self.angle
        base = _ring(self.origin, radius, count, angle, u, v)
        if self.stage == "radius":
            return base, (self.origin, base[0])
        if self.command == "TORUS":
            tube = math.hypot(radial - radius, delta.z)
            if not TOLERANCE < tube < radius:
                return (base,)
            meridians = [_ring(self.origin + unit * radius, tube, u=unit, v=Z)
                         for unit in (X, Y, -X, -Y)]
            return (_ring(self.origin, radius - tube), _ring(self.origin, radius + tube), *meridians)
        if self.stage == "top":
            return base, _ring(self.origin, radial)
        top = self.origin + self.height_axis * delta[normal]
        tip_radius = radius if self.command == "CYLINDER" else self.top_radius
        upper = _ring(top, tip_radius, count, angle, u, v) if tip_radius else ()
        stride = 1 if polygon else count // 4
        sides = [(base[i], upper[i] if upper else top) for i in range(0, count, stride)]
        return (base, upper, *sides) if upper else (base, *sides)

    def preview(self, point):
        paths = self.preview_paths(point)
        return paths[0] if paths else ()
