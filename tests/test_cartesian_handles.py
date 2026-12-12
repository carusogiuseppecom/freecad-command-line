import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import FreeCAD as App
from PySide import QtCore, QtGui

from cad_command_line.cartesian import AxisGizmo, CartesianTools, _handle_ink


P = QtCore.QPointF
Y = App.Vector(0, 1, 0)
Z = App.Vector(0, 0, 1)


def region(axis, unit, reach, letter):
    ink = _handle_ink(P(100, 100), unit, reach, letter)
    padding = QtGui.QPainterPathStroker()
    padding.setWidth(8)
    return axis, ink, padding.createStroke(ink)


class HandleTests(unittest.TestCase):
    def test_arrow_shaft_head_and_letter_accept_click_but_guide_does_not(self):
        direction = P(-0.6, -0.8)
        center = P(100, 100)
        reach = 53
        label = center + direction * (reach + 10)
        letter = QtCore.QRectF(label.x() - 4, label.y() - 6, 9, 12)
        gizmo = SimpleNamespace(center=center, hit_regions=[region(Y, direction, reach, letter)])
        wing = P(-direction.y(), direction.x()) * 4.8
        for point in (center + direction * 5, center + direction * 24,
                      center + direction * (reach - 12) + wing, center + direction * reach,
                      letter.topLeft(), letter.bottomRight()):
            self.assertEqual(AxisGizmo.pick(gizmo, point), Y)
        for point in (center - direction * 35, center + direction * 90,
                      center + direction * 25 + wing * 3):
            self.assertIsNone(AxisGizmo.pick(gizmo, point))

    def test_end_on_origin_and_overlap_precedence(self):
        letter = QtCore.QRectF(110, 82, 8, 12)
        end_on = region(Z, None, 35, letter)
        shaft = region(Y, P(-1, 0), 52, QtCore.QRectF(32, 96, 7, 9))
        gizmo = SimpleNamespace(center=P(100, 100), hit_regions=[shaft, end_on])
        self.assertTrue(AxisGizmo.hits_origin(gizmo, P(100, 100)))
        self.assertFalse(AxisGizmo.hits_origin(gizmo, P(105, 100)))
        self.assertEqual(AxisGizmo.pick(gizmo, P(100, 100)), Z)
        self.assertIsNone(AxisGizmo.pick(gizmo, P(99, 100), preserve_origin=True))
        self.assertEqual(AxisGizmo.pick(gizmo, P(105, 100), preserve_origin=True), Z)
        # A visible shaft takes precedence over the invisible padding of a later handle.
        self.assertEqual(AxisGizmo.pick(gizmo, P(91, 100)), Y)

    def test_face_center_snap_keeps_its_pick_aperture_in_axonometric_view(self):
        direction = P(0.7071068, -0.7071068)
        shaft = region(Y, direction, 53, QtCore.QRectF(141, 47, 8, 12))
        gizmo = SimpleNamespace(center=P(100, 100), hit_regions=[shaft])
        self.assertIsNone(AxisGizmo.pick(gizmo, P(101, 99), preserve_origin=True))
        self.assertEqual(AxisGizmo.pick(gizmo, P(105, 95), preserve_origin=True), Y)

    def test_priority_press_is_limited_to_plain_left_click_in_active_idle_view(self):
        tool = Mock()
        view = tool.view
        tool.main.getActiveWindow.return_value = view
        tool.gizmo.hits_origin.return_value = False
        tool.gizmo.pick.return_value = Y
        pos = P(313.25, 207.75)
        event = Mock()
        event.type.return_value = QtCore.QEvent.Type.MouseButtonPress
        event.globalPosition.return_value = pos
        event.button.return_value = QtCore.Qt.MouseButton.LeftButton
        event.buttons.return_value = QtCore.Qt.MouseButton.LeftButton
        event.modifiers.return_value = QtCore.Qt.KeyboardModifier.NoModifier
        self.assertTrue(CartesianTools.press_handle(tool, view, event))
        tool.gizmo.mapFromGlobal.assert_called_with(pos)
        tool.panel.start_axis_move.assert_called_once_with(Y, pos.toPoint(), base=tool.display_anchor)
        tool.gizmo.hits_origin.return_value = True
        tool.edge_axes = None
        self.assertTrue(CartesianTools.press_handle(tool, view, event))
        tool.start_origin_pick.assert_called_once_with()
        tool.edge_axes = ()
        self.assertTrue(CartesianTools.press_handle(tool, view, event))
        tool.panel.start_axis_move.assert_called_with(None, pos.toPoint(), base=tool.display_anchor)
        event.modifiers.return_value = QtCore.Qt.KeyboardModifier.ControlModifier
        self.assertFalse(CartesianTools.press_handle(tool, view, event))
        event.modifiers.return_value = QtCore.Qt.KeyboardModifier.NoModifier
        event.buttons.return_value |= QtCore.Qt.MouseButton.MiddleButton
        self.assertFalse(CartesianTools.press_handle(tool, view, event))
        event.buttons.return_value = QtCore.Qt.MouseButton.LeftButton
        tool.idle.return_value = False
        self.assertFalse(CartesianTools.press_handle(tool, view, event))
        self.assertEqual(tool.panel.start_axis_move.call_count, 2)
