"""Translate the endpoints of a solid's straight edge and rebuild its boundary."""

import math

import Part

from .drawing import TOLERANCE
from .face_geometry import _normal, _one_solid


def _half_space(face):
    point = face.Vertexes[0].Point
    normal = _normal(face)
    plane = Part.Plane(point, normal).toShape()
    return plane.makeHalfSpace(point - normal)


def _inner_wires(face):
    outer = face.OuterWire
    return [wire for wire in face.Wires if not wire.isSame(outer)]


def _collinear_boundary(edges):
    if not edges:
        return True
    if not all(isinstance(edge.Curve, Part.Line) for edge in edges):
        return False
    reference = max(edges, key=lambda edge: edge.Length)
    origin = reference.valueAt(reference.FirstParameter)
    direction = reference.tangentAt(reference.FirstParameter)
    return all((vertex.Point - origin).cross(direction).Length <= TOLERANCE
               for edge in edges for vertex in edge.Vertexes)


def _rounded_wall(edges):
    arcs = [edge for edge in edges if isinstance(edge.Curve, Part.Circle)]
    if len(edges) != 4 or len(arcs) != 2 or not all(
            isinstance(edge.Curve, (Part.Line, Part.Circle)) for edge in edges):
        return None
    lower, upper = arcs
    if any((a.Point - b.Point).Length <= TOLERANCE for a in lower.Vertexes for b in upper.Vertexes):
        return None
    offsets = []
    for t in (0, 0.5, 1):
        offsets.append(upper.valueAt(upper.FirstParameter + t * (upper.LastParameter - upper.FirstParameter))
                       - lower.valueAt(lower.FirstParameter + t * (lower.LastParameter - lower.FirstParameter)))
    if all((offset - offsets[0]).Length <= TOLERANCE for offset in offsets[1:]):
        return lower.extrude(offsets[0])
    return Part.makeRuledSurface(lower, upper)


class EdgeDeformation:
    def __init__(self, shape, edge):
        self.shape = shape
        self.vertices = tuple(edge.Vertexes)
        owners = shape.ancestorsOfType(edge, Part.Solid)
        if (len(owners) != 1 or len(self.vertices) != 2 or not isinstance(edge.Curve, Part.Line)
                or edge.Length <= TOLERANCE):
            raise ValueError("Seleziona uno spigolo diritto di un solido.")
        self.solid = owners[0]
        if not self.solid.isClosed() or not self.solid.isValid() or self.solid.Volume <= 0:
            raise ValueError("Seleziona uno spigolo di un solido chiuso e valido.")
        if len(self.solid.ancestorsOfType(edge, Part.Face)) != 2:
            raise ValueError("Seleziona uno spigolo tra due facce distinte.")

        direction = (self.vertices[1].Point - self.vertices[0].Point) / edge.Length
        self.faces = []
        self.constraints = []
        for face in self.solid.Faces:
            if not any(self.is_moved(vertex) for vertex in face.Vertexes):
                continue
            if any(not segment.Degenerated and any(self.is_moved(vertex) for vertex in segment.Vertexes)
                   and not isinstance(segment.Curve, (Part.Line, Part.Circle)) for segment in face.Edges):
                raise ValueError("Gli estremi dello spigolo richiedono bordi incidenti diritti o circolari.")
            self.faces.append(face)
            if face.findPlane() is None:
                continue
            outer = face.OuterWire.Vertexes
            fixed = [vertex.Point for vertex in outer if not self.is_moved(vertex)]
            if len(fixed) < 2:
                continue
            line = next((point - fixed[0] for point in fixed[1:] if (point - fixed[0]).Length > TOLERANCE), None)
            if line is None:
                continue
            line = line / line.Length
            fixed_plane = any(line.cross(point - fixed[0]).Length > TOLERANCE for point in fixed[2:])
            skew = len(outer) - len(fixed) == 2 and line.cross(direction).Length > 1e-8
            if fixed_plane or skew:
                self.constraints.append(_normal(face))

    def is_moved(self, vertex):
        return any(vertex.isSame(endpoint) for endpoint in self.vertices)

    def displaced_point(self, vertex, delta):
        return vertex.Point + delta if self.is_moved(vertex) else vertex.Point

    def allows(self, direction):
        return all(abs(normal.dot(direction)) < 1e-8 for normal in self.constraints)

    def move_edge(self, edge, delta):
        vertices = edge.Vertexes
        moving = sum(self.is_moved(vertex) for vertex in vertices)
        if not moving:
            return edge
        if isinstance(edge.Curve, Part.Circle) and moving == len(vertices):
            return edge.translated(delta)
        first, last = (self.displaced_point(vertex, delta) for vertex in vertices)
        if (first - last).Length <= TOLERANCE:
            return None
        if isinstance(edge.Curve, Part.Circle):
            middle = edge.valueAt((edge.FirstParameter + edge.LastParameter) / 2)
            return Part.Arc(first, middle + delta * 0.5, last).toShape()
        return Part.makeLine(first, last)

    def move_wire(self, wire, delta):
        edges = [moved for edge in wire.Edges
                 if not edge.Degenerated and (moved := self.move_edge(edge, delta)) is not None]
        if _collinear_boundary(edges):
            return None
        chains = Part.sortEdges(edges)
        if len(chains) != 1:
            raise ValueError("I bordi spostati non formano un contorno continuo.")
        boundary = Part.Wire(chains[0])
        if not boundary.isClosed() or len(boundary.Edges) != len(edges):
            raise ValueError("I bordi spostati non chiudono il contorno della faccia.")
        return boundary

    def warped_faces(self, face, wire, delta):
        if face.findPlane() is None:
            rounded = _rounded_wall(wire.Edges)
            return rounded.Faces if rounded is not None else [Part.makeFilledFace(wire.Edges)]

        # Triangulate the original outline with chords in place of arcs. Each
        # moved triangle then uses the actual curved edge on its boundary.
        edges = [edge for edge in face.OuterWire.Edges if not edge.Degenerated]
        curved = [edge for edge in edges if not isinstance(edge.Curve, Part.Line)]
        if curved:
            chords = [Part.makeLine(*(v.Point for v in edge.Vertexes)) if edge in curved else edge
                      for edge in edges]
            chains = Part.sortEdges(chords)
            if len(chains) != 1:
                raise ValueError("Impossibile suddividere la faccia con raccordi.")
            polygon = Part.Face(Part.Wire(chains[0]))
        else:
            polygon = face
        points, triangles = polygon.tessellate(TOLERANCE)
        endpoints = [vertex.Point for vertex in self.vertices if any(
            vertex.isSame(corner) for corner in face.Vertexes)]
        moved = [point + delta if any((point - end).Length <= TOLERANCE for end in endpoints) else point
                 for point in points]
        arcs = {}
        for edge in curved:
            indices = frozenset(next((i for i, point in enumerate(points)
                                      if (vertex.Point - point).Length <= TOLERANCE), None)
                                for vertex in edge.Vertexes)
            moved_edge = self.move_edge(edge, delta)
            if None in indices or moved_edge is None:
                raise ValueError("Impossibile conservare il raccordo sul contorno deformato.")
            arcs[indices] = moved_edge

        faces = []
        for a, b, c in triangles:
            sides = [(a, b, c), (b, c, a), (c, a, b)]
            curves = [arcs.get(frozenset((i, j))) for i, j, _ in sides]
            count = sum(edge is not None for edge in curves)
            if count == 0:
                faces.append(Part.Face(Part.makePolygon([moved[a], moved[b], moved[c], moved[a]])))
            elif count == 1:
                for (_, _, k), edge in zip(sides, curves):
                    if edge is not None:
                        faces.extend(Part.makeLoft([Part.Wire(edge), Part.Vertex(moved[k])], False, True).Faces)
            else:
                center = (moved[a] + moved[b] + moved[c]) / 3
                for (i, j, _), edge in zip(sides, curves):
                    if edge is None:
                        faces.append(Part.Face(Part.makePolygon([moved[i], moved[j], center, moved[i]])))
                    else:
                        faces.extend(Part.makeLoft([Part.Wire(edge), Part.Vertex(center)], False, True).Faces)
        return faces

    def trim_face(self, before, after, delta):
        half = _half_space(after)
        normal = _normal(before)
        if normal.dot(delta) > 0:
            direction = delta / delta.Length
            for edge in before.Edges:
                walls = [wall for wall in self.solid.ancestorsOfType(edge, Part.Face) if not wall.isSame(before)]
                if len(walls) != 1:
                    raise ValueError("La faccia inclinata deve avere una sola parete per ogni bordo.")
                wall, = walls
                surface = wall.Surface
                if wall.findPlane() is not None and abs(_normal(wall).dot(direction)) < 1e-8:
                    continue
                if isinstance(surface, Part.Cylinder) and abs(surface.Axis.dot(direction)) > 1 - 1e-8:
                    continue
                raise ValueError("Le pareti della faccia forata devono seguire la direzione dello spostamento.")
            added = before.extrude(delta).common(half)
            return _one_solid(self.solid.fuse(added).removeSplitter())
        if self.solid.cut(_half_space(before)).Volume > max(TOLERANCE**3, self.solid.Volume * 1e-10):
            raise ValueError("Il piano inclinato taglierebbe altre parti del solido.")
        return _one_solid(self.solid.common(half).removeSplitter())

    def move(self, delta):
        length = delta.Length
        if not math.isfinite(length) or length <= TOLERANCE:
            raise ValueError("Inserisci uno spostamento finito e diverso da zero.")
        rebuilt = []
        changed_planes = []
        collapsed = []
        for face in self.faces:
            outer_wire = face.OuterWire
            outer = self.move_wire(outer_wire, delta)
            if outer is None:
                collapsed.append(face)
                continue
            inner = _inner_wires(face)
            if outer.findPlane() is None:
                if inner:
                    raise ValueError("La deformazione renderebbe non piana una faccia con aperture.")
                rebuilt.extend((face, surface, ()) for surface in self.warped_faces(face, outer, delta))
                continue
            support = Part.Face(outer)
            old_normal = _normal(face)
            if _normal(support).dot(old_normal) < 0:
                support.reverse()
            point = support.Vertexes[0].Point
            if (_normal(support).cross(old_normal).Length > 1e-8
                    or abs((point - outer_wire.Vertexes[0].Point).dot(old_normal)) > TOLERANCE):
                if face.findPlane() is not None:
                    changed_planes.append((face, support, bool(inner)))
            rebuilt.append((face, support, inner))

        collapsed_with_openings = [face for face in collapsed if _inner_wires(face)]
        retrimmed = []
        if collapsed_with_openings or any(has_holes for _, _, has_holes in changed_planes):
            if len(changed_planes) != 1:
                raise ValueError("La modifica richiede un solo piano di taglio per conservare le aperture.")
            before, after, _ = changed_planes[0]
            moved = self.trim_face(before, after, delta)
            retrimmed = [vertex for face in (before, *collapsed_with_openings)
                         for wire in _inner_wires(face) for vertex in wire.Vertexes]
        else:
            faces = [face for face in self.solid.Faces if not any(face.isSame(old) for old in self.faces)]
            for face, replacement, inner in rebuilt:
                openings = [updated for wire in inner if (updated := self.move_wire(wire, delta)) is not None]
                if openings:
                    replacement = Part.Face([replacement.OuterWire, *openings])
                if _normal(replacement).dot(_normal(face)) < 0:
                    replacement.reverse()
                faces.append(replacement)
            shell = Part.makeShell(faces)
            if not shell.isClosed():
                # Filling and ruling can return independent copies of shared edges.
                shell.sewShape(10 * TOLERANCE)
            if shell.ShapeType != "Shell":
                raise ValueError("Le facce risultanti non chiudono un solido.")
            moved = _one_solid(Part.makeSolid(shell))

        fixed = [vertex.Point for vertex in self.solid.Vertexes
                 if not self.is_moved(vertex) and not any(vertex.isSame(other) for other in retrimmed)]
        endpoints = [self.displaced_point(vertex, delta) for vertex in self.vertices]
        result_points = [vertex.Point for vertex in moved.Vertexes]
        collapsed_points = [self.displaced_point(vertex, delta) for face in collapsed
                            for vertex in face.OuterWire.Vertexes]
        for expected in (*endpoints, *fixed):
            if any((expected - point).Length <= 10 * TOLERANCE for point in result_points):
                continue
            if any((expected - point).Length <= TOLERANCE for point in collapsed_points):
                vertex = Part.Vertex(expected)
                if any(edge.distToShape(vertex)[0] <= 10 * TOLERANCE for edge in moved.Edges):
                    continue
            raise ValueError("Lo spostamento farebbe scomparire uno spigolo o un vertice da conservare.")
        if self.shape.ShapeType == "Solid":
            return moved
        result = self.shape.replaceShape([(self.solid, moved)])
        if result.isNull() or not result.isValid() or len(result.Solids) != len(self.shape.Solids):
            raise ValueError("Impossibile conservare gli altri elementi dell’oggetto.")
        return result
