"""Verify exported boundaries with a separate SAT -> STEP -> OCC reader."""

import unittest

import FreeCAD as App
import Part

from cad_command_line.acis_shape import read_acis_shape
from cad_command_line.export_acis import UnsupportedSolid, sat_for_region, sat_for_solid


class ExportAcisTests(unittest.TestCase):
    def assert_solid_round_trip(self, solid):
        solid.Placement = App.Placement(App.Vector(13, 25, -40),
                                        App.Rotation(App.Vector(5, 2, 1), 36))
        recovered = read_acis_shape(sat_for_solid(solid))
        self.assertTrue(recovered.isValid())
        self.assertEqual(len(recovered.Solids), 1)
        self.assertEqual(len(recovered.Shells), len(solid.Shells))
        self.assertAlmostEqual(solid.Volume, recovered.Volume, places=6)
        self.assertLess((solid.CenterOfMass - recovered.CenterOfMass).Length, 1e-7)
        self.assertAlmostEqual(solid.Area, recovered.Area, places=6)

    def test_curved_solids_and_trimmed_surfaces(self):
        box = Part.makeBox(11, 14, 9)
        bore = Part.makeCylinder(3, 12, App.Vector(4, 4, -1))
        solids = (box, bore, Part.makeCone(0, 4, 9), Part.makeCone(4, 0, 9),
                  Part.makeSphere(3), Part.makeTorus(9, 2), box.cut(bore).Solids[0],
                  box.makeFillet(1, [box.Edges[0]]).Solids[0],
                  Part.makeSphere(3, App.Vector(), App.Vector(0, 0, 1), 10, 60, 180))
        for i, solid in enumerate(solids):
            with self.subTest(case=i):
                self.assert_solid_round_trip(solid)

    def test_enclosed_void(self):
        block = Part.makeBox(11, 14, 9)
        void = Part.makeSphere(2, App.Vector(4, 4, 4))
        self.assert_solid_round_trip(block.cut(void).Solids[0])

    def test_partial_torus_in_mirrored_frame_keeps_trimmed_side(self):
        axial = App.Vector(0, 0, 1)
        section = Part.makeTorus(9, 2, App.Vector(), axial, 10, 60, 130)
        mirrored = section.mirror(App.Vector(), axial)
        self.assert_solid_round_trip(mirrored)

    def test_annular_region_has_two_exact_circular_boundaries(self):
        outer = Part.Wire(Part.makeCircle(5))
        inner = Part.Wire(Part.makeCircle(3)).reversed()
        sat = sat_for_region(Part.Face([outer, inner]))
        self.assertIn("double out", sat)
        self.assertEqual(sat.count("\nloop "), 2)
        self.assertEqual(sat.count("\nellipse-curve "), 2)

    def test_linear_spline_from_import_has_metric_edge_parameters(self):
        points = [App.Vector(0, 0, 0), App.Vector(30, 0, 0),
                  App.Vector(0, 10, 0)]
        spline = Part.BSplineCurve()
        spline.buildFromPolesMultsKnots(points[:2], [2, 2], [0, 1], False, 1)
        wire = Part.Wire([spline.toShape(), Part.makeLine(points[1], points[2]),
                          Part.makeLine(points[2], points[0])])
        sat = sat_for_region(Part.Face(wire))
        self.assertEqual(sat.count("\nstraight-curve "), 3)
        self.assertRegex(sat, r"(?m)^edge .+ 30 \$\d+ \$\d+ forward")

    def test_unsupported_geometry_reports_failure(self):
        with self.assertRaises(UnsupportedSolid):
            sat_for_solid(Part.makeCylinder(2, 3).toNurbs().Solids[0])
        with self.assertRaises(UnsupportedSolid):
            sat_for_region(Part.makeSphere(3).Faces[0])
