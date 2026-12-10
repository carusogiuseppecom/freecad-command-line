import unittest
from collections import OrderedDict
from unittest.mock import Mock, patch

import FreeCAD as App
import Part

from cad_command_line.face_move import FaceTarget
from cad_command_line.move_snaps import MoveSnaps


V = App.Vector


class FaceMoveSnapTests(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("FaceSnapTest")
        self.addCleanup(App.closeDocument, self.doc.Name)
        assembly = self.doc.addObject("App::Part", "Assembly")
        assembly.Placement = App.Placement(V(100, 40, 0), App.Rotation(V(0, 0, 1), 90))
        self.plate = assembly.newObject("Part::Feature", "Plate")
        self.plate.Shape = Part.makeBox(30, 20, 6).cut(Part.makeCylinder(2, 6, V(8, 8, 0))).Solids[0]
        self.doc.recompute()
        barrel = next(f"Face{i}" for i, face in enumerate(self.plate.Shape.Faces, 1)
                      if isinstance(face.Surface, Part.Cylinder))
        self.target = FaceTarget(self.plate, [barrel])
        self.world = assembly.Placement.multVec
        # A tilted orthographic projection separates the two rim centres.
        self.view = Mock()
        self.view.getPointOnScreen.side_effect = lambda p: (round(32*p.x + 12*p.z), round(32*p.y))
        self.view.getViewDirection.return_value = V(0.35, 0, -0.94)
        self.view.getObjectsInfo.return_value = []
        self.view.getObjectInfo.return_value = None
        self.snaps = MoveSnaps.__new__(MoveSnaps)
        self.snaps.document, self.snaps.view = self.doc, self.view
        self.snaps.face_target, self.snaps.face_grips = self.target, None
        self.snaps.names = {self.plate.Name}
        self.snaps.cache, self.snaps.indexes = OrderedDict(), OrderedDict()
        self.snaps.markers, self.snaps.camera_key = Mock(), "camera"
        self.snaps._near_objects = Mock(return_value=[self.plate])

    def resolve(self, point, base, modes, through=True):
        with patch("cad_command_line.move_snaps._enabled_modes", return_value=modes), \
                patch("cad_command_line.move_snaps.params.get_param", return_value=8), \
                patch("cad_command_line.move_snaps.is_xray", return_value=through):
            return self.snaps.resolve(self.view.getPointOnScreen(point), base)

    def test_base_grips_only_on_selected_barrel_with_nested_world_coordinates(self):
        for z in (0, 3, 6):
            point = self.world(V(8, 8, z))
            self.assertLess((self.resolve(point, None, {"Center"}) - point).Length, 1e-7)
            self.assertEqual(self.snaps.winner_kind, "Center")
            hit = self.snaps.winner_hit
            self.assertEqual(hit["ParentObject"].Name, "Assembly")
            self.assertTrue(hit["SubName"].startswith("Plate."))
        corner = self.world(V(0, 0, 0))
        self.assertIsNone(self.resolve(corner, None, {"Endpoint"}))
        self.assertIsNone(self.snaps.winner_kind)
        self.assertTrue(self.snaps.accepts_hit({"Object": "Plate", "Component": self.target.names[0]}, True))
        self.assertFalse(self.snaps.accepts_hit({"Object": "Plate", "Component": "Face1"}, True))

    def test_destination_snaps_to_midpoint_on_stationary_plate_or_other_part(self):
        base = self.target.center
        middle = self.world(V(30, 10, 6))
        self.assertIsNone(self.resolve(middle, None, {"Midpoint"}))
        for through in (True, False):
            self.assertLess((self.resolve(middle, base, {"Midpoint"}, through) - middle).Length, 1e-7)
            self.assertEqual(self.snaps.winner_kind, "Midpoint")
            self.assertEqual(self.snaps.winner_hit["Object"], self.plate.Name)
        self.assertIsNone(self.resolve(middle, base, {"Endpoint"}))
        other = self.doc.addObject("Part::Feature", "Guide")
        point = V(1, 2, 4)
        other.Shape = Part.makeLine(point, V(4, 9, 8))
        self.snaps._near_objects.return_value = [self.plate, other]
        self.assertLess((self.resolve(point, base, {"Endpoint"}) - point).Length, 1e-7)
        self.assertEqual(self.snaps.winner_hit["Object"], other.Name)
        self.assertIsNone(self.resolve(point, base, set()))

    def test_shaded_destination_rejects_occluded_grip_but_xray_accepts_it(self):
        point = self.world(V(30, 10, 6))
        with patch("cad_command_line.move_snaps.visible_at", side_effect=lambda view, p, through: through):
            self.assertIsNone(self.resolve(point, self.target.center, {"Midpoint"}, through=False))
            self.assertLess((self.resolve(point, self.target.center, {"Midpoint"}) - point).Length, 1e-7)
