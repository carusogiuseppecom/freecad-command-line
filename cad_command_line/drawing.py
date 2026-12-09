import math

import Draft
import FreeCAD as App
import Part


ALIASES = {
    "L": "LINE", "LINE": "LINE",
    "C": "CIRCLE", "CIRCLE": "CIRCLE",
    "REC": "RECTANG", "RECTANG": "RECTANG", "RECTANGLE": "RECTANG",
    "RECREG": "RECREG", "POLYREG": "POLYREG",
    "BOX": "BOX",
    "SPHERE": "SPHERE", "SFERA": "SPHERE",
}
TOLERANCE = 1e-7
SIDE_LABELS = {
    "RECTANG": ("Lato X", "Lato Y"),
}
BOX_AXES = {"XY": (0, 1, 2), "XZ": (0, 2, 1), "YZ": (1, 2, 0)}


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
        if len(parts) not in ((2, 3) if allow_z else (2,)):
            raise ValueError("Usa la forma @distanza<angolo.")
        distance = number(parts[0])
        angle_z = parts[1].split(",")
        angle = math.radians(number(angle_z[0]))
        z = 0.0
        if len(angle_z) == 2 and allow_z and len(parts) == 2:
            z = number(angle_z[1])
        elif len(angle_z) != 1:
            raise ValueError("Usa distanza<angolo,quota per un punto cilindrico 3D.")
        if len(parts) == 3:
            elevation = math.radians(number(parts[2]))
            z = distance * math.sin(elevation)
            distance *= math.cos(elevation)
        point = App.Vector(distance * math.cos(angle), distance * math.sin(angle), z)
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
    return (first, App.Vector(opposite.x, first.y, first.z), opposite,
            App.Vector(first.x, opposite.y, first.z))


class Drawing:
    """One active drawing command, tied to the document where it started."""

    result = None

    def __init__(self, command, document):
        self.command = command
        self.document = document
        self.points = []
        self.diameter = False
        self.sides = []
        self.project_to_xy = command not in ("LINE", "BOX", "SPHERE", "RECREG", "POLYREG")
        self.line_segments = []
        self.line_cursor = None
        self.box_axes = BOX_AXES["XY"]
        self.preferred_normal = 2
        self.box_plane_locked = command in ("RECREG", "POLYREG")

    @property
    def side_labels(self):
        if self.command in ("BOX", "RECREG"):
            a, b, normal = self.box_axes
            labels = ("Lato " + "XYZ"[a], "Lato " + "XYZ"[b])
            if self.command == "RECREG":
                return labels
            height = "Altezza Z" if normal == 2 else "Profondità " + "XYZ"[normal]
            return (*labels, height)
        return SIDE_LABELS.get(self.command, ())

    def lock_box_plane(self):
        self.box_plane_locked = True

    def orient_box(self, point=None, face_normal=None):
        if self.box_plane_locked or self.sides:
            return
        normal = self.preferred_normal if face_normal is None else face_normal
        if point is not None and self.last_point is not None:
            delta = point - self.last_point
            fixed = [i for i in range(3) if abs(delta[i]) <= TOLERANCE]
            if fixed and normal not in fixed:
                normal = self.preferred_normal if self.preferred_normal in fixed else fixed[-1]
        self.box_axes = next(axes for axes in BOX_AXES.values() if axes[2] == normal)

    def box_corner(self):
        return self.last_point + App.Vector(*self.extents(self.sides))

    @property
    def last_point(self):
        if self.command == "LINE" and self.points and self.document == App.ActiveDocument:
            # Undo/Redo can run outside the command while waiting for the next point.
            count = len(self.points) - 1
            while count:
                name, obj, _ = self.line_segments[count - 1]
                if self.document.getObject(name) is obj:
                    break
                self.points.pop()
                count -= 1
            for name, obj, end in self.line_segments[count:]:
                if self.document.getObject(name) is not obj:
                    break
                self.points.append(end)
        return self.points[-1] if self.points else None

    @property
    def prompt(self):
        if self.command == "POLYREG":
            if not self.points:
                plane = "".join("XYZ"[axis] for axis in self.box_axes[:2])
                return f"POLYREG · Piano {plane} · Primo vertice oppure XY/XZ/YZ per scegliere il piano"
            options = "U per togliere l'ultimo vertice"
            if len(self.points) >= 3:
                options += ", C per chiudere"
            return f"POLYREG · Vertice successivo ({options})"
        if self.command == "LINE":
            if self.last_point is None:
                return "LINE · Primo punto"
            options = "P perpendicolare, Invio termina, U annulla l’ultimo segmento"
            if len(self.points) > 2:
                options += ", C chiude"
            return f"LINE · Punto successivo o distanza lungo il cursore ({options})"
        if self.side_labels:
            if not self.points:
                if self.command == "RECREG":
                    plane = "".join("XYZ"[i] for i in self.box_axes[:2])
                    return f"RECREG · Piano {plane} · Primo angolo oppure XY/XZ/YZ per scegliere il piano"
                return f"{self.command} · Primo angolo"
            if self.command == "BOX":
                plane = "".join("XYZ"[i] for i in self.box_axes[:2])
                if len(self.sides) == 2:
                    hint = f"{self.side_labels[2]} in mm · Digita la misura o clicca un punto"
                else:
                    hint = f"{self.side_labels[len(self.sides)]}, angolo opposto o Tab per le quote"
                return f"BOX · Base {plane} · {hint} · Cambia piano con XY/XZ/YZ"
            hint = " o angolo opposto" if not self.sides else ""
            return f"{self.command} · {self.side_labels[len(self.sides)]} in mm{hint} · Tab per le quote"
        if not self.points:
            return f"{self.command} · Centro"
        return f"{self.command} · Diametro" if self.diameter else f"{self.command} · Raggio (D per diametro)"

    def feed(self, text):
        """Advance the command. Return True when it has finished."""
        choose_plane = self.command == "BOX" or (self.command in ("RECREG", "POLYREG") and not self.points)
        if choose_plane and text.upper() in ("XY", "YX", "XZ", "ZX", "YZ", "ZY"):
            self.box_axes = BOX_AXES["".join(sorted(text.upper()))]
            self.lock_box_plane()
            return False
        if self.command == "POLYREG":
            if text.upper() in ("U", "UNDO"):
                if self.points:
                    self.points.pop()
                return False
            if text.upper() in ("C", "CLOSE", "CHIUDI"):
                if len(self.points) < 3:
                    raise ValueError("Scegli almeno tre vertici distinti prima di chiudere la regione.")
                self.created_region = self._create(self._polygon_region)
                self.result = f"POLYREG · Regione creata con {len(self.points)} vertici."
                return True
        if self.command == "LINE":
            return self._line_input(text)
        if self.side_labels and self.points and text:
            # A comma in the first entry can denote an absolute XY corner.
            scalar = self.sides and not any(c in text for c in "<@") and text.count(",") <= 1
            if scalar or not any(c in text for c in ",<@"):
                return self.accept_dimensions([*self.sides, number(text.replace(",", "."))])
        if self.command == "SPHERE" and self.points:
            if text.upper() in ("D", "DIAMETER", "DIAMETRO"):
                self.diameter = True
                return False
            if text and not any(separator in text for separator in (",", "<", "@")):
                distance = number(text)
                self._sphere(distance / 2 if self.diameter else distance)
                return True
        if not text:
            return False
        if self.command in ("RECREG", "POLYREG") and text.count(",") < 2:
            # Two coordinates are local to the selected plane. A full X,Y,Z
            # triple sets the elevation of the first corner in world space.
            a, b, normal = self.box_axes
            base = self.last_point
            local = App.Vector(base[a], base[b], 0) if base is not None else None
            point2d = coordinates(text, local)
            values = [0.0, 0.0, 0.0]
            values[a], values[b] = point2d.x, point2d.y
            values[normal] = base[normal] if base is not None else 0
            point = App.Vector(*values)
        else:
            point = coordinates(text, self.last_point, allow_z=not self.project_to_xy)
            if self.command == "POLYREG" and self.points:
                axis = self.box_axes[2]
                elevation = self.points[0][axis]
                if abs(point[axis] - elevation) > TOLERANCE:
                    raise ValueError(f"Il vertice deve appartenere al piano della regione ({'XYZ'[axis]} = {elevation:g} mm).")
        if self.command == "BOX":
            if self.last_point is None:
                self.preferred_normal = 2
                self.orient_box()
            elif text.count(",") == 2:
                self.orient_box(point)
        return self.accept_point(point)

    def accept_point(self, point):
        if self.command == "LINE":
            if self.document != App.ActiveDocument:
                raise ValueError("Il documento attivo è cambiato. Ripeti LINE.")
            if not all(math.isfinite(value) for value in point):
                raise ValueError("Inserisci coordinate finite.")
            start = self.last_point
            end = App.Vector(point)
            if start is not None:
                if (end - start).Length <= TOLERANCE:
                    raise ValueError("Il punto successivo deve essere diverso dal precedente.")
                obj = self._create(Draft.make_line, start, end)
                self.line_segments[len(self.points) - 1:] = [(obj.Name, obj, end)]
            self.points.append(end)
            return False
        if self.command == "POLYREG":
            if not all(math.isfinite(value) for value in point):
                raise ValueError("Il vertice deve avere coordinate finite.")
            point = self._point_on_polygon_plane(point)
            if any((point - previous).Length <= TOLERANCE for previous in self.points):
                raise ValueError("Vertice già presente. Scegli un altro punto o digita C per chiudere.")
            self.points.append(point)
            return False
        if not self.points:
            self.points.append(point)
            return False
        start = self.last_point
        if self.command == "SPHERE":
            distance = (point - start).Length
            self._sphere(distance / 2 if self.diameter else distance)
            return True
        values = self.cursor_dimensions(point)
        if self.command == "BOX" and len(self.sides) < 2:
            values = values[:2]
        return self.accept_dimensions(values)

    def aim(self, point):
        self.line_cursor = App.Vector(point) if point is not None else None

    def _line_input(self, text):
        if self.document != App.ActiveDocument:
            raise ValueError("Il documento attivo è cambiato. Ripeti LINE.")
        start = self.last_point
        if not text:
            return True
        if text.upper() in ("U", "UNDO"):
            if len(self.points) < 2:
                raise ValueError("Nessun segmento di questa LINE da annullare.")
            name, _, _ = self.line_segments[len(self.points) - 2]
            self.document.openTransaction("LINE · Annulla segmento")
            try:
                self.document.removeObject(name)
                self.document.recompute()
                self.document.commitTransaction()
            except Exception:
                self.document.abortTransaction()
                raise
            self.points.pop()
            return False
        if text.upper() in ("C", "CLOSE", "CHIUDI"):
            if len(self.points) < 3:
                raise ValueError("Servono almeno due segmenti prima di chiudere LINE.")
            if (start - self.points[0]).Length > TOLERANCE:
                self.accept_point(self.points[0])
            return True
        if start is not None and not any(separator in text for separator in ",<@"):
            distance = number(text)
            if self.line_cursor is None or (self.line_cursor - start).Length <= TOLERANCE:
                raise ValueError("Indica la direzione con il mouse prima di inserire la distanza.")
            direction = self.line_cursor - start
            return self.accept_point(start + direction * (distance / direction.Length))
        return self.accept_point(coordinates(text, start, allow_z=True))

    def cursor_dimensions(self, point):
        delta = point - self.last_point
        if self.command in ("BOX", "RECREG"):
            axes = self.box_axes if len(self.sides) == 2 else self.box_axes[:2]
            return [*self.sides, *(delta[i] for i in axes[len(self.sides):])]
        values = [delta.x, delta.y, delta.z][:len(self.side_labels)]
        return [*self.sides, *values[len(self.sides):]]

    def accept_dimensions(self, values):
        if not values or len(values) > len(self.side_labels):
            raise ValueError("Controlla il numero di quote.")
        if any(not math.isfinite(value) or abs(value) <= TOLERANCE for value in values):
            raise ValueError("Inserisci una quota finita e diversa da zero.")
        if len(values) < len(self.side_labels):
            self.sides = list(values)
            return False
        start = self.last_point
        dx, dy, dz = self.extents(values)
        corner = start + App.Vector(min(dx, 0), min(dy, 0), min(dz, 0))
        if self.command == "RECTANG":
            self._create(Draft.make_rectangle, abs(dx), abs(dy), placement=self._placement(corner), face=False)
        elif self.command == "RECREG":
            self._create(self._rectangular_region, corner, values)
        else:
            self._create(self._primitive, "Box", corner, Length=abs(dx), Width=abs(dy), Height=abs(dz))
        return True

    def extents(self, values):
        if self.command in ("BOX", "RECREG"):
            delta = [0.0, 0.0, 0.0]
            for axis, value in zip(self.box_axes, values):
                delta[axis] = value
            return delta
        return values[0], values[1], values[2] if len(values) == 3 else 0

    def preview(self, point):
        if self.last_point is None:
            return ()
        start = self.last_point
        if self.command == "POLYREG":
            outline = list(self.points)
            if point is not None:
                point = self._point_on_polygon_plane(point)
                if (point - start).Length > TOLERANCE:
                    outline.append(point)
            if len(outline) >= 3 and (outline[-1] - outline[0]).Length > TOLERANCE:
                outline.append(outline[0])
            return outline
        if self.command == "LINE":
            return (start, point) if point is not None else ()
        if self.side_labels:
            return self.preview_dimensions(self.cursor_dimensions(point))
        radius = (point - start).Length / (2 if self.diameter else 1)
        return tuple(start + App.Vector(radius * math.cos(angle), radius * math.sin(angle), 0)
                     for angle in (math.tau * index / 48 for index in range(49)))

    def preview_dimensions(self, values):
        start = self.last_point
        if self.command in ("BOX", "RECREG"):
            a = App.Vector(*self.extents([values[0], 0]))
            b = App.Vector(*self.extents([0, values[1]]))
            base = (start, start + a, start + a + b, start + b)
            if len(values) == 2:
                return (*base, start)
            c = App.Vector(*self.extents([0, 0, values[2]]))
            if c.Length <= TOLERANCE:
                return (*base, start)
            lid = [corner + c for corner in base]
            return (*base, start, *lid, lid[0], lid[1], base[1], base[2], lid[2], lid[3], base[3])
        dx, dy = values
        base = rectangle_corners(start, start + App.Vector(dx, dy, 0))
        return (*base, start)

    def _sphere(self, radius):
        if not math.isfinite(radius) or radius <= TOLERANCE:
            raise ValueError("Il raggio deve essere maggiore di zero.")
        self._create(self._primitive, "Sphere", self.last_point, Radius=radius)

    def _rectangular_region(self, corner, values):
        x = App.Vector(*self.extents([1, 0]))
        y = App.Vector(*self.extents([0, 1]))
        region = self.document.addObject("Part::Plane", "Region")
        region.Length, region.Width = abs(values[0]), abs(values[1])
        region.Placement = App.Placement(corner, App.Rotation(x, y, x.cross(y), "XYZ"))
        return region

    def _point_on_polygon_plane(self, point):
        if not self.points:
            return App.Vector(point)
        values = list(point)
        normal = self.box_axes[2]
        values[normal] = self.points[0][normal]
        return App.Vector(*values)

    def _polygon_region(self):
        try:
            face = Part.Face(Part.makePolygon([*self.points, self.points[0]]))
            valid = face.isValid() and face.Area > TOLERANCE ** 2
        except Part.OCCError:
            valid = False
        if not valid:
            raise ValueError("Il contorno deve avere area positiva e lati senza incroci o sovrapposizioni. Usa U per correggerlo.")
        region = self.document.addObject("Part::Feature", "Region")
        region.Shape = face
        return region

    def _primitive(self, kind, corner, **dimensions):
        result = self.document.addObject("Part::" + kind, kind)
        for name, value in dimensions.items():
            setattr(result, name, value)
        result.Placement = self._placement(corner)
        return result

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
            return obj
        except Exception:
            self.document.abortTransaction()
            raise
