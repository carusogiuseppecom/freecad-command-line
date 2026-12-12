"""Exclusive subobject filters for the workbench's native command menu."""

from pathlib import Path
import re

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui


COMMAND = "CadLine_SelectionFilter"
_NATIVE_FILTER = "Part_SelectFilter"
MODES = (
    ("", "No Filter", str(Path(__file__).with_name("icons") / "select-object.svg"),
     "Seleziona l’intero oggetto"),
    ("Vertex", "Vertex", ":/icons/vertex-selection.svg", "Seleziona un vertice"),
    ("Edge", "Edge", ":/icons/edge-selection.svg", "Seleziona uno spigolo"),
    ("Face", "Face", ":/icons/face-selection.svg", "Seleziona una faccia"),
)
_ELEMENT = re.compile(r"(Vertex|Edge|Face)[1-9][0-9]*")


def _element_type(sub):
    match = _ELEMENT.fullmatch((sub or "").rsplit(".", 1)[-1])
    return match.group(1) if match else ""


class FilterOption:
    def __init__(self, mode):
        self.key, self.label, self.icon, self.hint = mode

    def GetResources(self):
        return {"MenuText": self.label, "ToolTip": self.hint, "Pixmap": self.icon,
                "Checkable": not self.key, "CmdType": "NoTransaction"}

    def Activated(self, checked=False):
        selection_filter.choose(self.key)

    def IsActive(self):
        return selection_filter.active


class SelectionFilter(QtCore.QObject):
    changed = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.mode = ""
        self.active = False
        self._hidden_native_actions = set()

    def register(self):
        for name, mode in zip(self.GetCommands(), MODES):
            Gui.addCommand(name, FilterOption(mode))
        Gui.addCommand(COMMAND, self)

    def GetCommands(self):
        return tuple("CadLine_Select" + (key or "Object") for key, *_ in MODES)

    def GetResources(self):
        return {"MenuText": "Filtro di selezione", "ToolTip": "Scegli cosa selezionare nella vista 3D",
                "Exclusive": True, "CmdType": "NoTransaction"}

    def GetDefaultCommand(self):
        return next(i for i, mode in enumerate(MODES) if mode[0] == self.mode)

    def IsActive(self):
        return self.active

    def currentData(self):
        return self.mode

    def allow(self, document, obj, sub):
        return not self.mode or _element_type(sub) == self.mode

    def enable(self):
        self.active = True
        # Part's gate is global and can outlive a workbench switch.
        Gui.Selection.removeSelectionGate()
        if self.mode:
            Gui.Selection.addSelectionGate(self)
        Gui.Command.get(COMMAND).update()
        self._hide_native_selector()
        QtCore.QTimer.singleShot(0, self._hide_native_selector)

    def _hide_native_selector(self):
        if not self.active:
            return
        actions = Gui.getMainWindow().findChildren(QtGui.QAction, _NATIVE_FILTER)
        native = Gui.Command.get(_NATIVE_FILTER)
        if native is not None:
            # Hiding the native menu entries also removes their shortcuts from use.
            actions.extend(native.getAction())
        for action in actions:
            if action.isVisible():
                self._hidden_native_actions.add(action)
                action.setVisible(False)

    def disable(self):
        if self.active and self.mode:
            Gui.Selection.removeSelectionGate()
        self.active = False
        for action in self._hidden_native_actions:
            try:
                action.setVisible(True)
            except RuntimeError:
                pass  # Qt may already have removed the action during teardown.
        self._hidden_native_actions.clear()

    def choose(self, mode):
        # Trigger the menu action so FreeCAD updates the split button's icon and
        # default action even when the change came from a standalone command.
        index = next(i for i, item in enumerate(MODES) if item[0] == mode)
        Gui.Command.get(COMMAND).getAction()[index].trigger()

    def Activated(self, index):
        if not self.active:
            return
        mode = MODES[index][0]
        if mode != self.mode:
            if self.mode:
                Gui.Selection.removeSelectionGate()
            self.mode = mode
            Gui.Selection.clearPreselection()
            if App.ActiveDocument:
                for item in Gui.Selection.getSelectionEx(App.ActiveDocument.Name, 0):
                    for sub in item.SubElementNames or ("",):
                        if _element_type(sub) != mode:
                            Gui.Selection.removeSelection(item.Object, sub)
            if mode:
                Gui.Selection.addSelectionGate(self)
            self.changed.emit(mode)
        Gui.Command.get(COMMAND).getAction()[index].setChecked(True)
        for i, name in enumerate(self.GetCommands()):
            for action in Gui.Command.get(name).getAction():
                with QtCore.QSignalBlocker(action):
                    action.setChecked(i == index)


selection_filter = SelectionFilter()
