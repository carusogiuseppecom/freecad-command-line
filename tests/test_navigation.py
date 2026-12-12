"""Mouse ownership at the boundary between the workbench and native navigation."""

import unittest
from unittest.mock import Mock

import FreeCAD as App
from PySide import QtCore, QtWidgets

from cad_command_line.navigation import WorkbenchOrbit, _coin_box, primary_pointer_event


T = QtCore.QEvent.Type
B = QtCore.Qt.MouseButton
K = QtCore.Qt.KeyboardModifier


def mouse(kind, button=B.NoButton, buttons=B.NoButton, modifiers=K.NoModifier):
    event = Mock()
    event.type.return_value = kind
    event.button.return_value = button
    event.buttons.return_value = buttons
    event.modifiers.return_value = modifiers
    event.position.return_value = QtCore.QPointF(120, 84)
    event.globalPosition.return_value = QtCore.QPointF(120, 84)
    return event


class NavigationTest(unittest.TestCase):
    def test_pivot_ignores_occs_unbounded_datum_axes_and_planes(self):
        for box in (App.BoundBox(-1e100, 0, 0, 1e100, 0, 0), App.BoundBox(-1e100, -1e100, 0, 1e100, 1e100, 0)):
            self.assertTrue(box.isValid())
            self.assertIsNone(_coin_box(box))
        finite = _coin_box(App.BoundBox(-200, -450, 365, -160, -433, 930))
        self.assertEqual(finite.getMin().getValue(), (-200, -450, 365))
        self.assertEqual(finite.getMax().getValue(), (-160, -433, 930))
        self.assertIsNone(_coin_box(App.BoundBox()))

    def setUp(self):
        self.canvas = Mock(spec=QtWidgets.QWidget)
        self.canvas.inherits.return_value = True
        self.canvas.devicePixelRatioF.return_value = 1.5
        self.handler = Mock()
        self.handler.drag = None
        self.view = self.handler.parent().getActiveWindow()
        self.view.graphicsView.return_value = self.canvas
        self.view.getSize.return_value = (1200, 900)

    def send(self, event, watched=None):
        return WorkbenchOrbit.eventFilter(self.handler, watched or self.canvas, event)

    def start_orbit(self):
        self.assertTrue(self.send(mouse(T.MouseButtonPress, B.MiddleButton, B.MiddleButton, K.ShiftModifier)))
        self.assertIsNotNone(self.handler.drag)

    def test_middle_press_picks_once_at_the_hidpi_cursor_position(self):
        self.start_orbit()
        self.assertTrue(self.send(mouse(T.MouseMove, buttons=B.MiddleButton)))
        self.handler.pivot.assert_called_once_with(self.view, (180, 773))

    def test_middle_press_starts_fresh_pan_after_lost_release(self):
        self.start_orbit()
        self.assertFalse(self.send(mouse(T.MouseButtonPress, B.MiddleButton, B.MiddleButton)))
        self.assertFalse(self.send(mouse(T.MouseMove, buttons=B.MiddleButton)))
        self.assertFalse(self.send(mouse(T.MouseButtonRelease, B.MiddleButton)))
        self.handler.move.assert_not_called()
        self.assertIsNone(self.handler.drag)

    def test_platform_window_passes_orbit_release_through_to_canvas(self):
        self.start_orbit()
        release = mouse(T.MouseButtonRelease, B.MiddleButton)
        self.assertFalse(self.send(release, QtCore.QObject()))
        self.assertIsNotNone(self.handler.drag)
        self.assertTrue(self.send(mouse(T.MouseMove, buttons=B.MiddleButton)))
        self.handler.move.assert_called_once()
        self.assertTrue(self.send(release))
        self.assertIsNone(self.handler.drag)

    def test_quick_second_shift_drag_is_also_an_orbit(self):
        self.start_orbit()
        self.assertTrue(self.send(mouse(T.MouseButtonRelease, B.MiddleButton)))
        self.assertTrue(self.send(mouse(T.MouseButtonDblClick, B.MiddleButton, B.MiddleButton, K.ShiftModifier)))
        self.assertTrue(self.send(mouse(T.MouseMove, buttons=B.MiddleButton)))
        self.assertTrue(self.send(mouse(T.MouseButtonRelease, B.MiddleButton)))

    def test_foreign_window_and_modified_chords_keep_their_events(self):
        other = Mock(spec=QtWidgets.QWidget)
        other.inherits.return_value = True
        press = mouse(T.MouseButtonPress, B.MiddleButton, B.MiddleButton, K.ShiftModifier)
        self.assertFalse(self.send(press, other))
        self.assertFalse(self.send(mouse(T.MouseButtonPress, B.MiddleButton, B.MiddleButton,
                                         K.ControlModifier | K.ShiftModifier)))
        self.assertFalse(self.send(mouse(T.MouseButtonPress, B.MiddleButton,
                                         B.MiddleButton | B.LeftButton, K.ShiftModifier)))
        self.start_orbit()
        self.assertFalse(self.send(mouse(T.MouseMove, buttons=B.MiddleButton), other))
        self.assertFalse(self.send(mouse(T.MouseButtonRelease, B.MiddleButton), other))
        self.assertIsNone(self.handler.drag)

    def test_primary_picking_excludes_navigation_chords_and_final_release(self):
        self.assertTrue(primary_pointer_event(mouse(T.MouseMove)))
        self.assertTrue(primary_pointer_event(mouse(T.MouseButtonPress, B.LeftButton, B.LeftButton)))
        self.assertFalse(primary_pointer_event(mouse(T.MouseButtonPress, B.LeftButton, B.LeftButton | B.MiddleButton)))
        self.assertFalse(primary_pointer_event(mouse(T.MouseButtonRelease, B.MiddleButton)))
