"""Selection metadata must survive file I/O and undo without changing CAD objects."""

import os
import tempfile
import unittest

import FreeCAD as App
import Part

from cad_command_line.groups import create_group, expand, groups_for, is_group, ungroup


class SelectionGroupTest(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("TestCadLineGroups")
        self.doc.UndoMode = 1
        self.addCleanup(lambda: App.closeDocument(self.doc.Name))

    def box(self, name):
        return self.doc.addObject("Part::Box", name)

    def test_creation_undo_redo_and_removing_empty_group(self):
        doc = self.doc
        a, b = self.box("A"), self.box("B")
        doc.clearUndos()
        group = create_group(doc, [a, b])
        name = group.Name
        doc.undo()
        self.assertIsNone(doc.getObject(name))
        self.assertFalse(is_group(group))
        self.assertEqual(expand([a]), [a])
        doc.redo()
        restored = doc.getObject(name)
        self.assertTrue(is_group(restored))
        self.assertEqual(groups_for(b), [restored])
        doc.openTransaction("Elimina membri")
        doc.removeObject(a.Name)
        doc.removeObject(b.Name)
        doc.commitTransaction()
        self.assertEqual(expand([restored]), [])
        self.assertEqual(ungroup(doc, [restored]), [])
        self.assertIsNone(doc.getObject(name))

    def test_merge_and_dissolve_are_single_undo_steps(self):
        doc = self.doc
        a, b, c, d, loose = [self.box(name) for name in "ABCDX"]
        first = create_group(doc, [a, b, a])
        first.Label = "Pannelli"
        second = create_group(doc, [c, d])
        second_name = second.Name
        doc.clearUndos()
        self.assertEqual(create_group(doc, [first, b]), first)
        self.assertEqual(doc.UndoCount, 0)
        self.assertEqual(create_group(doc, [b, loose, second]), first)
        self.assertEqual(first.Label, "Pannelli")
        self.assertEqual(first.Members, [a, b, c, d, loose])
        self.assertIsNone(doc.getObject(second_name))
        self.assertEqual(expand([loose, b, a]), first.Members)
        self.assertEqual(doc.UndoCount, 1)

        doc.undo()
        self.assertEqual(first.Members, [a, b])
        self.assertEqual(groups_for(d), [doc.getObject(second_name)])
        self.assertEqual(expand([d, a, b, loose]), [c, d, a, b, loose])
        doc.redo()
        self.assertEqual(groups_for(c), [first])

        first_name = first.Name
        self.assertEqual(ungroup(doc, [d]), [a, b, c, d, loose])
        self.assertEqual(groups_for(a), [])
        self.assertEqual(doc.UndoCount, 2)
        doc.undo()
        self.assertEqual(groups_for(c), [doc.getObject(first_name)])
        doc.redo()
        self.assertEqual(expand([a, b, a]), [a, b])
        self.assertEqual(doc.Objects, [a, b, c, d, loose])

    def test_member_deletion_and_name_reuse(self):
        doc = self.doc
        a, b = self.box("A"), self.box("B")
        group = create_group(doc, [a, b])
        doc.openTransaction("Elimina membro")
        doc.removeObject("A")
        doc.commitTransaction()
        self.assertEqual(group.Members, [b])
        self.assertFalse(is_group(a))
        self.assertEqual(groups_for(a), [])
        self.assertEqual(expand([a, b]), [b])
        doc.undo()
        self.assertEqual(group.Members, [doc.getObject("A"), b])
        doc.redo()
        replacement = self.box("A")
        self.assertEqual(groups_for(replacement), [])
        self.assertEqual(ungroup(doc, [group]), [b])

    def test_nested_members_and_link_instances_survive_reload(self):
        doc = self.doc
        container = doc.addObject("App::Part", "Assembly")
        container.Placement.Base = App.Vector(100, 10, 0)
        nested = container.newObject("Part::Box", "Nested")
        body = container.newObject("PartDesign::Body", "Body")
        feature = body.newObject("PartDesign::Feature", "TipFeature")
        feature.Shape = Part.makeBox(1, 3, 5)
        link = doc.addObject("App::Link", "Instance")
        link.LinkedObject = nested
        link.Placement.Base = App.Vector(20, 50, 80)
        nested.Visibility = False
        doc.recompute()
        original = (list(container.Group), list(body.Group), body.Tip, nested.Visibility,
                    link.LinkedObject, link.Placement, list(nested.InList))
        group = create_group(doc, [body, link, nested, feature])
        group_name = group.Name
        self.assertEqual(group.OutList, [])
        self.assertEqual(original, (container.Group, body.Group, body.Tip, nested.Visibility,
                                    link.LinkedObject, link.Placement, nested.InList))
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "Gruppi.FCStd")
            doc.saveAs(path)
            App.closeDocument(doc.Name)
            self.doc = doc = App.openDocument(path)
            group = doc.getObject(group_name)
            members = [doc.getObject(name) for name in ("Body", "Instance", "Nested", "TipFeature")]
            self.assertTrue(is_group(group))
            self.assertEqual(group.Members, members)
            self.assertEqual(expand([members[1], members[2]]), members)
            self.assertEqual(ungroup(doc, [members[1]]), members)
            self.assertEqual(members[0].Tip, members[-1])
            self.assertEqual(members[1].LinkedObject, members[2])
            self.assertEqual(members[1].Placement, original[-2])
            self.assertEqual(members[2].getParentGeoFeatureGroup(), doc.getObject("Assembly"))
            self.assertFalse(members[2].Visibility)

    def test_unrelated_records_and_failed_requests(self):
        doc = self.doc
        a = self.box("A")
        fake = doc.addObject("App::FeaturePython", "CadLineGroup")
        fake.Label = "Gruppo di selezione"
        fake.addProperty("App::PropertyLinkListHidden", "Members")
        fake.Members = [a]
        self.assertFalse(is_group(fake))
        other = App.newDocument("OtherCadLineGroups")
        self.addCleanup(App.closeDocument, other.Name)
        foreign = other.addObject("Part::Box", "Foreign")
        doc.clearUndos()
        for request in ([a, a], [a, foreign]):
            with self.assertRaises(ValueError):
                create_group(doc, request)
        with self.assertRaises(ValueError):
            ungroup(doc, [a])
        self.assertEqual(doc.UndoCount, 0)
        self.assertEqual(doc.Objects, [a, fake])
