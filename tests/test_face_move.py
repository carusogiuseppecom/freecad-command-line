import unittest
from types import SimpleNamespace

import FreeCAD as App
import Part

from cad_command_line import groups
from cad_command_line.face_move import apply_face_move, face_targets, target_from_hit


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
