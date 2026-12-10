import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import FreeCAD as App
import Part

from cad_command_line.acis_shape import read_acis_shape
from cad_command_line.dxf_export import _acis_tags, export, export_document
from cad_command_line.dxf_payload import read_model


class ExportDrawingTests(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("DxfExportTest")
        self.addCleanup(App.closeDocument, self.doc.Name)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "disegno di prova.dxf"
        self.box = self.doc.addObject("Part::Box", "Box")
        self.line = self.doc.addObject("Part::Feature", "Linea")
        self.line.Shape = Part.makeLine(App.Vector(), App.Vector(1, 2, 0))

    def test_selection_replaces_file_with_current_edited_geometry(self):
        self.assertEqual(export_document(self.doc, self.path), {"LINE": 1, "3DSOLID": 1})
        self.box.Length = 27
        self.box.Width = 4
        self.box.Height = 6
        self.box.Placement.Base = App.Vector(4, 5, 6)
        self.assertEqual(export([self.box], self.path), {"3DSOLID": 1})
        model = read_model(self.path)
        self.assertEqual(model.units, 4)
        shape = read_acis_shape(model.payload(model.entities[0]))
        self.assertAlmostEqual(shape.Volume, 27 * 4 * 6)
        self.assertAlmostEqual(shape.CenterOfMass.z, 9)

    def test_error_during_serialization_preserves_destination(self):
        self.path.write_bytes(b"precedente")
        with patch("cad_command_line.dxf_export._drawing_records",
                   return_value=[[(0, "SECTION")], [(8, "layer\nnon valido")]]):
            with self.assertRaisesRegex(ValueError, "DXF non valido"):
                export([self.line], self.path)
        self.assertEqual(self.path.read_bytes(), b"precedente")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_long_sat_records_use_autocad_continuation_order(self):
        body = "A" * 300  # 600 bytes after encoding.
        parts = [(tag, len(value)) for tag, value in _acis_tags("3DSOLID", body) if tag in (1, 3)]
        self.assertEqual(parts, [(3, 255), (3, 255), (1, 90)])

    def test_no_geometry_does_not_replace_destination(self):
        self.path.write_bytes(b"precedente")
        with self.assertRaisesRegex(ValueError, "Nessuna geometria"):
            export_document(self.doc, self.path, [])
        self.assertEqual(self.path.read_bytes(), b"precedente")
