"""Exercise the actual workbench command line on a disposable assembly document."""

import math
import re

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtWidgets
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
