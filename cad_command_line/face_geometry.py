"""Local edits of solid boundaries, in the coordinate system of the input shape."""

import math
import re

import Part

from .drawing import TOLERANCE


def _normal(face):
    u0, u1, v0, v1 = face.ParameterRange
    return face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)


def _one_solid(shape):
    solids = shape.Solids if not shape.isNull() else []
    if len(solids) != 1 or not solids[0].isClosed() or not solids[0].isValid() or solids[0].Volume <= 0:
        raise ValueError("Lo spostamento non produce un solido chiuso valido. Riduci la distanza.")
    return solids[0]


def _boxes_overlap(a, b):
    # Coincident planar faces can have disjoint zero-thickness boxes after
    # transforming between a placed object's local and world coordinates.
    bounds = a.BoundBox
    bounds.enlarge(TOLERANCE)
    return bounds.intersect(b.BoundBox)


def _offset_wall(solid, face, normal, distance):
    # OCC intersects the translated supporting plane with the neighbouring
    # surfaces. A swept prism would leave a step at inclined neighbours.
    result = _one_solid(solid.offsetFaces((face,), distance))
    target = face.translated(normal * distance)
    if not any(other.findPlane() is not None
               and _boxes_overlap(other, target)
               and other.common(target).Area > TOLERANCE**2 for other in result.Faces):
        raise ValueError("Lo spostamento farebbe scomparire la parete selezionata.")
    if (result.Volume - solid.Volume) * math.copysign(1, distance) <= 0:
        raise ValueError("La faccia non può essere estesa di questa distanza.")
    return result


def _same_patch(a, b):
    return (_boxes_overlap(a, b)
            and math.isclose(a.Area, b.Area, rel_tol=1e-8, abs_tol=TOLERANCE**2)
            and (a.CenterOfMass - b.CenterOfMass).Length < 10 * TOLERANCE
            and math.isclose(a.common(b).Area, b.Area, rel_tol=1e-8, abs_tol=TOLERANCE**2))


def _openings(solid):
    for cap in solid.Faces:
        if len(cap.Wires) > 1 and cap.findPlane() is not None:
            for wire in cap.Wires:
                if not wire.isSame(cap.OuterWire):
                    yield cap, wire


def _has_opening(solid, patch):
    return any(_same_patch(Part.Face(wire), patch) for _, wire in _openings(solid))


def _walls(solid, cap, wire):
    walls = []
    for edge in wire.Edges:
        adjacent = [f for f in solid.ancestorsOfType(edge, Part.Face) if not f.isSame(cap)]
        if len(adjacent) != 1:
            return []
        if not any(f.isSame(adjacent[0]) for f in walls):
            walls.append(adjacent[0])
    return walls


def _pocket(solid, selected):
    # Use the inner wire on the supporting face as the exact profile, including
    # any arcs. Circles split across several cylindrical faces behave identically.
    for cap, wire in _openings(solid):
        walls = _walls(solid, cap, wire)
        if not walls:
            continue
        other = [s for s in selected if not any(s.isSame(f) for f in walls)]
        if len(other) > 1 or (other and other[0].findPlane() is None):
            continue
        patch = Part.Face(wire)
        inward = -_normal(cap)
        origin = wire.Vertexes[0].Point
        depth = max((v.Point - origin).dot(inward) for wall in walls for v in wall.Vertexes)
        if depth <= TOLERANCE:
            continue
        end = patch.translated(inward * depth)
        if other and not _same_patch(other[0], end):
            continue
        tool = patch.extrude(inward * depth)
        sides = [face for face in tool.Faces if not _same_patch(face, patch) and not _same_patch(face, end)]
        side_area = sum(f.Area for f in sides)
        if not math.isclose(side_area, sum(f.Area for f in walls), rel_tol=1e-8):
            continue
        # Matching areas alone would accept a translated, tapered, or twisted
        # pocket. Every surface of the prism must be present in the selected cavity.
        if not all(math.isclose(side.Area, sum(side.common(w).Area for w in walls
                                               if _boxes_overlap(side, w)), rel_tol=1e-8)
                   for side in sides):
            continue
        through = _has_opening(solid, end)
        if through:
            return tool, patch, end, through, inward, walls
        floor = next((f for f in solid.Faces if f.findPlane() is not None and _same_patch(f, end)), None)
        if floor is not None:
            return tool, patch, end, through, inward, [*walls, floor]
    raise ValueError("Per traslare un foro o una cava scegli le pareti di un’unica apertura prismatica.")


def _move_pocket(solid, selected, delta):
    tool, patch, end, through, inward, _ = _pocket(solid, selected)
    if abs(delta.dot(inward)) > TOLERANCE:
        raise ValueError("Scegli una direzione nel piano di apertura del foro o della cava.")
    volume = tool.Volume
    # Overlapping old and new footprints are valid. Restore the original
    # material first, then cut the exact same cavity at its new position.
    tolerance = max(1e-7 * volume, 32 * math.ulp(solid.Volume))
    filled = _one_solid(solid.fuse(tool).removeSplitter())
    if abs(filled.Volume - solid.Volume - volume) > tolerance:
        raise ValueError("Impossibile ricostruire il materiale intorno alla cava.")
    result = _one_solid(filled.cut(tool.translated(delta)).removeSplitter())
    if abs(result.Volume - solid.Volume) > tolerance or not _has_opening(result, patch.translated(delta)):
        raise ValueError("In questa posizione il foro o la cava interseca un bordo o un’altra apertura.")
    new_end = end.translated(delta)
    if through:
        has_end = _has_opening(result, new_end)
    else:
        has_end = any(_same_patch(f, new_end) for f in result.Faces if f.findPlane() is not None)
    if not has_end:
        raise ValueError("In questa posizione cambierebbero la profondità o lo sbocco della cava.")
    return result


def _named_faces(shape, face_names):
    names = tuple(dict.fromkeys(face_names))
    if not names or not all(re.fullmatch(r"Face[1-9][0-9]*", name)
                            and int(name[4:]) <= len(shape.Faces) for name in names):
        raise ValueError("Seleziona almeno una faccia valida.")
    return [shape.getElement(name) for name in names]


def _without_features(solid, faces):
    def attempt(removal):
        try:
            result = solid.defeaturing(removal)
        except Part.OCCError:
            return None
        pieces = result.Solids
        if len(pieces) != 1 or len(result.Faces) != len(pieces[0].Faces):
            return None
        edited, = pieces
        if edited.isEqual(solid) or not edited.isClosed() or not edited.isValid() or edited.Volume <= 0:
            return None
        if any(survivor.isSame(face) or _same_patch(survivor, face) for face in removal for survivor in edited.Faces):
            return None
        return edited

    edited = attempt(faces)
    if edited is not None:
        return edited
    # A blind opening can require its floor and all its walls in the same edit.
    expanded = list(faces)
    for face in faces:
        try:
            _, _, _, _, _, pocket_faces = _pocket(solid, [face])
        except (ValueError, Part.OCCError):
            continue
        for boundary in pocket_faces:
            if not any(boundary.isSame(original) for original in expanded):
                expanded.append(boundary)
    if len(expanded) > len(faces):
        edited = attempt(expanded)
        if edited is not None:
            return edited
    raise ValueError("Le facce selezionate non possono essere eliminate mantenendo il solido chiuso.")


def delete_faces(shape, face_names):
    """Remove a solid's selected features or strip faces from an open shell."""
    faces = _named_faces(shape, face_names)
    if len(faces) == len(shape.Faces):
        raise ValueError("Lascia almeno una faccia dell’oggetto.")
    by_solid = []
    surface_faces = []
    for face in faces:
        owners = shape.ancestorsOfType(face, Part.Solid)
        if not owners:
            surface_faces.append(face)
            continue
        if len(owners) != 1:
            raise ValueError("La faccia selezionata è condivisa da più solidi.")
        owner, = owners
        for solid, selected in by_solid:
            if solid.isSame(owner):
                selected.append(face)
                break
        else:
            by_solid.append((owner, [face]))
    if shape.ShapeType == "Solid":
        return _without_features(shape, faces)
    try:
        result = shape
        if by_solid:
            result = result.replaceShape([(solid, _without_features(solid, selected)) for solid, selected in by_solid])
        if surface_faces:
            result = result.removeShape(surface_faces)
        if result.isNull() or not result.Faces or not result.isValid() or len(result.Solids) != len(shape.Solids):
            raise ValueError("Impossibile eliminare le facce conservando il resto dell’oggetto.")
        return result
    except Part.OCCError as error:
        raise ValueError("FreeCAD non può ricostruire la forma dopo l’eliminazione delle facce.") from error


def move_faces(shape, face_names, delta):
    """Return edited geometry. Face names refer to this shape, including its placement."""
    faces = _named_faces(shape, face_names)
    if not math.isfinite(delta.Length) or delta.Length <= TOLERANCE:
        raise ValueError("Inserisci uno spostamento diverso da zero.")
    try:
        owners = [shape.ancestorsOfType(face, Part.Solid) for face in faces]
        if any(len(row) != 1 for row in owners) or not all(row[0].isSame(owners[0][0]) for row in owners):
            raise ValueError("Seleziona facce appartenenti a un unico solido.")
        owner = owners[0][0]
        if owner.Volume <= 0 or not owner.isValid():
            raise ValueError("Seleziona un solido valido con volume positivo.")
        if len(faces) == 1 and faces[0].findPlane() is not None:
            normal = _normal(faces[0])
            distance = normal.dot(delta)
            if abs(distance) > TOLERANCE:
                moved = _offset_wall(owner, faces[0], normal, distance)
            else:
                moved = _move_pocket(owner, faces, delta)
        else:
            moved = _move_pocket(owner, faces, delta)
        if shape.ShapeType == "Solid":
            return moved
        result = shape.replaceShape([(owner, moved)])
        if result.isNull() or not result.isValid() or len(result.Solids) != len(shape.Solids):
            raise ValueError("Impossibile conservare gli altri elementi dell’oggetto.")
        return result
    except Part.OCCError as error:
        raise ValueError("FreeCAD non può ricostruire le facce in questa posizione.") from error
