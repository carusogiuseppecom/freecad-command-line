"""Geometry integration checks. Run run(output_dir) from a FreeCAD GUI session.

The GUI supplies the same selection paths and view providers used by the
workbench. Each case opens a fresh, disposable copy of AssemblyExample.FCStd.
"""

import json
import math
from pathlib import Path
import shutil
import tempfile
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part

from cad_command_line import copyface, editing, explode, face_move, presspull, regions, slicing, solids


V = App.Vector


def close_value(first, second):
    assert math.isclose(first, second, rel_tol=1e-7, abs_tol=1e-6), (first, second)


def same_point(first, second):
    assert (first - second).Length < 1e-5, (first, second)


def valid_solid(obj):
    shape = regions.shape_of(obj)
    assert len(shape.Solids) == 1 and shape.Solids[0].isClosed() and shape.isValid(), obj.Label
    return shape.Solids[0]


def selected(doc, obj, element="", unresolved=False):
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, obj.Name, element)
    rows = Gui.Selection.getSelectionEx(doc.Name, 0) if unresolved else Gui.Selection.getSelectionEx(doc.Name)
    assert len(rows) == 1, (obj.Name, element, rows)
    return rows


def feature(doc, name, shape):
    obj = doc.addObject("Part::Feature", name)
    obj.Shape = shape.copy()
    doc.recompute()
    return obj


def native_face(doc, link, name):
    return selected(doc, doc.Assembly, link.Name + "." + name, unresolved=True)


def copy_face(doc, link, name):
    command = copyface.CopyFacePoints(doc, native_face(doc, link, name))
    assert command.feed("")
    result, = command.created_objects
    expected = regions.shape_of(link).getElement(name)
    copied = regions.shape_of(result)
    close_value(copied.Area, expected.Area)
    same_point(copied.CenterOfMass, expected.CenterOfMass)
    assert len(copied.Wires) == len(expected.Wires)
    return result


def rectangle_face(doc):
    # A real, rotated rectangular side of the bucket linkage, 48 x 5 mm.
    return regions.shape_of(doc.BucketLink1).getElement("Face3")


def region(doc):
    original = rectangle_face(doc)
    outline = feature(doc, "Outline", original.OuterWire)
    result, = regions.make_regions(doc, [outline])
    close_value(result.Shape.Area, original.Area)
    same_point(result.Shape.CenterOfMass, original.CenterOfMass)
    return {"area_mm2": result.Shape.Area}


def extrude(doc):
    profile = copy_face(doc, doc.StickCylinderOuter, "Face3")
    prism, = solids.extrude_regions(doc, [profile], 2)
    shape = valid_solid(prism)
    face = regions.shape_of(profile)
    close_value(shape.Volume, face.Area * 2)
    same_point(shape.CenterOfMass, face.CenterOfMass + face.normalAt(0, 0))
    assert prism.Base == profile
    return {"volume_mm3": shape.Volume, "profile_wires": len(face.Wires)}


def copied_face(doc):
    result = copy_face(doc, doc.StickCylinderOuter, "Face3")
    assert len(result.Shape.Wires) == 2 and result.Shape.findPlane() is not None
    return {"area_mm2": result.Shape.Area, "wires": len(result.Shape.Wires)}


def copied_curve(doc):
    result = copy_face(doc, doc.BasePin, "Face1")
    assert isinstance(result.Shape.Faces[0].Surface, Part.Cylinder)
    return {"surface": "Cylinder", "radius_mm": result.Shape.Faces[0].Surface.Radius}


def push(doc):
    original = valid_solid(doc.BasePin)
    selection = native_face(doc, doc.BasePin, "Face3")
    obj, name = presspull.face_target(selection, doc)
    assert obj == doc.BasePin
    result = presspull.apply(doc, obj, name, 2, presspull.face_geometry(obj, name))
    shape = valid_solid(result)
    close_value(shape.Volume - original.Volume, 2 * math.pi * 100)
    same_point(shape.CenterOfMass, original.CenterOfMass + V(0, 0, 1))
    assert not obj.Visibility
    return {"added_mm3": shape.Volume - original.Volume, "output": result.TypeId,
            "joints_target_result": any(result in joint.OutList for joint in doc.Joints.Group)}


def explode_instance(doc):
    original = valid_solid(doc.BucketLink1)
    outputs = explode.explode_objects(doc, [doc.BucketLink1])
    assert len(outputs) == len(original.Faces)
    for obj, face in zip(outputs, original.Faces):
        actual = regions.shape_of(obj)
        assert actual.ShapeType == "Face" and actual.isValid()
        close_value(actual.Area, face.Area)
        same_point(actual.CenterOfMass, face.CenterOfMass)
    return {"faces": len(outputs), "independent": all(obj.TypeId == "Part::Feature" for obj in outputs)}


def slide_wall(doc):
    target = face_move.face_targets(doc, native_face(doc, doc.BasePin, "Face3"))
    assert target.source == doc.BasePin
    result = face_move.apply_face_move(doc, target, V(0, 0, 2))
    shape = valid_solid(result)
    close_value(shape.Volume - doc.BasePin.Shape.Volume, 200 * math.pi)
    same_point(shape.CenterOfMass, regions.shape_of(doc.BasePin).CenterOfMass + V(0, 0, 1))
    assert result.Source == doc.BasePin
    return {"added_mm3": shape.Volume - doc.BasePin.Shape.Volume, "joints_target_result":
            any(result in joint.OutList for joint in doc.Joints.Group)}


def slide_hole(doc, link_name, face_name, detached=False):
    link = doc.getObject(link_name)
    original = valid_solid(link)
    obj = feature(doc, "IndependentCylinder", original) if detached else link
    selection = selected(doc, obj, face_name, True) if detached else native_face(doc, link, face_name)
    target = face_move.face_targets(doc, selection)
    face = original.getElement(face_name)
    tangent = face.Surface.Axis.cross(V(0, 0, 1))
    delta = tangent * (0.25 / tangent.Length)
    expected = face.CenterOfMass + delta
    count = len(doc.Objects)
    try:
        result = face_move.apply_face_move(doc, target, delta)
    except ValueError as exc:
        if link_name != "StickCylinderOuter" or "ricostruire il materiale" not in str(exc):
            raise
        assert len(doc.Objects) == count
        close_value(valid_solid(obj).Volume, original.Volume)
        same_point(valid_solid(obj).getElement(face_name).CenterOfMass, face.CenterOfMass)
        return {"limitation": str(exc), "distance_mm": delta.Length, "edited_in_place": False}
    shape = valid_solid(result)
    close_value(shape.Volume, original.Volume)
    assert any(isinstance(f.Surface, Part.Cylinder) and
               (f.CenterOfMass - expected).Length < 1e-5 for f in shape.Faces)
    assert (result == obj) == detached
    return {"distance_mm": delta.Length, "volume_mm3": shape.Volume, "edited_in_place": result == obj}


def split(doc):
    original = valid_solid(doc.BasePin)
    middle = original.CenterOfMass
    cutter = feature(doc, "CutPlane", Part.makePlane(40, 40, middle - V(20, 20, 0)))
    pieces = slicing.split_solid(doc, doc.BasePin, cutter)
    assert len(pieces) == 2
    shapes = sorted((valid_solid(o) for o in pieces), key=lambda s: s.CenterOfMass.z)
    for sign, shape in zip((-1, 1), shapes):
        close_value(shape.Volume, original.Volume / 2)
        same_point(shape.CenterOfMass, middle + V(0, 0, sign * 25))
    return {"pieces": len(shapes), "piece_volume_mm3": shapes[0].Volume}


def solid_boolean(doc, operation):
    link = doc.BasePin
    original = valid_solid(link)
    # The translated sibling has 50% overlap with the actual pin instance.
    tool = feature(doc, "HalfOverlap", original.translated(V(0, 0, 50)))
    if operation == "UNION":
        result = editing.union(doc, [link, tool])
        factor, dz = 1.5, 25
    else:
        result = editing.subtract(doc, link, [tool])
        factor, dz = 0.5, -25
    shape = valid_solid(result)
    close_value(shape.Volume, factor * original.Volume)
    same_point(shape.CenterOfMass, original.CenterOfMass + V(0, 0, dz))
    return {"volume_mm3": shape.Volume, "output": result.TypeId}


def planar_boolean(doc, operation, distance=0.5):
    face = rectangle_face(doc)
    edge = max(face.Edges, key=lambda e: e.Length)
    a, b = [v.Point for v in edge.Vertexes]
    shift = (b-a) * distance
    first = feature(doc, "Profile", face)
    second = feature(doc, "HalfProfile", face.translated(shift))
    result = (editing.union(doc, [first, second]) if operation == "UNION"
              else editing.subtract(doc, first, [second]))
    shape = regions.shape_of(result)
    assert shape.isValid() and shape.Faces
    fraction = min(1.0, distance)
    close_value(shape.Area, face.Area * (1 + fraction if operation == "UNION" else fraction))
    center = sum((f.CenterOfMass * f.Area for f in shape.Faces), V()) / shape.Area
    same_point(center, face.CenterOfMass + shift * (0.5 if operation == "UNION" else -0.5))
    details = {"area_mm2": shape.Area, "faces": len(shape.Faces)}
    if operation == "UNION":
        prism, = solids.extrude_regions(doc, [result], 2)
        geometry = regions.shape_of(prism)
        assert geometry.isValid() and geometry.Solids
        close_value(geometry.Volume, 2 * shape.Area)
        details.update(extruded_solids=len(geometry.Solids), extruded_mm3=geometry.Volume)
        if distance <= 1 and len(geometry.Solids) > 1:
            details["limitation"] = "La regione unita mantiene suddivisioni interne; l’estrusione produce più solidi adiacenti."
        elif distance > 1:
            assert len(geometry.Solids) == 2
    return details


def union_with_hole(doc, same_parent):
    annulus = copy_face(doc, doc.StickCylinderOuter, "Face3")
    face = regions.shape_of(annulus)
    normal = face.normalAt(0, 0)
    direction = normal.cross(V(1, 0, 0))
    center = face.CenterOfMass + direction * (8 / direction.Length)
    interior = feature(doc, "InteriorDisk", Part.Face(Part.Wire(Part.makeCircle(1, center, normal))))
    if same_parent:
        # Both derived profiles at the document root use native Part::MultiFuse.
        doc.Assembly.removeObject(annulus)
        doc.recompute()
    result = editing.union(doc, [annulus, interior])
    region = regions.shape_of(result)
    close_value(region.Area, face.Area)
    opening = Part.Face(Part.Wire(Part.makeCircle(5, face.CenterOfMass, normal)))
    close_value(region.common(opening).Area, 0)
    details = {"area_mm2": region.Area, "hole_preserved": True,
               "result_type": result.TypeId, "shape_type": region.ShapeType}
    try:
        prism, = solids.extrude_regions(doc, [result], 2)
    except ValueError as exc:
        if region.ShapeType != "Shell" or "Seleziona regioni piane" not in str(exc):
            raise
        details["limitation"] = f"EXTRUDE rifiuta il guscio piano prodotto da UNION: {exc}"
        assert len(region.Faces) == 1
        copied = copyface.CopyFacePoints(doc, selected(doc, result, "Face1", True))
        copied.feed("")
        recovery, = solids.extrude_regions(doc, copied.created_objects, 2)
        recovered = valid_solid(recovery)
        close_value(recovered.Volume, 2 * face.Area)
        assert all(w.isClosed() for w in copied.created_objects[0].Shape.Wires)
        details["copyface_extrude_mm3"] = recovered.Volume
        return details
    geometry = regions.shape_of(prism)
    assert geometry.isValid()
    close_value(geometry.Volume, 2 * face.Area)
    # Probe the central aperture over a span longer than either extrusion direction.
    probe = Part.makeCylinder(5, 6, face.CenterOfMass - normal * 3, normal)
    close_value(geometry.common(probe).Volume, 0)
    details["extruded_solids"] = len(geometry.Solids)
    if len(geometry.Solids) > 1:
        details["limitation"] = "L’apertura rimane vuota ma l’estrusione contiene un solido per suddivisione."
    return details


def fillet_3d(doc):
    original = valid_solid(doc.BasePin)
    idx = next(i for i, e in enumerate(original.Edges, 1) if isinstance(e.Curve, Part.Circle))
    pick = selected(doc, doc.Assembly, f"BasePin.Edge{idx}")
    obj, indices = solids.fillet_selection(pick)
    assert obj == doc.BasePin and indices == [idx]
    result = solids.fillet_edges(doc, obj, indices, 1)
    shape = valid_solid(result)
    assert 0 < shape.Volume < original.Volume
    assert any(isinstance(f.Surface, Part.Toroid) for f in shape.Faces)
    assert (shape.CenterOfMass - original.CenterOfMass).Length < 1
    return {"removed_mm3": original.Volume - shape.Volume, "output": result.TypeId}


def fillet_2d(doc):
    face = rectangle_face(doc)
    source = feature(doc, "RectangularFace", face)
    a = face.Edges[0]
    idx = next(i for i, edge in enumerate(face.Edges[1:], 1) if a.distToShape(edge)[0] < 1e-6)
    shape = editing.fillet_planar(doc, [(source.Name, 0, None), (source.Name, idx, None)], 1).Shape
    close_value(shape.Area, face.Area - (1 - math.pi / 4))
    assert len(shape.Edges) == 5 and any(isinstance(e.Curve, Part.Circle) for e in shape.Edges)
    assert shape.isValid() and face.isCoplanar(shape, 1e-6)
    return {"area_mm2": shape.Area}


def trim(doc, twice=False):
    face = rectangle_face(doc)
    edge = max(face.Edges, key=lambda e: e.Length)
    a, b = [v.Point for v in edge.Vertexes]
    mid = (a + b) / 2
    normal = (b-a).cross(face.normalAt(0, 0))
    perpendicular = normal / normal.Length
    line = feature(doc, "OriginalEdge", edge)
    points = [(a+mid)/2, (mid+b)/2] if twice else [mid]
    cutters = [feature(doc, "Cutter", Part.makeLine(p-perpendicular, p+perpendicular)).Name for p in points]
    result = editing.trim(doc, cutters, (line.Name, 0, None), mid if twice else (mid+b)/2)
    close_value(result.Shape.Length, edge.Length / 2)
    expected = [(a+points[0])/2, (points[1]+b)/2] if twice else [(a+mid)/2]
    assert len(result.Shape.Edges) == len(expected)
    for location in expected:
        assert any((e.CenterOfMass-location).Length < 1e-5 for e in result.Shape.Edges), location
    return {"remaining_mm": result.Shape.Length, "fragments": len(expected)}


def wrong_input(doc, operation):
    original = valid_solid(doc.BasePin)
    before = len(doc.Objects)
    try:
        if operation == "REGION":
            regions.make_regions(doc, [doc.BasePin])
        else:
            solids.extrude_regions(doc, [doc.BasePin], 2)
    except ValueError as exc:
        assert len(doc.Objects) == before and doc.BasePin.Visibility
        close_value(valid_solid(doc.BasePin).Volume, original.Volume)
        return {"expected_rejection": str(exc)}
    raise AssertionError("A solid was accepted in place of a planar profile")


def derived_part_in_motion(doc):
    """Swing the mechanism about its grounded pin while all 17 joints stay assembled."""
    source = doc.StickCylinderOuter
    before = valid_solid(source).CenterOfMass
    obj, name = presspull.face_target(native_face(doc, source, "Face5"), doc)
    edited = presspull.apply(doc, obj, name, 0.25)
    old_result = valid_solid(edited).CenterOfMass
    pin = doc.BasePin
    center = valid_solid(pin).CenterOfMass
    rotation = App.Rotation(V(0, 0, 1), 4)
    swing = App.Placement(V(), rotation, center)
    for link in doc.Assembly.Group:
        if link.TypeId == "App::Link" and link != pin:
            link.Placement = swing * link.Placement
    doc.recompute()
    assert doc.Assembly.solve() == 0
    after = valid_solid(source).CenterOfMass
    same_point(after, swing.multVec(before))
    result_shift = (valid_solid(edited).CenterOfMass - old_result).Length
    return {"link_displacement_mm": (after - before).Length,
            "presspull_displacement_mm": result_shift,
            "follows_link": result_shift > 1e-4,
            "joints_target_result": any(edited in joint.OutList for joint in doc.Joints.Group)}


def joint_references(doc):
    rows = {}
    for joint in doc.Joints.Group:
        refs = []
        for key in ("Reference1", "Reference2", "ObjectToGround"):
            if key in joint.PropertiesList:
                ref = getattr(joint, key)
                refs.append((key, (ref[0].Name, tuple(ref[1])) if isinstance(ref, tuple) else ref.Name))
        rows[joint.Name] = refs
    return rows


def definition_state(doc):
    return {link.LinkedObject.Name: (link.LinkedObject.Shape.Volume,
            tuple(link.LinkedObject.Shape.CenterOfMass), len(link.LinkedObject.Shape.Faces))
            for link in doc.Assembly.Group if link.TypeId == "App::Link"}


CASES = (
    ("REGION / rotated wire", region), ("REGION / solid input", lambda d: wrong_input(d, "REGION")),
    ("COPYFACE / annulus", copied_face), ("COPYFACE / cylindrical surface", copied_curve),
    ("EXTRUDE / rotated annulus", extrude), ("EXTRUDE / solid input", lambda d: wrong_input(d, "EXTRUDE")),
    ("PRESSPULL / link cap", push), ("EXPLODE / rotated link", explode_instance),
    ("MOVE FACE / link cap", slide_wall),
    ("MOVE HOLE / BucketLink2", lambda d: slide_hole(d, "BucketLink2", "Face18")),
    ("MOVE HOLE / StickCylinderOuter link", lambda d: slide_hole(d, "StickCylinderOuter", "Face7")),
    ("MOVE HOLE / StickCylinderOuter independent", lambda d: slide_hole(d, "StickCylinderOuter", "Face7", True)),
    ("SLICE / link", split),
    ("SUBTRACT / link", lambda d: solid_boolean(d, "SUBTRACT")), ("UNION / link", lambda d: solid_boolean(d, "UNION")),
    ("SUBTRACT / inclined profiles", lambda d: planar_boolean(d, "SUBTRACT")),
    ("UNION / overlapping profiles", lambda d: planar_boolean(d, "UNION")),
    ("UNION / touching profiles", lambda d: planar_boolean(d, "UNION", 1)),
    ("UNION / disjoint profiles", lambda d: planar_boolean(d, "UNION", 2)),
    ("UNION / inner wire, same container", lambda d: union_with_hole(d, True)),
    ("UNION / inner wire, different containers", lambda d: union_with_hole(d, False)),
    ("FILLETEDGE / link", fillet_3d), ("FILLET2D / inclined profile", fillet_2d),
    ("TRIM / inclined edge", trim), ("TRIM / two cutters", lambda d: trim(d, True)),
    ("PRESSPULL / new assembly pose", derived_part_in_motion),
)


def run(output_dir):
    """Write observed outcomes incrementally; one failing case cannot mask the rest."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    example = Path(App.getResourceDir()) / "examples" / "AssemblyExample.FCStd"
    records = []
    with tempfile.TemporaryDirectory(dir=output) as temp:
        for i, (name, operation) in enumerate(CASES):
            path = Path(temp) / f"Modeling{i:02}.FCStd"
            shutil.copyfile(example, path)
            doc = App.openDocument(str(path))
            row = {"case": name}
            try:
                refs = joint_references(doc)
                definitions = definition_state(doc)
                assert len(refs) == 17 and len(definitions) == 13
                row["result"] = operation(doc)
                assert joint_references(doc) == refs, "Joint references changed"
                assert definition_state(doc) == definitions, "A shared original definition changed"
                code = doc.Assembly.solve()
                assert code == 0, f"Solver returned {code}"
                row["solver"] = code
                assert not any("Invalid" in o.State for o in doc.Objects), "Invalid object after operation"
                row["status"] = "limited" if "limitation" in row["result"] else "passed"
            except Exception:
                row["status"] = "failed"
                row["error"] = traceback.format_exc()
            finally:
                Gui.Selection.clearSelection()
                App.closeDocument(doc.Name)
            records.append(row)
            (output / "modeling.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    return records
