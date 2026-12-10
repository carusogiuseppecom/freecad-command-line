"""Verify EDIT against actual Draft, Part and imported boundary geometry."""

import math
import unittest

import Draft
import FreeCAD as App
import Part

from cad_command_line.edit_dimensions import apply_dimensions, dimension_notice, fields_for
from cad_command_line.editing import transaction


V = App.Vector


class EditDimensionsTest(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("TestEditDimensions")
        self.addCleanup(App.closeDocument, self.doc.Name)
        self.doc.UndoMode = 1

    def edit(self, obj, **changes):
        with transaction(self.doc, "EDIT", recompute=False):
            apply_dimensions(obj, changes)

    def test_existing_parametric_cylinder_in_container(self):
        container = self.doc.addObject("App::Part", "Part")
        container.Placement.Base = V(17, 18, 19)
        cylinder = container.newObject("Part::Cylinder", "Cylinder")
        cylinder.Placement = App.Placement(V(4, 5, 6), App.Rotation(V(1, 0, 0), 180))
        cylinder.Radius, cylinder.Height = 5, 6
        self.doc.recompute()
        original = container.Placement * cylinder.Placement
        self.edit(cylinder, Radius=8, Height=11)
        self.assertEqual(self.doc.getObject(cylinder.Name), cylinder)
        self.assertEqual(fields_for(cylinder), {"Radius": 8, "Height": 11})
        self.assertEqual(container.Placement * cylinder.Placement, original)
        self.assertAlmostEqual(cylinder.Shape.Volume, math.pi * 8**2 * 11)
        self.doc.undo()
        self.assertEqual(fields_for(cylinder), {"Radius": 5, "Height": 6})
        self.doc.redo()
        self.assertEqual(fields_for(cylinder), {"Radius": 8, "Height": 11})

    def test_draft_line_keeps_first_endpoint_and_direction_after_move_and_undo(self):
        line = Draft.make_line(V(9, -1, 4), V(2, 8, 21))
        line.Placement = App.Placement(V(20, -8, 5), App.Rotation(V(1, 3, 5), 43))
        self.doc.recompute()
        original = line.Placement
        start, end = line.Start, line.End
        direction = (end - start).normalize()
        self.edit(line, Length=13.25)
        for length, action in ((13.25, None), ((end - start).Length, self.doc.undo), (13.25, self.doc.redo)):
            if action:
                action()
            self.assertEqual(line.Placement, original)
            self.assertTrue(line.Start.isEqual(start, 1e-7))
            self.assertTrue(line.End.isEqual(start + direction * length, 1e-7))
            self.assertAlmostEqual(line.Shape.Length, length)

    def test_static_line_and_native_line(self):
        start, end = V(2, 5, 8), V(4, 5, 9)
        native = self.doc.addObject("Part::Line", "Line")
        native.X1, native.Y1, native.Z1 = start
        native.X2, native.Y2, native.Z2 = end
        static = self.doc.addObject("Part::Feature", "ImportedLine")
        edge = Part.makeLine(end, start)
        edge.reverse()
        static.Shape = Part.Wire(edge)
        for obj in (native, static):
            obj.Placement = App.Placement(V(23, 41, 5), App.Rotation(V(1, 3, 1), 55))
            self.doc.recompute()
            original = obj.Placement
            a, b = [v.Point for v in obj.Shape.Edges[0].Vertexes]
            self.edit(obj, Length=5)
            after = [v.Point for v in obj.Shape.Edges[0].Vertexes]
            self.assertTrue(a.isEqual(after[0], 1e-7))
            self.assertTrue((a + (b - a).normalize() * 5).isEqual(after[1], 1e-7))
            self.assertAlmostEqual(obj.Shape.Length, 5)
            self.assertEqual(obj.Placement, original)

    def test_static_cylinder_retains_frame_base_seam_and_face_order(self):
        cylinder = self.doc.addObject("Part::Feature", "ImportedSolid")
        base = V(4, -5, 9)
        axis = V(-1, 3, 5).normalize()
        barrel, top, bottom = Part.makeCylinder(8, 20, base, axis).Faces
        cylinder.Shape = Part.makeSolid(Part.makeShell([bottom, barrel, top]))
        cylinder.Placement = App.Placement(V(10, -3, 5), App.Rotation(V(4, 3, 2), 20))
        self.doc.recompute()
        placement = cylinder.Placement
        world_base = placement.multVec(base)
        before = cylinder.Shape.Faces
        kinds = [f.Surface.TypeId for f in before]
        u, _, v, _ = before[1].ParameterRange
        seam = (before[1].valueAt(u, v) - world_base).normalize()
        self.edit(cylinder, Height=12, Radius=3)
        after = cylinder.Shape.Faces
        self.assertEqual(kinds, [f.Surface.TypeId for f in after])
        self.assertTrue(after[0].CenterOfMass.isEqual(world_base, 1e-7))
        self.assertTrue(after[2].CenterOfMass.isEqual(placement.multVec(base + axis * 12), 1e-7))
        self.assertTrue(after[1].valueAt(u, v).isEqual(world_base + seam * 3, 1e-7))
        self.assertAlmostEqual(fields_for(cylinder)["Height"], 12)
        self.assertAlmostEqual(cylinder.Shape.Volume, math.pi * 3**2 * 12)
        self.assertEqual(cylinder.Placement, placement)

    def test_inverted_static_cylinder_and_partdesign_primitive(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        feature = body.newObject("PartDesign::AdditiveCylinder", "Feature")
        self.doc.recompute()
        self.assertFalse(fields_for(body))
        self.edit(feature, Radius=5, Height=7)
        self.assertEqual(body.Tip, feature)
        self.assertAlmostEqual(body.Shape.Volume, math.pi * 25 * 7)
        inverted = self.doc.addObject("Part::Feature", "Inverted")
        s = Part.makeCylinder(8, 20, V(9, -1, 5), V(-3, 5, 6))
        s.reverse()
        inverted.Shape = s
        self.edit(inverted, Height=13)
        self.assertAlmostEqual(inverted.Shape.Volume, -math.pi * 8**2 * 13)
        self.assertTrue(inverted.Shape.isValid())

    def test_torus_cone_box_and_draft_circle_rectangle(self):
        torus = self.doc.addObject("Part::Torus", "Toro")
        cone = self.doc.addObject("Part::Cone", "Cono")
        box = self.doc.addObject("Part::Box", "Box")
        circle = Draft.make_circle(3, face=False)
        rectangle = Draft.make_rectangle(4, 8, face=False)
        self.doc.recompute()
        for obj, change in ((torus, {"Radius1": 8, "Radius2": 1}),
                            (cone, {"Radius1": 6, "Radius2": 0, "Height": 3}),
                            (box, {"Length": 9, "Width": 4, "Height": 3}),
                            (circle, {"Radius": 5}), (rectangle, {"Length": 4, "Height": 12})):
            self.edit(obj, **change)
            self.assertEqual(fields_for(obj), change)
        with self.assertRaises(ValueError):
            self.edit(torus, Radius2=8)
        self.assertEqual(torus.Radius2.Value, 1)

    def test_expression_invalid_measure_and_unsupported_geometry(self):
        obj = self.doc.addObject("Part::Cylinder", "Cylinder")
        obj.setExpression("Height", "2 * Radius")
        self.doc.recompute()
        self.assertNotIn("Height", fields_for(obj))
        self.assertIn("Height", dimension_notice(obj))
        with self.assertRaisesRegex(ValueError, "espressione"):
            self.edit(obj, Radius=8, Height=10)
        with self.assertRaises(ValueError):
            self.edit(obj, Radius=float("nan"))
        self.assertEqual(obj.Radius.Value, 2)
        self.edit(obj, Radius=5)
        self.assertEqual(obj.Height.Value, 10)
        hollow = self.doc.addObject("Part::Feature", "Hollow")
        hollow.Shape = Part.makeCylinder(5, 4).cut(Part.makeCylinder(3, 4))
        self.assertEqual(fields_for(hollow), {})
        self.assertEqual(dimension_notice(hollow), "")
        sector = self.doc.addObject("Part::Feature", "Sector")
        sector.Shape = Part.makeCylinder(5, 4, V(), V(0, 0, 1), 120)
        self.assertEqual(fields_for(sector), {})
