"""Exercise placement, selection sets and editable snapshots in a live FreeCAD session.

Call run(path_to_AssemblyExample, output_directory) from a disposable FreeCAD
GUI/profile. Only copies under a temporary directory are ever opened for editing.
"""

import json
import math
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import FreeCAD as App
import FreeCADGui as Gui

from cad_command_line import edit_dimensions, editing, groups, rotate3d, scaling
from cad_command_line.selection_filter import selected_objects


V = App.Vector
EPS = 1e-5


def links(doc):
    return [obj for obj in doc.Assembly.Group if obj.isDerivedFrom("App::Link")]


def world(obj):
    # Independent reference, accounting for the ancestor's frame exactly once.
    shape = obj.Shape.copy()
    parent = obj.getParentGeoFeatureGroup()
    if parent is not None:
        shape.Placement = parent.getGlobalPlacement() * shape.Placement
    return shape


def distance(a, b):
    return (a - b).Length


def fingerprint(obj):
    shape = world(obj)
    return (round(shape.Volume, 5), tuple(tuple(round(i, 6) for i in v.Point) for v in shape.Vertexes))


def signature(doc):
    if not getattr(doc, "Assembly", None):
        return ()
    return ([(o.Name, o.LinkedObject.Name, fingerprint(o.LinkedObject)) for o in links(doc)],
            [(j.Name, tuple(o.Name for o in j.OutList)) for j in doc.Joints.Group])


def normalize(doc, path):
    """Make exactly one independent, world-positioned BRep per visible link."""
    snapshot = App.newDocument("EditableParts")
    try:
        expected = {}
        for obj in links(doc):
            part = snapshot.addObject("Part::Feature", obj.Name)
            part.Label = obj.Label
            part.Shape = world(obj)
            appearance = obj.ViewObject if obj.ViewObject.OverrideMaterial else obj.LinkedObject.ViewObject
            part.ViewObject.ShapeAppearance = appearance.ShapeAppearance
            expected[part.Name] = fingerprint(obj)
            assert part.Shape.isValid()
            # Compare vertices in the copied mesh-free BRep against FreeCAD's
            # own path resolver on the assembly, including parent transforms.
            for i, vertex in enumerate(part.Shape.Vertexes, 1):
                native = doc.Assembly.getSubObject(f"{obj.Name}.Vertex{i}")
                assert distance(native.Point, vertex.Point) < EPS
        snapshot.recompute()
        Gui.updateGui()
        view = Gui.activeDocument().activeView()
        view.viewAxonometric()
        view.fitAll()
        snapshot.saveAs(str(path))
    finally:
        App.closeDocument(snapshot.Name)
    reopened = App.openDocument(str(path))
    try:
        assert len(reopened.Objects) == len(expected) == 13
        assert all(obj.TypeId == "Part::Feature" and not obj.OutList for obj in reopened.Objects)
        assert all(expected[obj.Name] == fingerprint(obj) for obj in reopened.Objects)
        Gui.updateGui()
        view = Gui.activeDocument().activeView()
        width, height = view.getSize()
        for obj in reopened.Objects:
            assert obj.Visibility
            for vertex in obj.Shape.Vertexes:
                x, y = view.getPointOnScreen(vertex.Point)
                assert 0 <= x < width and 0 <= y < height
        return sum(obj.Shape.Volume for obj in reopened.Objects)
    finally:
        App.closeDocument(reopened.Name)


def expect_centers(doc, expected):
    return max(distance(world(doc.getObject(key)).CenterOfMass, val) for key, val in expected.items())


def transform(doc, command):
    objects = [doc.Boom, doc.Stick] if command == "MOVE multiple" else [doc.Boom]
    original = {obj.Name: world(obj).CenterOfMass for obj in objects}
    names = list(original)
    if command == "3DROTATE":
        cmd = rotate3d.RotatePoints(doc, names)
        cmd.accept_point(V())
        cmd.feed("Z")
        cmd.feed("90")
        rotation = App.Rotation(V(0, 0, 1), 90)
        return {key: rotation.multVec(point) for key, point in original.items()}
    if command == "MOVE axis X":
        cmd = editing.MovePoints(doc, names, base=original["Boom"], axis=V(1, 0, 0))
        cmd.feed("5")
        delta = V(5, 0, 0)
    else:
        delta = V(2, 3, 5)
        cmd = editing.MovePoints(doc, names)
        cmd.accept_point(original["Boom"])
        cmd.accept_point(original["Boom"] + delta)
    return {key: point + delta for key, point in original.items()}


def derived(doc, command):
    source = doc.Boom
    source_shape = world(source)
    center = source_shape.CenterOfMass
    if command == "SCALE":
        cmd = scaling.ScalePoints(doc, source)
        pivot = center + V(11, 12, 21)
        cmd.accept_point(pivot)
        cmd.feed("0.5")
        result = cmd.result
        expected, volume = pivot + (center - pivot) * 0.5, source_shape.Volume * 0.5**3
    else:
        results = []
        cmd = editing.EditPoints(SimpleNamespace(select_result=results.extend), doc, command, [source.Name])
        if command == "MIRROR":
            cmd.feed("0,0")
            cmd.feed("10,0")
            expected = V(center.x, -center.y, center.z)
        else:
            cmd.feed("XY")
            expected = V(center.x, center.y, -center.z)
        result, = results
        volume = source_shape.Volume
    assert result.Shape.isValid() and math.isclose(result.Shape.Volume, volume, rel_tol=1e-7)
    return result, expected


def check_warnings(example, output):
    results = []
    with tempfile.TemporaryDirectory(dir=output) as location:
        filename = Path(location) / "Warnings.FCStd"
        shutil.copyfile(example, filename)
        doc = App.openDocument(str(filename))
        try:
            loose = doc.Assembly.newObject("App::Link", "FreeLink")
            loose.LinkedObject = doc.Boom.LinkedObject
            loose.LinkPlacement = App.Placement(V(30, 0, 0), App.Rotation())
            box = doc.addObject("Part::Box", "Driven")
            box.setExpression("Placement.Base.x", "11 mm")
            support = doc.addObject("Part::Box", "SupportBox")
            mapped = doc.addObject("Part::Box", "Mapped")
            if "MapMode" not in mapped.PropertiesList:
                mapped.addExtension("Part::AttachExtensionPython")
            mapped.AttachmentSupport = [(support, ["Face6"])]
            mapped.MapMode = "FlatFace"
            locked = doc.addObject("Part::Box", "Locked")
            locked.setEditorMode("Placement", 1)
            doc.recompute()
            joints = [j for j in doc.Joints.Group if
                      any(ref and ref[0] == doc.Boom for ref in
                          (getattr(j, "Reference1", None), getattr(j, "Reference2", None)))]
            assert len(joints) > 1
            joints[0].Suppressed = True
            doc.recompute()
            included = [f"«{j.Label}»" for j in joints[1:]]
            checks = [(doc.Boom, ["sospendi o rimuovi", *included], [f"«{joints[0].Label}»"]),
                      (doc.BasePin, ["GroundedJoint", "rimuovi il fissaggio"], []),
                      (locked, ["sola lettura"], ["giunti", "fissaggio"]),
                      (mapped, ["supporto", "Map Mode"], ["giunti", "fissaggio"]),
                      (box, ["espressione", "Placement.Base.x"], ["giunti", "fissaggio"]),
                      (loose, [], [])]
            for obj, needed, forbidden in checks:
                for command in ("MOVE", "3DROTATE"):
                    initial = App.Placement(obj.Placement)
                    msg = ""
                    try:
                        if command == "MOVE":
                            editing.move(doc, [obj], V(5, 0, 0))
                            expected = initial.Base + V(5, 0, 0)
                        else:
                            cmd = rotate3d.RotatePoints(doc, [obj.Name])
                            cmd.accept_point(V())
                            cmd.feed("Z")
                            cmd.feed("90")
                            expected = App.Rotation(V(0, 0, 1), 90).multVec(initial.Base)
                    except ValueError as exc:
                        msg = str(exc)
                    if needed:
                        correct = (all(s in msg for s in needed) and all(s not in msg for s in forbidden)
                                   and distance(initial.Base, obj.Placement.Base) < EPS
                                   and initial.Rotation.isSame(obj.Placement.Rotation, 1e-8))
                    else:
                        correct = not msg and distance(expected, obj.Placement.Base) < EPS
                    results.append(dict(command=command, target=obj.Label, message=msg, ok=correct))
            # An expression on X still allows an independent translation on Y.
            origin = App.Vector(box.Placement.Base)
            editing.move(doc, [box], V(0, 3, 0))
            results.append(dict(command="MOVE Y, X driven", target=box.Label,
                                ok=distance(box.Placement.Base, origin + V(0, 3, 0)) < EPS))
        finally:
            App.closeDocument(doc.Name)
    (Path(output) / "placement-warnings.json").write_text(json.dumps(results, ensure_ascii=False, indent=2),
                                                        encoding="utf-8")
    return results


def run(example, output_dir):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    rows = []

    def record(command, mode, status, **data):
        rows.append(dict(command=command, mode=mode, status=status, **data))
        (output / "transforms.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    with tempfile.TemporaryDirectory(dir=output) as location:
        work = Path(location)
        workcopy = work / "Native.FCStd"
        shutil.copyfile(example, workcopy)
        doc = App.openDocument(str(workcopy))
        snapshot = work / "Snapshot.FCStd"
        try:
            assert doc.Assembly.solve() == 0 and len(doc.Joints.Group) == 17
            volume = normalize(doc, snapshot)
            example_copy = output / "AssemblyExample-parti-indipendenti.FCStd"
            if not example_copy.exists():
                shutil.copyfile(snapshot, example_copy)
            record("NORMALIZE", "native", "PASS", parts=13, joints_before=17, joints_after=0,
                   volume_mm3=volume, checked="all world vertices, volume, save and reopen")
            # Same example with a deliberately displaced top-level assembly.
            doc.Assembly.Placement = App.Placement(V(30, 50, 70), App.Rotation(V(0, 0, 1), 30))
            doc.recompute()
            normalize(doc, work / "SnapshotMoved.FCStd")
            record("NORMALIZE", "assembly moved", "PASS", parts=13)
        finally:
            App.closeDocument(doc.Name)

        for mode, template in (("native", workcopy), ("snapshot", snapshot), ("assembly moved", workcopy)):
            commands = ["MOVE", "MOVE axis X", "MOVE multiple", "3DROTATE", "SCALE",
                        "MIRROR", "MIRROR3D", "GROUP/UNGROUP", "EDIT"]
            if mode == "native":
                commands += ["MOVE grounded", "3DROTATE grounded", "MOVE free link", "MOVE mixed", "MOVE undo disabled",
                             "EDIT source", "SELECT face to link"]
            if mode == "assembly moved":
                commands = ["SCALE", "MIRROR", "MIRROR3D", "3DROTATE center"]
            for command in commands:
                # Each attempt starts with untouched fixtures, even after errors.
                filename = work / "Trial.FCStd"
                shutil.copyfile(template, filename)
                doc = App.openDocument(str(filename))
                try:
                    assembly = getattr(doc, "Assembly", None)
                    if mode == "assembly moved":
                        assembly.Placement = App.Placement(V(30, 50, 70), App.Rotation(V(0, 0, 1), 30))
                        doc.recompute()
                    baseline = signature(doc)
                    initial_poses = {obj.Name: App.Placement(obj.Placement) for obj in links(doc)} if assembly else {}
                    if command == "MOVE undo disabled":
                        doc.UndoMode = 0
                    if command == "3DROTATE center":
                        cmd = rotate3d.RotatePoints(doc, [doc.Boom.Name, doc.Stick.Name])
                        box = App.BoundBox()
                        for item in (doc.Boom, doc.Stick):
                            box.add(world(item).BoundBox)
                        error = distance(cmd.default_center, box.Center)
                        record(command, mode, "PASS" if error < EPS else "FAIL", error_mm=error)
                        continue
                    if command in ("MOVE free link", "MOVE mixed"):
                        source = doc.Boom.LinkedObject
                        free = assembly.newObject("App::Link", "FreeLink")
                        free.LinkedObject = source
                        free.LinkPlacement = App.Placement(V(100, 120, 25), App.Rotation())
                        doc.recompute()
                        initial_poses[free.Name] = App.Placement(free.Placement)
                        baseline = signature(doc)
                        center = world(free).CenterOfMass
                        if command == "MOVE free link":
                            editing.move(doc, [free], V(5, 0, 0))
                            assert assembly.solve() == 0
                            assert distance(world(free).CenterOfMass, center + V(5, 0, 0)) < EPS
                            assert signature(doc) == baseline
                            record(command, mode, "PASS", selected=free.Name, translation_mm=5)
                        else:
                            editing.move(doc, [free, doc.Boom], V(5, 0, 0))
                            record(command, mode, "FAIL", reason="Rejected whole batch expected")
                        continue
                    if command.endswith("grounded"):
                        grounded = doc.GroundedJoint.ObjectToGround
                        initial = fingerprint(grounded)
                        try:
                            if command.startswith("MOVE"):
                                editing.move(doc, [grounded], V(5, 0, 0))
                            else:
                                rotate3d.RotatePoints(doc, [grounded.Name])
                        except ValueError as exc:
                            assert initial == fingerprint(grounded)
                            assert doc.GroundedJoint.Label in str(exc) and "rimuovi il fissaggio" in str(exc)
                            record(command, mode, "PROTECTED", object=grounded.Name, message=str(exc))
                        else:
                            record(command, mode, "FAIL", reason="Grounded component accepted")
                        continue
                    if command == "SELECT face to link":
                        Gui.Selection.clearSelection()
                        Gui.Selection.addSelection(doc.Name, assembly.Name, "Boom.Face1")
                        selection = selected_objects(doc, whole_bodies=True)
                        assert selection == [doc.Boom]
                        record(command, mode, "PASS", owner=selection[0].Name)
                        continue
                    if command.startswith("EDIT"):
                        target = doc.Boom.LinkedObject if command == "EDIT source" else doc.Boom
                        values = edit_dimensions.fields_for(target)
                        record(command, mode, "LIMIT" if not values else "PASS", type=target.TypeId,
                               dimensions=values, route="native data properties" if not values else "dimension dialog")
                        continue
                    if command == "GROUP/UNGROUP":
                        group = groups.create_group(doc, [doc.Boom, doc.Stick])
                        assert groups.expand([doc.Stick]) == [doc.Boom, doc.Stick]
                        name = group.Name
                        doc.save()
                        App.closeDocument(doc.Name)
                        doc = App.openDocument(str(filename))
                        assert groups.expand([doc.Boom]) == [doc.Boom, doc.Stick]
                        assert groups.ungroup(doc, [doc.Boom]) == [doc.Boom, doc.Stick]
                        assert doc.getObject(name) is None and signature(doc) == baseline
                        record(command, mode, "PASS", members=2, persistence=True)
                        continue
                    source_before = fingerprint(doc.Boom)
                    if command in ("SCALE", "MIRROR", "MIRROR3D"):
                        result, expected_center = derived(doc, command)
                        expected = {result.Name: expected_center}
                        assert source_before == fingerprint(doc.Boom)
                        extra = {"result_type": result.TypeId, "source_visible": doc.Boom.Visibility}
                    else:
                        expected = transform(doc, command)
                        extra = {}
                    doc.recompute()
                    immediate = expect_centers(doc, expected)
                    solver = assembly.solve() if assembly else None
                    doc.recompute()
                    solved = expect_centers(doc, expected)
                    assert signature(doc) == baseline
                    doc.save()
                    App.closeDocument(doc.Name)
                    doc = App.openDocument(str(filename))
                    persisted = expect_centers(doc, expected)
                    assert signature(doc) == baseline
                    status = "PASS"
                    if max(immediate, solved, persisted) > EPS or solver not in (0, None):
                        status = "CONSTRAINED" if assembly and command.startswith(("MOVE", "3DROTATE")) else "FAIL"
                    record(command, mode, status, error_after_command_mm=immediate, solve_code=solver,
                           error_after_solve_mm=solved, error_after_reopen_mm=persisted, **extra)
                except ValueError as exc:
                    if assembly and command.startswith(("MOVE", "3DROTATE")):
                        pose_error = max(distance(doc.getObject(name).Placement.Base, pose.Base)
                                         for name, pose in initial_poses.items())
                        rotations_unchanged = all(pose.Rotation.isSame(doc.getObject(name).Placement.Rotation, 1e-8)
                                                  for name, pose in initial_poses.items())
                        intact = (pose_error < EPS and rotations_unchanged and signature(doc) == baseline
                                  and "sospendi o rimuovi" in str(exc) and doc.Boom.Label in str(exc))
                        record(command, mode, "PROTECTED" if intact else "FAIL", error=str(exc),
                               rollback_max_translation_mm=pose_error, rotations_restored=rotations_unchanged)
                    else:
                        record(command, mode, "ERROR", error=str(exc))
                except Exception as exc:
                    record(command, mode, "ERROR", error=f"{type(exc).__name__}: {exc}")
                finally:
                    if doc.Name in App.listDocuments():
                        App.closeDocument(doc.Name)
    check_warnings(example, output)
    return rows
