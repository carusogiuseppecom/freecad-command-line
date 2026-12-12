import math
import unittest

import FreeCAD as App
import Part

from cad_command_line.face_geometry import delete_faces, move_faces


V = App.Vector


def face_names(shape, predicate):
    return [f"Face{i}" for i, face in enumerate(shape.Faces, 1) if predicate(face)]


def inside(shape, x, y, z):
    return shape.isInside(V(x, y, z), 1e-7, False)


class FaceGeometryTests(unittest.TestCase):
    def setUp(self):
        self.plate = Part.makeBox(30, 20, 6)
        self.hole = Part.makeCylinder(2, 6, V(8, 8, 0))
        self.slot = Part.makeBox(6, 4, 6, V(5, 6, 0))

    def test_move_through_hole_with_overlapping_old_and_new_positions(self):
        solid = self.plate.cut(self.hole).Solids[0]
        faces = face_names(solid, lambda f: isinstance(f.Surface, Part.Cylinder))
        result = move_faces(solid, faces, V(2, 0, 0))
        self.assertAlmostEqual(result.Volume, solid.Volume)
        self.assertTrue(inside(result, 7, 8, 3))
        self.assertFalse(inside(solid, 7, 8, 3))
        self.assertFalse(inside(result, 11, 8, 3))
        cylinder, = [f for f in result.Faces if isinstance(f.Surface, Part.Cylinder)]
        self.assertAlmostEqual(cylinder.Surface.Radius, 2)
        self.assertAlmostEqual(cylinder.Area, 24 * math.pi)
        self.assertAlmostEqual(cylinder.CenterOfMass.z, 3)

    def test_blind_hole_keeps_floor_and_depth_on_located_solid(self):
        solid = self.plate.cut(Part.makeCylinder(2, 3, V(8, 8, 3))).Solids[0]
        frame = App.Placement(V(-30, 10, 4), App.Rotation(V(0, 1, 0), 90))
        solid.Placement = frame
        faces = face_names(solid, lambda f: isinstance(f.Surface, Part.Cylinder))
        result = move_faces(solid, faces, frame.Rotation.multVec(V(5, 0, 0)))
        self.assertTrue(result.isValid())
        self.assertAlmostEqual(result.Volume, solid.Volume)
        for point, expected in [(V(8, 8, 5), True), (V(13, 8, 5), False), (V(13, 8, 2), True)]:
            self.assertEqual(result.isInside(frame.multVec(point), 1e-7, False), expected)

    def test_slot_end_wall_and_exterior_face_can_be_offset_in_both_directions(self):
        solid = self.plate.cut(self.slot).Solids[0]
        wall, = face_names(solid, lambda f: abs(f.CenterOfMass.x - 11) < 1e-8)
        for dx in (2, -2):
            moved = move_faces(solid, [wall], V(dx, 0, 0))
            self.assertAlmostEqual(moved.Volume, solid.Volume - 24 * dx)
            self.assertAlmostEqual(moved.BoundBox.XLength, 30)
            self.assertFalse(inside(moved, 11 + dx - 0.1, 8, 3))
            self.assertTrue(inside(moved, 11 + dx + 0.1, 8, 3))
        end, = face_names(solid, lambda f: abs(f.CenterOfMass.z - 6) < 1e-8)
        thicker = move_faces(solid, [end], V(0, 0, 2))
        self.assertAlmostEqual(thicker.BoundBox.ZMax, 8)
        self.assertFalse(inside(thicker, 7, 8, 7))

    def test_translate_full_slot_and_move_tangentially_from_one_wall(self):
        solid = self.plate.cut(self.slot).Solids[0]
        walls = face_names(solid, lambda f: min(abs(f.Area - a) for a in (24, 36)) < 1e-7)
        self.assertEqual(len(walls), 4)
        end, = face_names(solid, lambda f: abs(f.CenterOfMass.x - 11) < 1e-8)
        for selected in ([end], walls):
            moved = move_faces(solid, selected, V(0, 5, 0))
            self.assertAlmostEqual(moved.Volume, solid.Volume)
            self.assertTrue(inside(moved, 7, 8, 3))
            self.assertFalse(inside(moved, 7, 13, 3))

    def test_reject_breakout_intersection_axial_and_vanishing_wall(self):
        adjacent = Part.makeCylinder(2, 6, V(15, 8, 0))
        shape = self.plate.cut([self.hole, adjacent]).Solids[0]
        wall, = face_names(shape, lambda f: isinstance(f.Surface, Part.Cylinder)
                           and f.CenterOfMass.x < 9)
        for delta in (V(-8, 0, 0), V(7, 0, 0), V(0, 0, 1)):
            with self.assertRaises(ValueError):
                move_faces(shape, [wall], delta)
        slot = self.plate.cut(self.slot).Solids[0]
        end, = face_names(slot, lambda f: abs(f.CenterOfMass.x - 11) < 1e-8)
        with self.assertRaises(ValueError):
            move_faces(slot, [end], V(-7, 0, 0))

    def test_compound_preserves_second_solid(self):
        left = self.plate.cut(self.hole).Solids[0]
        right = Part.makeBox(2, 3, 4, V(40, 0, 0))
        compound = Part.makeCompound([left, right])
        face = face_names(compound, lambda f: isinstance(f.Surface, Part.Cylinder))
        moved = move_faces(compound, face, V(5, 0, 0))
        self.assertEqual(len(moved.Solids), 2)
        self.assertTrue(any(s.isSame(right) for s in moved.Solids))
        self.assertAlmostEqual(moved.Volume, compound.Volume)
        with self.assertRaises(ValueError):
            move_faces(compound, [face[0], f"Face{len(compound.Faces)}"], V(1, 0, 0))

    def test_delete_blind_and_through_holes_preserves_unselected_hole(self):
        blind = Part.makeCylinder(2, 4, V(15, 8, 2))
        remaining = Part.makeCylinder(2, 6, V(22, 8, 0))
        original = self.plate.cut([self.hole, blind, remaining]).Solids[0]
        remove = face_names(original, lambda f: isinstance(f.Surface, Part.Cylinder) and f.CenterOfMass.x < 20)
        result = delete_faces(original, remove)
        self.assertTrue(result.isValid() and result.isClosed())
        self.assertAlmostEqual(result.Volume, self.plate.Volume - remaining.Volume)
        self.assertTrue(inside(result, 8, 8, 4) and inside(result, 15, 8, 4))
        self.assertFalse(inside(result, 22, 8, 4))

    def test_delete_open_face_and_reject_an_unhealable_solid_face(self):
        shell = Part.makeShell(self.plate.Faces[:3])
        result = delete_faces(shell, ["Face1"])
        self.assertTrue(result.isValid())
        self.assertEqual(len(result.Faces), 2)
        with self.assertRaises(ValueError):
            delete_faces(self.plate, ["Face1"])
