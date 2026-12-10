"""Camera gestures must reach FreeCAD without accepting a point or running a snap."""

import unittest
from unittest.mock import Mock, patch

from PySide import QtCore
from pivy import coin

from cad_command_line import grid
from cad_command_line.panel import ViewportMouse
from cad_command_line.rotate3d import RotateGizmo


class CommandNavigationTest(unittest.TestCase):
    def test_middle_drag_and_cad_button_chords_skip_command_picking(self):
        types = QtCore.QEvent.Type
        buttons = QtCore.Qt.MouseButton
        mouse = Mock()
        rotate = Mock()
        for kind, button, held in (
            (types.MouseButtonPress, buttons.MiddleButton, buttons.MiddleButton),
            (types.MouseMove, buttons.NoButton, buttons.MiddleButton),
            (types.MouseButtonPress, buttons.LeftButton, buttons.MiddleButton | buttons.LeftButton),
            (types.MouseButtonRelease, buttons.LeftButton, buttons.MiddleButton),
            (types.MouseButtonRelease, buttons.MiddleButton, buttons.NoButton),
        ):
            event = Mock()
            event.type.return_value = kind
            event.button.return_value = button
            event.buttons.return_value = held
            self.assertFalse(ViewportMouse.eventFilter(mouse, None, event))
            self.assertFalse(RotateGizmo.eventFilter(rotate, None, event))
        mouse.stage.active.assert_not_called()
        rotate.refresh.assert_not_called()
        self.assertIsNone(mouse.press_value)
        self.assertIsNone(rotate.press)

    def test_grid_projects_only_after_camera_viewport_or_spacing_changes(self):
        overlay = object.__new__(grid.ViewGrid)
        overlay.view_state = overlay.extent = None
        overlay.view = Mock()
        overlay.grid = Mock(Visible=True, space=1, mainlines=10)
        camera = coin.SoOrthographicCamera()
        overlay.view.getCameraNode.return_value = camera
        overlay.view.getSize.return_value = (800, 600)
        with patch.object(grid, "viewport_bounds", return_value=None) as bounds:
            overlay.update()
            overlay.update()
            self.assertEqual(bounds.call_count, 1)
            camera.height.setValue(100)
            overlay.update()
            camera.position.setValue(3, 0, 0)
            overlay.update()
            overlay.view.getSize.return_value = (900, 600)
            overlay.update()
            overlay.grid.space = 5
            overlay.update()
            self.assertEqual(bounds.call_count, 5)
