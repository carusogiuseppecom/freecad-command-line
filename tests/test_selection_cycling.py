import unittest
from unittest.mock import Mock, patch

import FreeCAD as App
from PySide import QtCore

from cad_command_line import selection_cycling as cycling
from cad_command_line.selection_filter import AltClickSelection


class CyclingTests(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("TestCycling")
        self.addCleanup(App.closeDocument, self.doc.Name)
        self.box = self.doc.addObject("Part::Box", "Box")
        self.box.Label = "Piastra"
        self.other = self.doc.addObject("Part::Box", "Other")
        self.doc.recompute()
        self.view = Mock()

    def hit(self, obj, component, **extra):
        return dict(Object=obj.Name, Component=component, x=1., y=2., z=3., **extra)

    def picks(self, kind=""):
        return cycling.candidates(self.view, self.doc, (25, 30), kind)

    def test_faces_stay_separate_but_repeated_intersections_and_whole_objects_collapse(self):
        hits = [self.hit(self.box, "Face4"), self.hit(self.box, "Edge1"),
                self.hit(self.box, "Face4"), self.hit(self.other, "Face1"), self.hit(self.box, "Face3")]
        self.view.getObjectsInfo.return_value = hits
        self.assertEqual([(i.root.Name, i.path) for i in self.picks()], [("Box",""), ("Other","")])
        choices = self.picks("Face")
        self.assertEqual([(i.root.Name, i.path) for i in choices],
                         [("Box","Face4"), ("Other","Face1"), ("Box","Face3")])
        self.assertIs(choices[0].hit, hits[0])
        self.assertEqual(choices[0].label, "Piastra · Faccia 4")
        self.assertEqual([i.path for i in self.picks("Edge")], ["Edge1"])
        self.assertEqual(self.picks("Vertex"), [])

    def test_visible_instance_is_eligible_even_if_its_definition_is_hidden(self):
        a = self.doc.addObject("App::Link", "LinkA")
        b = self.doc.addObject("App::Link", "LinkB")
        a.LinkedObject = b.LinkedObject = self.box
        self.box.Visibility = False
        self.doc.recompute()
        self.view.getObjectsInfo.return_value = [self.hit(self.box, "Face2"),
            self.hit(self.box, "Face2", ParentObject=a, SubName="Face2"),
            self.hit(self.box, "Face2", ParentObject=b, SubName="Face2")]
        self.assertEqual([i.owner for i in self.picks("Face")], [a, b])
        b.Visibility = False
        self.assertEqual([i.root for i in self.picks()], [a])

    def test_nested_body_for_whole_pick_and_exact_path_for_face(self):
        parent = self.doc.addObject("App::Part","Assembly")
        body = parent.newObject("PartDesign::Body","Body")
        tip = body.newObject("PartDesign::Feature","Tip")
        tip.Shape = self.box.Shape
        self.doc.recompute()
        path = f"{body.Name}.{tip.Name}.Face1"
        self.view.getObjectsInfo.return_value = [self.hit(tip, "Face1", ParentObject=parent, SubName=path)]
        whole, = self.picks()
        sub, = self.picks("Face")
        self.assertEqual((whole.root, whole.path), (body, ""))
        self.assertEqual((sub.root, sub.path), (parent, path))
        parent.Visibility = False
        self.assertEqual(self.picks("Face"), [])

    def test_same_face_number_on_two_children_of_one_link(self):
        assembly = self.doc.addObject("App::Part", "Source")
        assembly.addObject(self.box)
        assembly.addObject(self.other)
        instance = self.doc.addObject("App::Link", "Instance")
        instance.LinkedObject = assembly
        self.doc.recompute()
        self.view.getObjectsInfo.return_value = [
            self.hit(obj, "Face2", ParentObject=instance, SubName=f"{obj.Name}.Face2")
            for obj in (self.box, self.other, self.box)]
        self.assertEqual([(i.root, i.path) for i in self.picks("Face")],
                         [(instance, "Box.Face2"), (instance, "Other.Face2")])
        self.assertEqual([i.root for i in self.picks()], [instance])

    def test_modes_reject_unsupported_values_and_default_to_list(self):
        settings = Mock()
        data = {}
        settings.SetInt.side_effect = data.__setitem__
        settings.GetInt.side_effect = data.get
        with patch.object(cycling, "_SETTINGS", settings):
            self.assertEqual(cycling.mode(), 2)
            self.assertEqual(cycling.set_mode("0"), 0)
            self.assertEqual(cycling.mode(), 0)
            with self.assertRaises(ValueError):
                cycling.set_mode("1")
            self.assertEqual(cycling.mode(), 0)
            self.assertEqual(cycling.set_mode("2"), 2)

    def test_face_move_and_alt_click_use_direct_picking(self):
        picker, event = Mock(), Mock()
        picker.panel.selection_filter.currentData.return_value = "Face"
        picker.idle_selection.return_value = False
        picker.panel.selection.mode = "MOVE"
        event.modifiers.return_value = QtCore.Qt.KeyboardModifier.NoModifier
        with patch.object(cycling, "mode", return_value=2), patch.object(cycling, "candidates") as candidates:
            self.assertIsNone(AltClickSelection.ambiguous_pick(picker, self.view, Mock(), event))
            picker.panel.selection = None
            picker.idle_selection.return_value = True
            event.modifiers.return_value = QtCore.Qt.KeyboardModifier.AltModifier
            self.assertIsNone(AltClickSelection.ambiguous_pick(picker, self.view, Mock(), event))
            candidates.assert_not_called()
