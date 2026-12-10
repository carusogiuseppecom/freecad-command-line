"""Placed ACIS entities follow DXF block coordinates and drawing units."""

import unittest
from unittest.mock import patch

import FreeCAD as App
import Part

from cad_command_line.dxf_payload import Block, DxfModel, Entity
from cad_command_line.dxf_solids import _drawing_scale, _model_shapes


class DxfBlockTests(unittest.TestCase):
    def test_nested_insert_array_keeps_layer_scale_and_orientation(self):
        body = Entity("3DSOLID", [(5, "AB"), (8, "0")])
        insert = Entity("INSERT", [
            (2, "inner"), (10, 10), (20, 20), (30, 30), (41, -2),
            (42, 3), (43, 4), (50, 90), (70, 2), (44, 100),
        ])
        # With extrusion normal (0, 1, 0), the outer INSERT local axes
        # map to world -X, +Z, +Y respectively.
        outer = Entity("INSERT", [(2, "outer"), (8, "Gruppo"), (220, 1), (230, 0)])
        model = DxfModel(
            entities=[outer],
            blocks={"INNER": Block((1, 2, 3), [body]),
                    "OUTER": Block((0, 0, 0), [insert])},
            payloads={"AB": b"body"},
        )
        shape = Part.makeBox(1, 2, 3, App.Vector(1, 2, 3))
        with patch("cad_command_line.acis_shape.read_acis_shape", return_value=shape) as decode:
            result = _model_shapes(model, App.Matrix())
        decode.assert_called_once_with(b"body")
        self.assertEqual(len(result), 2)
        for i, (solid, label, layer) in enumerate(result):
            self.assertEqual((label, layer), ("3DSOLID AB", "Gruppo"))
            self.assertAlmostEqual(solid.Volume, 144)
            box = solid.BoundBox
            actual = (box.XMin, box.YMin, box.ZMin, box.XMax, box.YMax, box.ZMax)
            expected = (-10, 30, 18 + 100*i, -4, 42, 20 + 100*i)
            for value, reference in zip(actual, expected):
                self.assertAlmostEqual(value, reference, places=5)

    def test_drawing_and_user_scale_match_2d(self):
        model = DxfModel(units=1, measurement=1)
        self.assertEqual(_drawing_scale(model, 2), 50.8)
        model.units, model.measurement = None, 0
        self.assertEqual(_drawing_scale(model, 1), 25.4)


if __name__ == "__main__":
    unittest.main()
