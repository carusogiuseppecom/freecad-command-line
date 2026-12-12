"""Verify the selection sent to FreeCAD for body, instance and topology picks."""

import unittest
from unittest.mock import Mock, patch

import FreeCAD as App
from PySide import QtCore, QtWidgets

from cad_command_line import groups, selection_filter as picks
from cad_command_line.selection_modes import SelectionFilter


class SelectionPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.doc = App.newDocument("SelectionPolicy")
        self.addCleanup(App.closeDocument, self.doc.Name)
        self.box = self.doc.addObject("Part::Box", "Box")
        self.panel = QtCore.QObject()
        self.panel.selection_filter = SelectionFilter()
        self.panel.delete_faces = Mock()
        self.panel.selection = self.panel.point_command = None
        self.panel.fillet = self.panel.measure_menu = False
        self.panel.dwg = Mock(busy=False)
        self.gui = Mock()
        self.enterContext(patch.object(picks, "Gui", self.gui))
        self.router = picks.AltClickSelection(self.panel)
        self.addCleanup(self.router.close)
        self.view = Mock()
        self.view.getSize.return_value = (800, 600)
        self.widget = Mock()
        self.widget.devicePixelRatioF.return_value = 1

    def pick(self, obj, component):
        self.view.getObjectInfo.return_value = {"Object": obj.Name, "Component": component,
                                               "x": 3.0, "y": 2.0, "z": 1.0}
        click = self.router.record_object_click(self.doc, self.view, self.widget, QtCore.QPointF(90, 60), False)
        self.assertIsNotNone(click)
        self.router.finish_object_click(click)
        return [call.args for call in self.gui.Selection.addSelection.call_args_list]

    def test_face_and_edge_select_whole_instance(self):
        link = self.doc.addObject("App::Link", "Instance")
        link.LinkedObject = self.box
        self.doc.recompute()
        for component in ("Face1", "Edge1"):
            with self.subTest(component=component):
                self.gui.reset_mock()
                self.assertEqual(self.pick(link, component), [(self.doc.Name, link.Name, "", 3.0, 2.0, 1.0)])
                self.assertEqual(self.router.point_for(link), App.Vector(3, 2, 1))
                self.router.clearSelection(self.doc.Name)
                self.assertIsNone(self.router.point_for(link))

    def test_group_option_changes_owners_but_never_selects_an_edge(self):
        other = self.doc.addObject("Part::Box", "Other")
        groups.create_group(self.doc, [self.box, other])
        hit = (self.doc.Name, self.box.Name, "", 3.0, 2.0, 1.0)
        for enabled, expected in ((True, [hit, (other,)]), (False, [hit])):
            with self.subTest(enabled=enabled), patch.object(picks.group_mode, "enabled", enabled):
                self.gui.reset_mock()
                self.assertCountEqual(self.pick(self.box, "Edge1"), expected)

    def test_explicit_filters_leave_the_component_to_native_picking(self):
        for mode, element in (("Vertex", "Vertex2"), ("Edge", "Edge3"), ("Face", "Face6")):
            with self.subTest(mode=mode):
                gate = self.panel.selection_filter
                gate.mode = mode
                self.assertFalse(self.router.object_stage())
                self.assertTrue(gate.allow(self.doc, self.box, "Part.Instance." + element))
                for other in ("", "Vertex1", "Edge1", "Face1"):
                    self.assertEqual(gate.allow(self.doc, self.box, other), other.startswith(mode))

    def test_idle_empty_picks_and_native_topology_picks(self):
        point = QtCore.QPointF(90, 60)
        for mode in ("", "Vertex", "Edge", "Face"):
            self.panel.selection_filter.mode = mode
            self.view.getObjectInfo.return_value = None
            self.assertIs(self.router.record_object_click(self.doc, self.view, self.widget, point, False),
                          picks._BACKGROUND)
            self.assertIsNone(self.router.record_object_click(self.doc, self.view, self.widget, point, True))
            if mode:
                self.view.getObjectInfo.return_value = {"Object": self.box.Name, "Component": "Face1"}
                self.assertIsNone(self.router.record_object_click(self.doc, self.view, self.widget, point, False))
        self.panel.selection_filter.mode = ""
        self.panel.selection = Mock(mode="MOVE")
        self.view.getObjectInfo.return_value = None
        self.assertIsNone(self.router.record_object_click(self.doc, self.view, self.widget, point, False))

    def test_background_release_beats_queued_object_click_and_skips_overlays(self):
        self.view.getObjectInfo.return_value = {"Object": self.box.Name, "Component": "Edge1", "x": 1, "y": 2, "z": 3}
        old = self.router.record_object_click(self.doc, self.view, self.widget, QtCore.QPointF(90, 60), False)
        self.gui.activeDocument.return_value.activeView.return_value = self.view
        self.gui.Selection.hasSelection.return_value = True
        with patch.object(QtCore.QTimer, "singleShot") as timer:
            self.router.finish_background_click(self.view)
            # A release handled by the navigation cube never calls the scene callback.
            self.gui.Selection.clearSelection.assert_not_called()
            release = self.view.addEventCallback.call_args.args[1]
            release({"Button": "BUTTON1", "State": "UP", "Position": (90, 539)})
            self.gui.Selection.clearSelection.assert_not_called()  # release landed on geometry
            self.view.getObjectInfo.return_value = None
            release({"Button": "BUTTON1", "State": "UP", "Position": (87, 539)})
            self.gui.Selection.clearSelection.assert_called_once_with(self.doc.Name)
            self.router.finish_object_click(old)
            self.gui.Selection.addSelection.assert_not_called()
            timer.call_args.args[1]()
            self.view.removeEventCallback.assert_called_once()

    def test_drag_or_chord_cannot_finish_a_background_click(self):
        types, buttons = QtCore.QEvent.Type, QtCore.Qt.MouseButton
        point = QtCore.QPointF(90, 60)
        event = Mock()
        event.button.return_value = buttons.LeftButton
        event.modifiers.return_value = QtCore.Qt.KeyboardModifier.NoModifier
        with patch.object(picks.QtWidgets.QApplication, "startDragDistance", return_value=8):
            for other_button in (None, buttons.MiddleButton, buttons.RightButton):
                with self.subTest(other_button=other_button):
                    self.router.pressed = self.widget
                    self.router.start = point
                    self.router.group_click = picks._BACKGROUND
                    self.router.view = self.view
                    self.router.dragged = False
                    if other_button is None:
                        event.type.return_value = types.MouseMove
                        event.position.return_value = point + QtCore.QPointF(18, 0)
                        event.buttons.return_value = buttons.LeftButton
                    else:
                        event.type.return_value = types.MouseButtonPress
                        event.buttons.return_value = buttons.LeftButton | other_button
                    self.assertFalse(self.router.eventFilter(self.widget, event))
                    event.type.return_value = types.MouseButtonRelease
                    event.position.return_value = point
                    event.buttons.return_value = buttons.NoButton
                    self.assertFalse(self.router.eventFilter(self.widget, event))
                    self.view.addEventCallback.assert_not_called()
                    self.gui.Selection.clearSelection.assert_not_called()
