"""Reconstruct two ACIS boundary cases from synthetic AutoCAD primitives."""

import math
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import FreeCAD as App
import Part

from cad_command_line.acis_shape import _lump_solid, _shell_solid, read_acis_shape


FIXTURES = Path(__file__).parent / "fixtures"


class AcisShapeTests(unittest.TestCase):
    def test_vertex_loop_at_cone_apex_and_translated_body(self):
        cone = read_acis_shape((FIXTURES / "cone.sat").read_text(encoding="ascii"))
        self.assertEqual(cone.ShapeType, "Solid")
        self.assertTrue(cone.isValid())
        self.assertEqual(len(cone.Faces), 2)
        self.assertAlmostEqual(cone.Volume, math.pi * 25 * 8 / 3)
        self.assertAlmostEqual(cone.CenterOfMass.x, 50)
        self.assertAlmostEqual(cone.CenterOfMass.z, 2)

    def test_enclosed_shell_remains_a_void(self):
        box = read_acis_shape((FIXTURES / "hollow_box.sat").read_text(encoding="ascii"))
        self.assertTrue(box.isValid())
        self.assertEqual(len(box.Solids), 1)
        self.assertEqual(len(box.Shells), 2)
        self.assertAlmostEqual(box.Volume, 10**3 - 6**3)

    def test_acis_uniform_scale_precedes_world_translation(self):
        source = (FIXTURES / "cone.sat").read_text(encoding="ascii")
        scaled = source.replace("50 0 4 1 no_rotate", "50 0 4 2 no_rotate")
        cone = read_acis_shape(scaled)
        self.assertAlmostEqual(cone.Volume, math.pi * 100 * 16 / 3)
        self.assertAlmostEqual(cone.CenterOfMass.x, 50)
        self.assertAlmostEqual(cone.CenterOfMass.z, 0)

    def test_closed_valid_step_shell_may_contain_a_split_face(self):
        shell = Mock()
        converted = Part.makeBox(1, 2, 3).OuterShell
        with patch("cad_command_line.acis_shape.Acis2Step.export_shell", return_value="shell.step"), \
                patch("cad_command_line.acis_shape.Part.read", return_value=converted):
            shell.getFaces.return_value = [Mock()] * 5
            self.assertAlmostEqual(_shell_solid(None, shell, Path(".")).Volume, 6)
            shell.getFaces.return_value = [Mock()] * 7
            with self.assertRaisesRegex(ValueError, "completo"):
                _shell_solid(None, shell, Path("."))

    def test_disconnected_external_shell_cannot_be_subtracted_as_a_cavity(self):
        body = Part.makeBox(4, 4, 4)
        outside = Part.makeBox(1, 1, 1, App.Vector(10, 0, 0))
        lump = Mock()
        lump.getShells.return_value = [Mock(), Mock()]
        with patch("cad_command_line.acis_shape._shell_solid", side_effect=[body, outside]):
            with self.assertRaisesRegex(ValueError, "solido valido"):
                _lump_solid(lump, Path("."))
