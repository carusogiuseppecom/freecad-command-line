"""Write exact analytic Open CASCADE boundaries as ACIS 7 text for DXF."""

import math
from collections import Counter


class UnsupportedSolid(ValueError):
    """The shape cannot be represented by this writer without changing it."""


_NULL = "$-1"


def _number(value):
    if not math.isfinite(value):
        raise UnsupportedSolid("Coordinata non finita.")
    return format(value, ".17g")


def _vector(point):
    return " ".join(_number(c) for c in point)


class _Record:
    def __init__(self, number, kind, fields):
        self.number = number
        self.kind = kind
        self.fields = list(fields)

    def __str__(self):
        return f"${self.number}"

    def line(self):
        fields = " ".join(map(str, self.fields))
        return f"{self.kind} $-1 -1 $-1 {fields} #"


def _sense(shape):
    if shape.Orientation not in ("Forward", "Reversed"):
        raise UnsupportedSolid(f"Orientamento non supportato: {shape.Orientation}.")
    return shape.Orientation.lower()


def _face_sense(face):
    sense = _sense(face)
    surface = face.Surface
    if surface.TypeId == "Part::GeomToroid":
        # SAT's forward_v torus uses a right-handed frame. OCC can retain an
        # indirect frame after mirroring. At (0, 0) the SAT normal points
        # radially outwards. Reverse the face if the OCC normal points inwards.
        radial = surface.value(0, 0) - surface.Center
        if surface.normal(0, 0).dot(radial) < 0:
            return "forward" if sense == "reversed" else "reversed"
    return sense


class _Body:
    def __init__(self, shape, region):
        self.shape = shape
        self.region = region
        self.records = []
        self.vertices = {}
        self.edges = {}
        self.uses = {}
        self.topology = {}

    def key(self, shape):
        # A TShape and its location identify a vertex/edge across faces,
        # regardless of orientation. Never merge by coordinates alone.
        code = shape.hashCode()
        bucket = self.topology.setdefault(code, [])
        for index, other in enumerate(bucket):
            if shape.isSame(other):
                return code, index
        bucket.append(shape)
        return code, len(bucket) - 1

    def record(self, kind, *fields):
        item = _Record(len(self.records), kind, fields)
        self.records.append(item)
        return item

    def surface(self, face):
        surface = face.Surface
        kind = surface.TypeId
        if kind == "Part::GeomPlane":
            x = surface.value(1, 0) - surface.Position
            return self.record("plane-surface", _vector(surface.Position), _vector(surface.Axis),
                               _vector(x.normalize()), "forward_v I I I I")
        if kind in ("Part::GeomCylinder", "Part::GeomCone"):
            angle = surface.SemiAngle if kind == "Part::GeomCone" else 0
            # A cone's reference circle may be at the apex. Use a finite
            # section inside the face to get a nonzero, exact reference radius.
            vmin, vmax = face.ParameterRange[2:]
            section = (vmin + vmax) / 2
            center = surface.Center + surface.Axis * (section * math.cos(angle))
            major = surface.value(0, section) - center
            if major.Length <= 1e-10:
                raise UnsupportedSolid("Raggio conico degenere.")
            return self.record("cone-surface", _vector(center), _vector(surface.Axis),
                               _vector(major), "1 I I", _number(math.sin(angle)),
                               _number(math.cos(angle)), _number(major.Length), "forward I I I I")
        if kind in ("Part::GeomSphere", "Part::GeomToroid"):
            x = (surface.value(0, 0) - surface.Center).normalize()
            if kind == "Part::GeomSphere":
                return self.record("sphere-surface", _vector(surface.Center),
                                   _number(surface.Radius), _vector(x), _vector(surface.Axis),
                                   "forward_v I I I I")
            return self.record("torus-surface", _vector(surface.Center), _vector(surface.Axis),
                               _number(surface.MajorRadius), _number(surface.MinorRadius),
                               _vector(x), "forward_v I I I I")
        raise UnsupportedSolid(f"Superficie non supportata dall’esportatore analitico: {kind}.")

    def curve(self, edge):
        if edge.Degenerated:
            return _NULL, 1, 0
        curve = edge.Curve
        first, last = edge.ParameterRange
        # STEP/DWG imports often encode a straight segment as a degree-one
        # spline with exactly two poles. Its parameter need not be arc length.
        linear_spline = (curve.TypeId == "Part::GeomBSplineCurve" and curve.Degree == 1
                         and curve.NbPoles == 2 and not curve.isPeriodic())
        if curve.TypeId == "Part::GeomLine" or linear_spline:
            start = curve.value(first)
            delta = curve.value(last) - start
            length = delta.Length
            if length == 0:
                raise UnsupportedSolid("Uno spigolo lineare ha lunghezza nulla.")
            curve_ref = self.record("straight-curve", _vector(start), _vector(delta.normalize()), "I I")
            return curve_ref, 0, _number(length)
        if curve.TypeId in ("Part::GeomCircle", "Part::GeomEllipse"):
            major = curve.value(0) - curve.Center
            ratio = curve.MinorRadius / curve.MajorRadius if curve.TypeId == "Part::GeomEllipse" else 1
            curve_ref = self.record("ellipse-curve", _vector(curve.Center), _vector(curve.Axis),
                                    _vector(major), _number(ratio), "I I")
            return curve_ref, _number(first), _number(last)
        raise UnsupportedSolid(f"Curva non supportata dall’esportatore analitico: {curve.TypeId}.")

    def vertex(self, vertex, owner):
        key = self.key(vertex)
        if key not in self.vertices:
            point = self.record("point", _vector(vertex.Point))
            self.vertices[key] = self.record("vertex", owner, point)
        return self.vertices[key]

    def coedge(self, key, edge, loop):
        coedge = self.record("coedge")
        if key not in self.edges:
            record = self.record("edge")
            curve, first, last = self.curve(edge)
            start = self.vertex(edge.firstVertex(), record)
            end = self.vertex(edge.lastVertex(), record)
            record.fields = [start, first, end, last, coedge, curve, "forward @7 unknown"]
            self.edges[key] = record
            self.uses[key] = []
        coedge.fields = [_NULL, _NULL, _NULL, self.edges[key], _sense(edge), loop, _NULL]
        self.uses[key].append((coedge, edge.Degenerated))
        return coedge

    def rings(self, face):
        for wire in face.Wires:
            pairs = [(self.key(edge), edge) for edge in wire.OrderedEdges]
            counts = Counter(key for key, edge in pairs)
            # OCC repeats a seam on a periodic face in opposite directions.
            # SAT stores only the real trims, which can form separate loops.
            edges = [(key, edge) for key, edge in pairs if counts[key] == 1]
            if face.Surface.TypeId == "Part::GeomSphere" and all(e.Degenerated for _, e in edges):
                continue  # full sphere: both poles are implicit
            if not any(count > 1 for count in counts.values()):
                if edges:
                    yield edges
                continue
            rings = {}
            for key, edge in edges:
                start = self.key(edge.firstVertex())
                end = self.key(edge.lastVertex())
                if _sense(edge) == "reversed":
                    start, end = end, start
                if start in rings:
                    raise UnsupportedSolid("Contorno periodico ambiguo.")
                rings[start] = ((key, edge), end)
            while rings:
                start = current = next(iter(rings))
                ring = []
                while current in rings:
                    pair, current = rings.pop(current)
                    ring.append(pair)
                if current != start:
                    raise UnsupportedSolid("Contorno periodico aperto.")
                yield ring

    def faces(self, faces, shell):
        following = _NULL
        for face in reversed(faces):
            surface = self.surface(face)
            record = self.record("face")
            first_loop = _NULL
            for ring in reversed(list(self.rings(face))):
                loop = self.record("loop")
                uses = [self.coedge(key, edge, loop) for key, edge in ring]
                for i, use in enumerate(uses):
                    use.fields[:2] = [uses[(i + 1) % len(uses)], uses[i - 1]]
                loop.fields = [first_loop, uses[0], record]
                first_loop = loop
            record.fields = [following, first_loop, shell, _NULL, surface, _face_sense(face),
                             "double out" if self.region else "single"]
            following = record
        return following

    def text(self):
        body = self.record("body")
        lump = self.record("lump")
        next_shell = _NULL
        shells = [[self.shape]] if self.region else [s.Faces for s in self.shape.Shells]
        for faces in reversed(shells):
            shell = self.record("shell")
            shell.fields = [next_shell, _NULL, self.faces(faces, shell), _NULL, lump]
            next_shell = shell
        lump.fields = [_NULL, next_shell, body]
        body.fields = [lump, _NULL, _NULL]
        for uses in self.uses.values():
            if len(uses) == 1 and (self.region or uses[0][1]):
                continue
            if len(uses) != 2 or uses[0][0].fields[4] == uses[1][0].fields[4]:
                raise UnsupportedSolid("Gli spigoli non formano un guscio orientato chiuso.")
            (left, _), (right, _) = uses
            left.fields[2], right.fields[2] = right, left
        lines = [f"700 {len(self.records)} 1 0", "7 FreeCAD 3 7.0 0", "1 1e-06 1e-10"]
        lines.extend(rec.line() for rec in self.records)
        return "\n".join(lines)


def sat_for_solid(solid):
    """Return one SAT 7 body, in mm, retaining all boundaries and cavities."""
    if solid.ShapeType != "Solid" or not solid.isValid() or not solid.isClosed() or solid.Volume <= 0:
        raise UnsupportedSolid("Occorre un solido chiuso e valido con volume positivo.")
    return _Body(solid, region=False).text()


def sat_for_region(face):
    """Return a planar sheet body, suitable for an editable DXF REGION."""
    if face.ShapeType != "Face" or face.Surface.TypeId != "Part::GeomPlane" or not face.isValid():
        raise UnsupportedSolid("REGION richiede una faccia piana valida.")
    return _Body(face, region=True).text()
