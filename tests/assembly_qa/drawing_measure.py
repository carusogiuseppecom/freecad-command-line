"""Exercise the actual workbench command line on a disposable assembly document."""

import math
import re

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide6 import QtCore, QtTest, QtWidgets
from pivy import coin

from cad_command_line.panel import show_panel


def run(document, check):
    panel = show_panel()
    view = Gui.activeDocument().activeView()
    original = {obj.Name: obj.Placement for obj in document.Objects if obj.TypeId == "App::Link"}
    model_names = set(original) | {document.getObject(name).LinkedObject.Name for name in original}
    assert len(original) == 13
    assembly = document.Assembly
    link = document.BasePin
    anchor = link.Shape.Vertexes[0].Point

    def coords(point):
        return ",".join(format(value, ".14g") for value in point)

    def submit(*entries):
        for text in entries:
            panel.entry.setText(text)
            panel.submit()
        return panel.history.toPlainText().splitlines()[-1]

    def reset():
        panel.cancel()
        Gui.Selection.clearSelection()

    # Dimensions include a vertex taken from a positioned assembly instance,
    # three drawing planes, and both region and closed-wire representations.
    cases = [
        ("LINE", (coords(anchor), coords(anchor + App.Vector(3, 4, 0)), ""), "Length", 5),
        ("CIRCLE", ("XZ", "20,10,5", "8"), "Length", 8 * math.pi),
        ("REC", ("10,20", "3", "7"), "Length", 20),
        ("RECREG", ("YZ", "2,3", "4", "5"), "Area", 20),
        ("POLYREG", ("0,0", "6,0", "0,4", "C"), "Area", 12),
        ("BOX", ("XY", "10,20,3", "3", "4", "5"), "Volume", 60),
        ("CYLINDER", ("0,0,2", "D", "6", "5"), "Volume", 45 * math.pi),
        ("CONE", ("0,0,2", "3", "7"), "Volume", 21 * math.pi),
        ("SPHERE", ("0,0,0", "D", "6"), "Volume", 36 * math.pi),
        ("PYRAMID", ("0,0,0", "3", "5"), "Volume", 30),
        ("WEDGE", ("0,0,0", "3", "4", "5"), "Volume", 30),
        ("TORUS", ("0,0,0", "5", "2"), "Volume", 40 * math.pi ** 2),
        ("POLYSOLID", ("W 2", "H 3", "0,0", "10,0", ""), "Volume", 60),
    ]

    def draw(name, entries, dimension, expected):
        reset()
        before = {o.Name for o in document.Objects}
        last = submit(name, *entries)
        document.recompute()
        added = [o for o in document.Objects if o.Name not in before and o.Visibility
                 and o.isDerivedFrom("Part::Feature") and not o.Shape.isNull()]
        assert panel.point_command is None and len(added) == 1, (last, [o.Name for o in added])
        shape = added[0].Shape
        value = getattr(shape, dimension)
        assert shape.isValid() and math.isclose(value, expected, rel_tol=1e-7), (dimension, value, expected)
        if name == "LINE":
            assert (shape.Vertexes[0].Point - anchor).Length < 1e-7
        if dimension == "Volume":
            assert len(shape.Solids) == 1
        return f"{dimension} = {value:.9g}"

    for case in cases:
        check(case[0], lambda case=case: draw(*case))

    def line_dimensions():
        from cad_command_line.input_tools import ortho_mode

        reset()
        names = {obj.Name for obj in document.Objects}
        snaps = Gui.Snapper.active_snaps[:]
        previous_ortho = ortho_mode.enabled
        win = Gui.getMainWindow()
        win.activateWindow()
        QtWidgets.QApplication.setActiveWindow(win)
        keys = QtCore.Qt.Key
        try:
            Gui.Snapper.active_snaps = []
            ortho_mode.Activated(False)
            view.viewTop()
            view.fitAll()
            Gui.updateGui()
            start = App.Vector(-800, -650, 18)
            submit("LINE", coords(start))
            pointer = panel.pointer
            dims = pointer.dimensions
            assert dims.frame.isVisible() and len(dims.edits) == 2
            assert QtWidgets.QApplication.focusWidget() is panel.entry
            screen = tuple(view.getPointOnScreen(start + App.Vector(250, -145, 0)))
            pointer.hover_move(screen)
            raw = dims.point - start
            angle = math.degrees(math.atan2(raw.y, raw.x)) % 360
            assert 270 < angle < 360 and abs(raw.z) < 1e-6
            length_edit, angle_edit = dims.edits
            assert math.isclose(float(length_edit.placeholderText()), raw.Length, rel_tol=1e-7)
            assert math.isclose(float(angle_edit.placeholderText()), angle, rel_tol=1e-7)

            QtTest.QTest.keyClick(panel.entry, keys.Key_Tab)
            assert length_edit.hasFocus()
            QtTest.QTest.keyClicks(length_edit, "25,5")
            QtTest.QTest.keyClick(length_edit, keys.Key_Tab)
            assert angle_edit.hasFocus()
            QtTest.QTest.keyClicks(angle_edit, "-30")
            end = start + App.Vector(25.5 * math.cos(math.pi / 6), -12.75, 0)
            pointer.hover_move((screen[0] - 25, screen[1] + 17))
            preview = App.Vector(*pointer.vertices.point[1].getValue())
            assert (preview - end).Length < 1e-4
            QtTest.QTest.keyClick(angle_edit, keys.Key_Return)
            line, = [obj for obj in document.Objects if obj.Name not in names]
            assert (line.Shape.Vertexes[-1].Point - end).Length < 1e-7
            assert math.isclose(line.Shape.Length, 25.5)
            assert pointer.active() and dims.frame.isVisible()
            assert all(not edit.text() for edit in dims.edits)
            ortho_mode.Activated(True)
            assert dims.frame.isHidden()
            assert sum(abs(value) > 1e-7 for value in (pointer.point(screen) - end)) <= 1
            ortho_mode.Activated(False)
            assert dims.frame.isVisible()
            return "Tab lunghezza → angolo, anteprima e segmento da 25,5 mm a −30°"
        finally:
            reset()
            Gui.Snapper.active_snaps = snaps
            ortho_mode.Activated(previous_ortho)
            for name in reversed([obj.Name for obj in document.Objects if obj.Name not in names]):
                document.removeObject(name)
            document.recompute()

    check("LINE dynamic dimensions", line_dimensions)

    def cylinder_plane(option, axis, height):
        reset()
        before = {o.Name for o in document.Objects}
        center = App.Vector(10, 20, 30)
        radial = App.Vector(*(0 if i == axis else 3 for i in range(3)))
        direction = App.Vector(*(int(i == axis) for i in range(3)))
        size_point = center + radial + direction * 11
        height_point = size_point + direction * (height - 11)
        submit("CILINDRO", coords(center), "D", "XY", option)
        command = panel.point_command
        plane = "".join(sorted(option.upper()))
        assert f"Base {plane}" in panel.entry.placeholderText() and command.last_point == center
        base, _ = command.preview_paths(size_point)
        radius = radial.Length / 2
        for point in base:
            assert abs(point[axis] - center[axis]) < 1e-7
            assert math.isclose((point - center).Length, radius, rel_tol=1e-7)
        submit(coords(size_point))
        assert f"Altezza lungo {'XYZ'[axis]}" in panel.entry.placeholderText()
        base, upper, *_ = command.preview_paths(height_point)
        assert all((top - bottom - direction * height).Length < 1e-7 for bottom, top in zip(base, upper))
        last = submit(coords(height_point) if height < 0 else str(height))
        added = [o for o in document.Objects if o.Name not in before]
        assert panel.point_command is None and len(added) == 1, last
        cylinder, = added
        assert cylinder.TypeId == "Part::Cylinder" and cylinder.Shape.isValid()
        assert cylinder.Placement.Base == center
        assert math.isclose(cylinder.Radius.Value, radius, rel_tol=1e-7)
        assert cylinder.Height.Value == abs(height)
        assert (cylinder.Shape.CenterOfMass - center - direction * (height / 2)).Length < 1e-7
        return f"Base {plane}, altezza {height:+g} mm lungo {'XYZ'[axis]}"

    for plane, axis in (("XY", 2), ("XZ", 1), ("YZ", 0)):
        for option, height in ((plane, 12), (plane[::-1].lower(), -7)):
            check(f"CYLINDER {option}", lambda option=option, axis=axis, height=height:
                  cylinder_plane(option, axis, height))

    def cylinder_viewport():
        reset()
        view.viewAxonometric()
        view.fitAll()
        Gui.updateGui()
        center = App.Vector(10, 20, 30)
        lock = Gui.Snapper.isEnabled("Lock")
        Gui.Snapper.toggle_snap("Lock", False)
        try:
            submit("CYLINDER", coords(center))
            pointer = panel.pointer
            screen = tuple(view.getPointOnScreen(center + App.Vector(100, 0, 100)))
            pointer.hover_move(screen)
            assert pointer.polyline.numVertices.getNum() == 2
            submit("XZ")
            assert pointer.polyline.numVertices.getNum() == 2
            first = pointer.vertices.point[0].getValue()
            assert math.isclose(first[1], center.y) and not math.isclose(first[2], center.z)
            point = pointer.point(screen)
            assert math.isclose(point.y, center.y)
            pointer.drawing_cursor.click(screen)
            assert math.isclose(panel.point_command.radius, (point - center).Length)
            screen = tuple(view.getPointOnScreen(center + App.Vector(0, 100, 0)))
            point = pointer.point(screen)
            assert point.y > center.y and point.x == center.x and point.z == center.z
            before = {o.Name for o in document.Objects}
            pointer.drawing_cursor.click(screen)
            cylinder, = [o for o in document.Objects if o.Name not in before]
            assert panel.point_command is None and math.isclose(cylinder.Height.Value, point.y - center.y)
            return "Anteprima aggiornata su XZ dopo Invio e altezza acquisita con clic lungo Y"
        finally:
            Gui.Snapper.toggle_snap("Lock", lock)
            reset()

    check("CYLINDER viewport", cylinder_viewport)

    def slice_plane(option, axis):
        from cad_command_line.reference_edge import world_shape

        reset()
        part = document.addObject("App::Part", "SliceContainer")
        part.Placement = App.Placement(App.Vector(70, 80, 90), App.Rotation(App.Vector(0, 0, 1), 27))
        source = part.newObject("Part::Box", "SliceBox")
        source.Length, source.Width, source.Height = 20, 10, 12
        document.recompute()
        bounds = world_shape(source).BoundBox
        quota = bounds.Center[axis]
        if axis == 0:
            submit(f"SLICE {option}")
            Gui.Selection.addSelection(source)
            submit("")
        elif axis == 1:
            submit("SLICE")
            Gui.Selection.addSelection(source)
            submit(option)
        else:
            Gui.Selection.addSelection(source)
            submit("SLICE", option)
        command = panel.point_command
        assert command.normal_index == axis and panel.pointer.base_face.numVertices[0] == 4
        names = {obj.Name for obj in document.Objects}
        submit(str(quota - bounds.DiagonalLength))
        assert panel.point_command is command and source.Visibility
        assert {obj.Name for obj in document.Objects} == names
        result = submit(str(quota))
        assert panel.point_command is None and not source.Visibility, result
        pieces = [obj for obj in document.Objects if obj.Name not in names]
        assert len(pieces) == 2 and all(obj.getParent() == part for obj in pieces)
        shapes = [world_shape(obj) for obj in pieces]
        assert all(shape.isValid() and math.isclose(shape.Volume, 1200, rel_tol=1e-8) for shape in shapes)
        assert all(any(abs(face.CenterOfMass[axis] - quota) < 1e-7 for face in shape.Faces) for shape in shapes)
        return result

    for plane, axis in (("zY", 0), ("XZ", 1), ("YX", 2)):
        check(f"SLICE {plane}", lambda plane=plane, axis=axis: slice_plane(plane, axis))

    def slice_snapped_plane():
        from cad_command_line import view_styles

        reset()
        source = document.addObject("Part::Feature", "SnapSliceBox")
        source.Shape = Part.makeBox(150, 100, 40, App.Vector(4000, 300, 20))
        reference = document.addObject("Part::Feature", "SnapSliceReference")
        vertex = App.Vector(4350, 300, 35)
        reference.Shape = Part.Vertex(vertex)
        document.recompute()
        view.viewAxonometric()
        view.fitAll()
        Gui.updateGui()
        previous = view_styles.current_style(view)
        snaps = Gui.Snapper.active_snaps[:]
        try:
            view_styles.set_style(view, "xray")
            Gui.Snapper.active_snaps = ["Lock", "Endpoint"]
            Gui.Selection.addSelection(source)
            submit("SLICE", "XY")
            pointer = panel.pointer
            screen = tuple(view.getPointOnScreen(vertex))
            pointer.hover_move(screen)
            assert pointer.drawing_cursor.snap_point == vertex
            assert pointer.vertices.point[0].getValue()[2] == vertex.z
            names = {obj.Name for obj in document.Objects}
            pointer.drawing_cursor.click(screen)
            assert panel.point_command is None and not source.Visibility and reference.Visibility
            volumes = sorted(obj.Shape.Volume for obj in document.Objects if obj.Name not in names)
            assert len(volumes) == 2
            assert all(math.isclose(actual, expected) for actual, expected in zip(volumes, (225000, 375000)))
            return "Il piano XY si è agganciato al vertice di un altro oggetto a Z = 35 mm"
        finally:
            Gui.Snapper.active_snaps = snaps
            view_styles.set_style(view, previous)
            reset()

    check("SLICE snap viewport", slice_snapped_plane)

    def presspull_snap(xray):
        from cad_command_line import view_styles
        from cad_command_line.presspull_input import point_on_normal

        reset()
        names = {obj.Name for obj in document.Objects}
        previous = view_styles.current_style(view)
        snaps = Gui.Snapper.active_snaps[:]
        try:
            origin = App.Vector(-1400, 300, 20)
            source = document.addObject("Part::Feature", "SnapPressPullBox")
            source.Shape = Part.makeBox(160, 120, 90, origin)
            normal = App.Vector(0, 0, 1)
            cap = origin + App.Vector(80, 60, 90)
            distance = -30 if xray else 25
            vertex = cap + App.Vector(340, 70, distance)
            reference = document.addObject("Part::Feature", "SnapPressPullReference")
            reference.Shape = Part.Vertex(vertex)
            if xray:
                cover = document.addObject("Part::Feature", "SnapPressPullCover")
                cover.Shape = Part.makeBox(140, 140, 10, vertex + App.Vector(-70, -70, 120))
            document.recompute()
            view_styles.set_style(view, "flat_lines")
            view.viewTop()
            view.fitAll()
            Gui.updateGui()
            screen = tuple(view.getPointOnScreen(vertex))
            if xray:
                assert view.getObjectInfo(screen)["Object"] == cover.Name
                view_styles.set_style(view, "xray")
                Gui.updateGui()
            Gui.Selection.addSelection(document.Name, source.Name, "Face6")
            submit("PRESSPULL")
            pointer = panel.pointer
            assert pointer.command.normal == normal and pointer.command.last_point == cap

            Gui.Snapper.active_snaps = []
            free_point = pointer.point(screen)
            assert free_point == point_on_normal(pointer, screen, cap, normal)
            assert abs((free_point - cap).dot(normal) - distance) > 1e-3

            Gui.Snapper.active_snaps = ["Lock", "Endpoint"]
            if not xray:
                corner = origin + normal * 90
                pointer.hover_move(tuple(view.getPointOnScreen(corner)))
                assert pointer.move_snaps.winner_hit["Object"] == source.Name
                assert pointer.face_preview.transform.translation.getValue().getValue() == (0, 0, 0)
            pointer.hover_move(screen)
            assert pointer.move_snaps.winner_hit["Object"] == reference.Name
            assert pointer.face_preview.transform.translation.getValue().getValue() == (0, 0, distance)
            assert f"{distance:+g} mm" in panel.entry.placeholderText()
            before = {obj.Name for obj in document.Objects}
            pointer.release_move(screen, True)
            result, = [obj for obj in document.Objects if obj.Name not in before]
            assert panel.point_command is None and not source.Visibility and reference.Visibility
            assert result.Shape.isValid() and math.isclose(result.Shape.BoundBox.ZMax, vertex.z)
            assert math.isclose(result.Shape.Volume, 160 * 120 * (90 + distance))
            return f"Anteprima e solido allineati allo snap ({distance:+g} mm)"
        finally:
            Gui.Snapper.active_snaps = snaps
            view_styles.set_style(view, previous)
            reset()
            for name in reversed([obj.Name for obj in document.Objects if obj.Name not in names]):
                document.removeObject(name)
            document.recompute()

    check("PRESSPULL snap shaded", lambda: presspull_snap(False))
    check("PRESSPULL snap X-ray", lambda: presspull_snap(True))

    def points(option, entries, expected):
        reset()
        result = submit("MEA " + option, *entries)
        assert expected in result and panel.point_command is None, result
        return result

    check("MEA D", lambda: points("D", (coords(anchor), coords(anchor + App.Vector(3, 4, 12))), "Distanza 13 mm"))
    check("MEA A", lambda: points("A", ("1,2,3", "1,3,3", "1,2,4"), "Angolo 90"))
    check("MEA AR P", lambda: points("AR P", ("0,0", "10,0", "10,5", "0,5", ""), "Area 50 mm"))

    def selected(option, path, expected):
        reset()
        submit("MEA " + option)
        Gui.Selection.addSelection(document.Name, assembly.Name, link.Name + "." + path)
        result = submit("")
        assert panel.selection is None and expected in result, result
        return result

    circ = next((i, edge) for i, edge in enumerate(link.Shape.Edges, 1) if isinstance(edge.Curve, Part.Circle))
    flat = next((i, face) for i, face in enumerate(link.Shape.Faces, 1) if isinstance(face.Surface, Part.Plane))
    check("MEA R", lambda: selected("R", f"Edge{circ[0]}", f"Raggio {circ[1].Curve.Radius:.7g} mm"))
    check("MEA AR", lambda: selected("AR", f"Face{flat[0]}", f"Area {flat[1].Area:.7g} mm"))
    check("MEA V", lambda: selected("V", "", f"Volume {link.Shape.Volume:.7g} mm"))

    def quick():
        reset()
        view.viewAxonometric()
        view.fitAll()
        Gui.updateGui()
        submit("MEA Q")
        # Feed a projected model point through the same Coin hit test as hover.
        for obj in (document.Bucket, document.Boom, document.Base):
            for face in obj.Shape.Faces:
                pos = tuple(view.getPointOnScreen(face.CenterOfMass))
                hit = view.getObjectInfo(pos)
                if not hit or not hit.get("Object") or not hit.get("Component", "").startswith("Face"):
                    continue
                owner = document.getObject(hit["Object"])
                if owner is None or owner.Name not in model_names:
                    continue
                geometry = Part.getShape(owner, hit["Component"], needSubElement=True)
                event = coin.SoLocation2Event()
                event.setPosition(coin.SbVec2s(*pos))
                result = panel.selection.value_at(event)
                if result.startswith("Area "):
                    assert math.isclose(float(re.search(r"Area ([^ ]+)", result)[1]), geometry.Area, rel_tol=1e-6)
                    return result
        raise AssertionError("Nessuna faccia dell'assieme acquisita nella vista")

    check("MEA Q", quick)
    reset()

    def edit_driven_dimension():
        cylinder = next(o for o in document.Objects if o.TypeId == "Part::Cylinder")
        cylinder.setExpression("Height", "2 * Radius")
        document.recompute()
        Gui.Selection.addSelection(cylinder)
        submit("EDIT")
        dialog = panel.edit_dialog
        assert dialog and set(dialog.inputs) == {"Radius"}
        note = next(label.text() for label in dialog.findChildren(QtWidgets.QLabel) if "espressione" in label.text())
        assert "Height" in note and "formula" in note
        dialog.inputs["Radius"].setText("4")
        dialog.accept()
        assert cylinder.Height.Value == 8 and cylinder.ExpressionEngine
        return "Height driven by expression; Radius editable; formula preserved"

    check("EDIT driven dimension", edit_driven_dimension)
    reset()

    def blocked_axis_move(obj, expected):
        reset()
        panel.selection_filter.choose("")
        Gui.Selection.addSelection(obj)
        panel.start_axis_move(App.Vector(1, 0, 0))
        message = submit("5")
        assert expected in message and obj.Label in message, message
        assert obj.Placement.isSame(original[obj.Name], 1e-8)
        return message

    check("MOVE grounded warning in command line", lambda: blocked_axis_move(link, document.GroundedJoint.Label))
    check("MOVE joint warning in command line", lambda: blocked_axis_move(document.Boom, "sospendi o rimuovi"))
    reset()

    def intact():
        assert all(document.getObject(name).Placement.isSame(pose, 1e-8) for name, pose in original.items())
        assert len(document.Joints.Group) == 17
        return "13 instance placements and 17 joints retained"

    check("Assembly after drafting", intact)
