import tempfile
import unittest
from pathlib import Path

import FreeCAD as App
import Part

from cad_command_line.export_cad_bridge import _write_step


class CadBridgeStepTest(unittest.TestCase):
    def test_single_rotated_solid_keeps_its_world_position(self):
        source = Part.makeBox(11, 6, 8)
        source.Placement = App.Placement(App.Vector(-46, 35, 38), App.Rotation(App.Vector(2, 1, -1), 33))
        center = source.CenterOfMass
        with tempfile.TemporaryDirectory() as folder:
            step = Path(folder) / "geometry.stp"
            _write_step([(source, "FC_A")], step)
            solid, = Part.read(str(step)).Solids
        self.assertAlmostEqual(solid.Volume, source.Volume, places=7)
        self.assertLess((solid.CenterOfMass - center).Length, 1e-8)
        self.assertLess((source.CenterOfMass - center).Length, 1e-8)

    def test_coincident_instances_keep_separate_step_product_names(self):
        source = Part.makeSphere(3)
        with tempfile.TemporaryDirectory() as folder:
            step = Path(folder) / "geometry.stp"
            names = _write_step([(source, "FC_A"), (source, "FC_B")], step)
            content = step.read_text(encoding="ascii")
        for name in names:
            self.assertIn(f"PRODUCT('{name}'", content)
