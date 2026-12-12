import math
import unittest
from types import SimpleNamespace

import FreeCAD as App
import Part

from cad_command_line import groups
from cad_command_line.face_move import apply_face_move, delete_selected_faces, edge_target, face_targets, target_from_hit


V = App.Vector


def plate():
    return Part.makeBox(30, 20, 6).cut(Part.makeCylinder(2, 6, V(8, 8, 0))).Solids[0]


def cylinder_name(obj):
    return next(f"Face{i}" for i, face in enumerate(obj.Shape.Faces, 1)
                if isinstance(face.Surface, Part.Cylinder))


class FaceMoveTests(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("FaceMoveTest")
        self.addCleanup(App.closeDocument, self.doc.Name)
        self.doc.UndoMode = 1
        self.part = self.doc.addObject("App::Part", "Parent")
        self.part.Placement = App.Placement(V(60, 10, 4), App.Rotation(V(0, 0, 1), 90))

    def pick(self, obj, *paths):
        return face_targets(self.doc, [SimpleNamespace(Object=obj, SubElementNames=paths)])

    def check_position(self, expected, actual):
        self.assertLess((actual - expected).Length, 1e-6)

    def test_imported_plate_preview_commit_and_undo(self):
        obj = self.part.newObject("Part::Feature", "Imported")
        obj.Shape = plate()
        obj.Placement = App.Placement(V(2, 0, 0), App.Rotation(V(0, 0, 1), 15))
        self.doc.recompute()
        self.doc.clearUndos()
        name = cylinder_name(obj)
        target = self.pick(self.part, obj.Name + "." + name)
        center = target.center
        placement = obj.Placement
        original_volume = obj.Shape.Volume
        delta = V(3, 0, 0)
        preview = target.preview(delta)
        barrel = next(f for f in preview.Faces if isinstance(f.Surface, Part.Cylinder))
        self.check_position(center + delta, barrel.CenterOfMass)
        self.check_position(center, self.pick(obj, name).center)
        self.assertEqual(self.doc.UndoCount, 0)
        self.assertEqual(apply_face_move(self.doc, target, delta), obj)
        self.assertTrue(obj.Placement.isSame(placement, 1e-8))
        self.assertAlmostEqual(obj.Shape.Volume, original_volume)
        self.check_position(center + delta, self.pick(obj, cylinder_name(obj)).center)
        self.assertEqual(self.doc.UndoCount, 1)
        self.doc.undo()
        self.check_position(center, self.pick(obj, cylinder_name(obj)).center)
        self.doc.redo()
        self.check_position(center + delta, self.pick(obj, cylinder_name(obj)).center)

    def test_delete_hole_keeps_source_placement_and_undo(self):
        obj = self.part.newObject("Part::Feature", "Imported")
        obj.Shape = plate()
        obj.Placement = App.Placement(V(2, 0, 0), App.Rotation(V(0, 0, 1), 15))
        self.doc.recompute()
        self.doc.clearUndos()
        placement = obj.Placement
        selection = [SimpleNamespace(Object=self.part, SubElementNames=(f"{obj.Name}.{cylinder_name(obj)}",))]
        self.assertEqual(delete_selected_faces(self.doc, selection), [obj])
        self.assertTrue(obj.Placement.isSame(placement, 1e-8))
        self.assertAlmostEqual(obj.Shape.Volume, 30 * 20 * 6)
        self.assertEqual(self.doc.UndoCount, 1)
        self.doc.undo()
        self.assertAlmostEqual(obj.Shape.Volume, plate().Volume)

    def test_body_pick_and_tip_pick_refer_to_same_host(self):
        body = self.part.newObject("PartDesign::Body", "Body")
        body.Placement = App.Placement(V(2, 5, 1), App.Rotation(V(0, 0, 1), 20))
        tip = body.newObject("PartDesign::Feature", "Base")
        tip.Shape = plate()
        tip.Placement = App.Placement(V(3, 2, 1), App.Rotation(V(0, 0, 1), 30))
        self.doc.recompute()
        target = self.pick(self.part, f"{body.Name}." + cylinder_name(body))
        self.assertEqual(target.source, tip)
        self.check_position(self.pick(tip, cylinder_name(tip)).center, target.center)
        edited = apply_face_move(self.doc, target, V(2, 0, 0))
        self.assertEqual(edited, body.Tip)
        self.check_position(self.pick(body, cylinder_name(body)).center, target.center + V(2, 0, 0))
        self.doc.undo()
        self.assertEqual(body.Tip, tip)

    def test_edge_moves_two_vertices_and_tilts_the_body_face(self):
        body = self.part.newObject("PartDesign::Body", "Body")
        body.Placement.Base = V(2, 5, 1)
        tip = body.newObject("PartDesign::Feature", "Tip")
        tip.Shape = Part.makeBox(30, 20, 6)
        self.doc.recompute()
        midpoint = body.Placement.multVec(V(30, 10, 6))
        index = next(i for i, edge in enumerate(body.Shape.Edges, 1)
                     if (edge.valueAt(edge.getParameterByLength(edge.Length / 2)) - midpoint).Length < 1e-7)
        selection = [SimpleNamespace(Object=self.part, SubElementNames=(f"{body.Name}.Edge{index}",))]
        target = edge_target(self.doc, selection)
        self.assertEqual(target.source, tip)
        self.check_position(self.part.Placement.multVec(midpoint), target.center)
        self.assertEqual(set(target.axes), {1, 2})
        self.assertTrue(target.preview(V(1, 0, 0)).isValid())
        result = apply_face_move(self.doc, target, V(0, 0, 2))
        self.assertEqual(body.Tip, result)
        self.assertAlmostEqual(result.Shape.Volume, 30 * 20 * 7)
        self.assertEqual(sorted(vertex.Point.z for vertex in result.Shape.Vertexes), [0, 0, 0, 0, 6, 6, 8, 8])

    def test_move_chord_of_a_rounded_solid(self):
        obj = self.doc.addObject("Part::Feature", "Rounded")
        start, end = V(0, -15, 0), V(0, 15, 0)
        arc = Part.Arc(start, V(15, 0, 0), end).toShape()
        face = Part.Face(Part.Wire([arc, Part.makeLine(end, start)]))
        height = V(0, 0, 30)
        obj.Shape = face.extrude(height)
        self.doc.recompute()
        index = next(i for i, edge in enumerate(obj.Shape.Edges, 1)
                     if isinstance(edge.Curve, Part.Line) and (edge.CenterOfMass - height).Length < 1e-7)
        selection = [SimpleNamespace(Object=obj, SubElementNames=(f"Edge{index}",))]
        target = edge_target(self.doc, selection)
        for delta in (V(0, 0, 4), V(2, 3, -4)):
            with self.subTest(delta=delta):
                result = target.preview(delta)
                self.assertTrue(result.isValid() and result.isClosed())
                self.assertAlmostEqual(result.Volume, face.Area * (30 + delta.z), places=5)
                arcs = [edge for edge in result.Edges if isinstance(edge.Curve, Part.Circle)]
                self.assertEqual(len(arcs), 2)
                for boundary in arcs:
                    self.assertAlmostEqual(boundary.Curve.Radius, 15)
                for point in (start, end, start + height + delta, end + height + delta):
                    self.assertTrue(any((vertex.Point - point).Length < 1e-6 for vertex in result.Vertexes), point)

    def test_move_top_edge_between_corner_fillets(self):
        obj = self.doc.addObject("Part::Feature", "Filleted")
        box = Part.makeBox(50, 40, 25)
        obj.Shape = box.makeFillet(5, [edge for edge in box.Edges if abs(edge.tangentAt(0).z) > 0.99])
        self.doc.recompute()
        midpoint = V(25, 0, 25)
        index = next(i for i, edge in enumerate(obj.Shape.Edges, 1)
                     if (edge.CenterOfMass - midpoint).Length < 1e-7)
        selection = [SimpleNamespace(Object=obj, SubElementNames=(f"Edge{index}",))]
        moved = edge_target(self.doc, selection).preview(V(0, 0, 3))
        self.assertTrue(moved.isValid() and moved.isClosed())
        self.assertAlmostEqual(moved.BoundBox.ZMax, 28)
        self.assertEqual(sum(not edge.Degenerated and isinstance(edge.Curve, Part.Circle)
                             for edge in moved.Edges), 8)
        self.assertLess(moved.Volume - obj.Shape.Volume, 50 * 40 * 3)

    def test_edge_tilts_a_holed_face_in_both_directions(self):
        obj = self.doc.addObject("Part::Feature", "Perforated")
        obj.Shape = plate()
        self.doc.recompute()
        midpoint = V(30, 10, 6)
        index = next(i for i, edge in enumerate(obj.Shape.Edges, 1)
                     if (edge.valueAt(edge.getParameterByLength(edge.Length / 2)) - midpoint).Length < 1e-7)
        selection = [SimpleNamespace(Object=obj, SubElementNames=(f"Edge{index}",))]
        target = edge_target(self.doc, selection)
        for height in (-2, 2):
            result = target.preview(V(0, 0, height))
            self.assertTrue(result.isValid())
            hole, = [face for face in result.Faces if isinstance(face.Surface, Part.Cylinder)]
            self.assertAlmostEqual(hole.Surface.Radius, 2)
            self.assertAlmostEqual(result.Volume, obj.Shape.Volume + height * (300 - 4 * math.pi * 8 / 30))
            vertices = [vertex.Point for vertex in result.Vertexes]
            for point in (V(0, 0, 6), V(0, 20, 6), V(30, 0, 6 + height), V(30, 20, 6 + height)):
                self.assertTrue(any((vertex - point).Length < 1e-6 for vertex in vertices), point)

    def test_edge_collapse_removes_the_face_and_preserves_a_closed_solid(self):
        obj = self.doc.addObject("Part::Feature", "Collapse")
        midpoint = V(30, 10, 6)
        for with_hole in (False, True):
            obj.Shape = plate() if with_hole else Part.makeBox(30, 20, 6)
            self.doc.recompute()
            index = next(i for i, edge in enumerate(obj.Shape.Edges, 1)
                         if (edge.valueAt(edge.getParameterByLength(edge.Length / 2)) - midpoint).Length < 1e-7)
            selection = [SimpleNamespace(Object=obj, SubElementNames=(f"Edge{index}",))]
            target = edge_target(self.doc, selection)
            for delta in (V(0, 0, -6), V(-30, 0, 0)):
                with self.subTest(with_hole=with_hole, delta=delta):
                    result = target.preview(delta)
                    self.assertTrue(result.isValid() and result.isClosed())
                    self.assertEqual(len(result.Faces), 6 if with_hole else 5)
                    expected = 1800 - (4 * math.pi * 4.4 if with_hole else 0)
                    self.assertAlmostEqual(result.Volume, expected, places=5)
                    vertices = [vertex.Point for vertex in result.Vertexes]
                    for point in (V(0, 0, 6), V(0, 20, 6), V(30, 0, 6) + delta, V(30, 20, 6) + delta):
                        self.assertTrue(any((vertex - point).Length < 1e-6 for vertex in vertices), point)

    def test_hole_snaps_to_reference_on_another_level_in_rotated_opening_plane(self):
        obj = self.part.newObject("Part::Feature", "InclinedPlate")
        obj.Shape = plate()
        obj.Placement = App.Placement(V(2, 1, 0), App.Rotation(V(1, 0, 0), 40))
        self.doc.recompute()
        target = self.pick(obj, cylinder_name(obj))
        frame = self.part.Placement * obj.Placement
        lateral = frame.Rotation.multVec(V(3, 2, 0))
        reference = target.center + lateral + frame.Rotation.multVec(V(0, 0, 4))
        end = target.snap_destination(target.center, reference)
        self.check_position(end, target.center + lateral)
        apply_face_move(self.doc, target, end - target.center)
        self.check_position(self.pick(obj, cylinder_name(obj)).center, end)

    def test_link_edit_uses_instance_and_preserves_definition(self):
        obj = self.doc.addObject("Part::Feature", "Definition")
        obj.Shape = plate()
        link = self.part.newObject("App::Link", "Instance")
        link.LinkedObject = obj
        link.Placement = App.Placement(V(4, 8, 1), App.Rotation(V(0, 0, 1), 20))
        self.doc.recompute()
        target = target_from_hit(self.doc, {"ParentObject": self.part, "Object": obj.Name,
                                 "SubName": link.Name + "." + cylinder_name(link)})
        center = self.pick(obj, cylinder_name(obj)).center
        edited = apply_face_move(self.doc, target, V(2, 0, 0))
        self.assertEqual(edited.getParentGeoFeatureGroup(), self.part)
        self.check_position(center, self.pick(obj, cylinder_name(obj)).center)
        self.check_position(target.center + V(2, 0, 0), self.pick(edited, cylinder_name(edited)).center)

    def test_parametric_result_preserves_layer_group_and_original_dimensions(self):
        import Draft

        obj = self.part.newObject("Part::Box", "Box")
        neighbour = self.part.newObject("Part::Box", "Neighbour")
        layer = Draft.make_layer("Lavorazione")
        layer.Proxy.addObject(layer, obj)
        group = groups.create_group(self.doc, [obj, neighbour])
        self.doc.recompute()
        name = next(f"Face{i}" for i, face in enumerate(obj.Shape.Faces, 1)
                    if abs(face.CenterOfMass.z - obj.Height.Value) < 1e-8)
        target = self.pick(obj, name)
        edited = apply_face_move(self.doc, target, V(0, 0, 2))
        self.assertIn(edited, layer.Group)
        self.assertEqual(group.Members, [edited, neighbour])
        self.assertEqual(edited.Source, obj)
        self.assertEqual(edited.getParentGeoFeatureGroup(), self.part)
        self.assertAlmostEqual(edited.Shape.Volume, obj.Shape.Volume + 2 * obj.Length.Value * obj.Width.Value)
        self.assertFalse(obj.Visibility)
        self.doc.undo()
        self.assertTrue(obj.Visibility)
        self.assertEqual(group.Members, [obj, neighbour])

    def test_reject_stale_face_and_whole_object_without_editing(self):
        obj = self.doc.addObject("Part::Feature", "Plate")
        obj.Shape = plate()
        self.doc.recompute()
        with self.assertRaises(ValueError):
            self.pick(obj)
        target = self.pick(obj, cylinder_name(obj))
        obj.Shape = Part.makeBox(12, 12, 10)
        self.doc.recompute()
        self.doc.clearUndos()
        with self.assertRaisesRegex(ValueError, "cambiata"):
            apply_face_move(self.doc, target, V(2, 0, 0))
        self.assertAlmostEqual(obj.Shape.Volume, 1440)
        self.assertEqual(self.doc.UndoCount, 0)
