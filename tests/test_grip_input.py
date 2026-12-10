"""A manually edited Draft grip must keep its values until the user chooses the mouse."""

import unittest
from unittest.mock import Mock, patch

from cad_command_line import grip_input
from PySide import QtCore, QtWidgets


class GripInputTest(unittest.TestCase):
    def setUp(self):
        self.app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
        self.enterContext(patch.object(grip_input.Gui, "getMainWindow", return_value=None, create=True))
        self.cmd = Mock(featureName="Edit", editing=1, node=[object()])
        self.enterContext(patch.object(grip_input.App, "activeDraftCommand", self.cmd, create=True))
        self.guard = grip_input.GripNumericInput()
        self.addCleanup(self.guard.close)
        self.viewer = self.cmd.view.graphicsView.return_value = Mock(spec=QtWidgets.QWidget)
        self.viewer.objectName.return_value = "viewer"
        self.field = self.cmd.ui.xValue = Mock(spec=QtWidgets.QLineEdit)
        self.field.objectName.return_value = "xValue"

    def deliver(self, widget, kind, key=None):
        event = Mock()
        event.type.return_value = kind
        event.key.return_value = key
        event.button.return_value = QtCore.Qt.MouseButton.LeftButton
        event.buttons.return_value = QtCore.Qt.MouseButton.NoButton
        return self.guard.eventFilter(widget, event)

    def test_numeric_input_and_explicit_return_to_mouse(self):
        event = QtCore.QEvent.Type
        self.assertFalse(self.deliver(self.field, event.FocusIn))
        self.assertFalse(self.deliver(self.viewer, event.MouseMove))
        self.assertFalse(self.deliver(self.field, event.MouseButtonPress))
        self.assertTrue(self.deliver(self.viewer, event.MouseMove))
        self.assertTrue(self.deliver(self.viewer, event.MouseButtonPress))
        self.assertTrue(self.deliver(self.viewer, event.MouseButtonRelease))
        self.cmd.ui.acceptPointInput.assert_called_once_with()
        self.assertFalse(self.deliver(self.viewer, event.MouseMove))

    def test_enter_validates_once_and_new_grip_starts_unlocked(self):
        event = QtCore.QEvent.Type
        key = QtCore.Qt.Key
        self.assertFalse(self.deliver(self.field, event.KeyPress, key.Key_Tab))
        self.assertTrue(self.deliver(self.field, event.ShortcutOverride, key.Key_Return))
        self.cmd.ui.validatePoint.assert_not_called()
        self.field.text.return_value = "12 mm"
        self.field.hasAcceptableInput.return_value = True
        self.assertTrue(self.deliver(self.field, event.KeyPress, key.Key_Return))
        self.cmd.ui.validatePoint.assert_called_once_with()
        self.cmd.node = [object()]
        self.assertFalse(self.deliver(self.viewer, event.MouseMove))
