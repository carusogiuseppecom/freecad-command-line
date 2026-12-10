"""A failed mixed import must leave the destination intact, a successful one is one undo."""

from pathlib import Path
import unittest
from unittest.mock import patch

import FreeCAD as App
import Part

from cad_command_line import dwg_reader


class DrawingInsertTest(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("DwgInsertTest")
        self.doc.UndoMode = 1
        self.original = self.doc.addObject("Part::Box", "Previous")
        self.doc.recompute()
        self.doc.clearUndos()
        self.addCleanup(App.closeDocument, self.doc.Name)

    @staticmethod
    def load_profile(path, stage):
        # FreeCAD 26.3's native DXF post-processor manages its own transaction.
        stage.openTransaction("DXF Post-processing")
        profile = stage.addObject("Part::Feature", "Profile")
        profile.Shape = Part.makeLine(App.Vector(), App.Vector(10, 0, 0))
        stage.commitTransaction()
        return stage, {}, 0, 0

    def insert(self):
        path = Path("drawing.dxf")
        with patch.object(dwg_reader, "_load_dxf", self.load_profile):
            return dwg_reader.finish_drawing(path, path, True, self.doc.Name)

    def test_combined_undo(self):
        shapes = [(Part.makeBox(1, 2, 3), "My solid", "Parts")]
        with patch.object(dwg_reader, "read_bodies", return_value=shapes):
            doc, count = self.insert()
        self.assertEqual((doc, count), (self.doc, 1))
        self.assertEqual(len(doc.Objects), 3)
        self.assertEqual(doc.UndoCount, 1)
        doc.undo()
        self.assertEqual(doc.Objects, [self.original])
        doc.redo()
        solids = [o for o in doc.Objects if o.Name.startswith("DwgGeometry")]
        self.assertEqual(len(solids), 1)
        self.assertAlmostEqual(solids[0].Shape.Volume, 6)

    def test_failed_body_keeps_document_and_undo(self):
        before = list(App.listDocuments())
        with patch.object(dwg_reader, "read_bodies", side_effect=ValueError("Invalid ACIS")):
            with self.assertRaisesRegex(ValueError, "Invalid ACIS"):
                self.insert()
        self.assertEqual(list(App.listDocuments()), before)
        self.assertEqual(App.ActiveDocument, self.doc)
        self.assertEqual(self.doc.Objects, [self.original])
        self.assertEqual(self.doc.UndoCount, 0)
