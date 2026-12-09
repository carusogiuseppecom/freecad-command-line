"""Editable Draft circles on principal or user-defined planes."""

import math
import re

import Draft
import FreeCAD as App

from .drawing import BOX_AXES, TOLERANCE, coordinates, number
from .editing import transaction


_AXES = (App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1))
_SAMPLES = tuple((math.cos(math.tau * i / 96), math.sin(math.tau * i / 96))
                 for i in range(96))


class CirclePoints:
    command = "CIRCLE"
    project_to_xy = False

    def __init__(self, document):
        self.document = document
        self.stage = "center"
        self.plane_name = "XY"
        self.plane_locked = False
        self.explicit_plane = False
        self.origin = App.Vector()
        self.x_axis, self.y_axis, self.normal = _AXES
        self.center = None
        self.plane_points = []
        self.use_diameter = True
        self.needs_new_center = False
        self.created_object = None
        self.result = None

    @property
    def last_point(self):
        if self.stage == "three_points":
            return self.plane_points[-1] if self.plane_points else None
        return None if self.stage == "face" else self.center

    @property
    def prompt(self):
        if self.stage == "face":
            return "CIRCLE · Clicca la faccia piana su cui disegnare"
        if self.stage == "three_points":
            return f"CIRCLE · Piano per tre punti · Punto {len(self.plane_points) + 1} di 3"
        prefix = f"CIRCLE · Piano {self.plane_name} · "
        options = "XY/XZ/YZ, T per tre punti, F per faccia"
        if self.stage == "center":
            hint = "Il centro precedente è fuori piano. Scegli un nuovo centro" if self.needs_new_center else "Indica il centro"
            return f"{prefix}{hint} · {options}"
        mode = "Diametro" if self.use_diameter else "Raggio"
        return f"{prefix}{mode} in mm o punto sulla circonferenza · D/R · {options}"

    def _project(self, point):
        return point - self.normal * (point - self.origin).dot(self.normal)

    def radius_at(self, point):
        if self.stage != "size" or point is None:
            return 0.0
        return (self._project(point) - self.center).Length

    def _set_plane(self, name, origin, x_axis, normal, *, explicit):
        self.plane_name = name
        self.origin = origin
        self.x_axis = x_axis
        self.normal = normal
        self.y_axis = normal.cross(x_axis)
        self.explicit_plane = explicit
        self.plane_locked = True
        self.plane_points.clear()
        self.needs_new_center = False
        if self.center is not None:
            if explicit and abs((self.center - origin).dot(normal)) > TOLERANCE:
                self.center = None
                self.needs_new_center = True
            else:
                self.center = self._project(self.center)
        self.stage = "size" if self.center is not None else "center"
        return False

    def set_face(self, face_world):
        if (face_world is None or face_world.ShapeType != "Face" or
                face_world.isNull() or face_world.findPlane() is None):
            raise ValueError("Scegli una faccia piana.")
        u0, u1, v0, v1 = face_world.ParameterRange
        normal = face_world.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        if normal.Length <= TOLERANCE:
            raise ValueError("La faccia non ha una normale utilizzabile.")
        normal = normal / normal.Length
        reference = _AXES[1] if abs(normal.x) > 0.9 else _AXES[0]
        x_axis = reference - normal * reference.dot(normal)
        return self._set_plane("faccia", face_world.CenterOfMass, x_axis / x_axis.Length,
                               normal, explicit=True)

    def _accept_plane_point(self, point):
        if any((point - previous).Length <= TOLERANCE for previous in self.plane_points):
            raise ValueError("Scegli tre punti distinti per definire il piano.")
        if len(self.plane_points) < 2:
            self.plane_points.append(point)
            return False
        first, second = self.plane_points
        direction = second - first
        x_axis = direction / direction.Length
        normal = x_axis.cross(point - first)
        if normal.Length <= TOLERANCE:
            raise ValueError("I tre punti sono allineati. Scegli un altro terzo punto.")
        return self._set_plane("tre punti", first, x_axis, normal / normal.Length, explicit=True)

    def accept_point(self, point):
        point = App.Vector(point)
        if not all(math.isfinite(v) for v in point):
            raise ValueError("Scegli un punto con coordinate finite.")
        if self.stage == "three_points":
            return self._accept_plane_point(point)
        if self.stage == "face":
            raise ValueError("Clicca una faccia piana per definire il piano.")
        if self.stage == "center":
            if not self.explicit_plane:
                self.origin = point
            self.center = self._project(point)
            self.needs_new_center = False
            self.stage = "size"
            return False
        return self._finish(self.radius_at(point))

    def _finish(self, radius):
        if not math.isfinite(radius) or radius <= TOLERANCE:
            raise ValueError("Il raggio deve essere positivo e maggiore della tolleranza geometrica.")
        rotation = App.Rotation(self.x_axis, self.y_axis, self.normal, "ZXY")
        placement = App.Placement(self.center, rotation)
        with transaction(self.document, self.command):
            obj = Draft.make_circle(radius, placement=placement, face=False)
            if obj is None:
                raise ValueError("FreeCAD non ha creato il cerchio.")
            parent = obj.getParentGeoFeatureGroup()
            if parent is not None:
                obj.Placement = parent.getGlobalPlacement().inverse() * placement
            self.document.recompute()
            if obj.Shape.isNull() or not obj.Shape.isValid():
                raise ValueError("FreeCAD non ha generato un cerchio valido.")
        self.created_object = obj
        self.result = f"CIRCLE · Diametro {2 * radius:g} mm"
        return True

    def feed(self, text):
        text = text.strip()
        if not text:
            return False
        parts = text.upper().split(maxsplit=1)
        key = parts[0]
        plane = "".join(sorted(key))
        if len(parts) == 1 and plane in BOX_AXES:
            a, b, _ = BOX_AXES[plane]
            origin = self.center if self.center is not None else App.Vector()
            return self._set_plane(plane, origin, _AXES[a], _AXES[a].cross(_AXES[b]), explicit=False)
        if text.upper() in ("T", "3P", "F", "FACCIA"):
            self.plane_points.clear()
            self.stage = "face" if key in ("F", "FACCIA") else "three_points"
            return False
        if key in ("R", "RAGGIO", "D", "DIAMETRO"):
            if self.stage != "size":
                raise ValueError("Scegli il piano e il centro prima di indicare la misura.")
            diameter = key in ("D", "DIAMETRO")
            if len(parts) == 2:
                size = number(parts[1].replace(",", "."))
                return self._finish(size / 2 if diameter else size)
            self.use_diameter = diameter
            return False
        if self.stage == "size" and (
                not any(c in text for c in ",<@") or
                re.fullmatch(r"[+-]?\d+,\d+(?:[Ee][+-]?\d+)?", text)):
            size = number(text.replace(",", "."))
            return self._finish(size / 2 if self.use_diameter else size)
        if (not self.explicit_plane and self.stage in ("center", "size") and
                text.count(",") < 2):
            # Two coordinates are drawing-plane coordinates, as in RECREG.
            a, b, _ = BOX_AXES[self.plane_name]
            reference = (App.Vector(self.center[a], self.center[b], 0)
                         if self.center is not None else None)
            pair = coordinates(text, reference)
            values = list(self.origin)
            values[a], values[b] = pair.x, pair.y
            point = App.Vector(*values)
        else:
            point = coordinates(text, self.last_point, allow_z=True)
        return self.accept_point(point)

    def preview(self, point):
        if self.stage == "three_points":
            return [*self.plane_points, point] if point is not None else self.plane_points[:]
        if self.stage != "size" or point is None:
            return []
        radius = self.radius_at(point)
        if radius <= TOLERANCE:
            return []
        u, v = self.x_axis * radius, self.y_axis * radius
        ring = [self.center + u * x + v * y for x, y in _SAMPLES]
        return [*ring, ring[0]]
