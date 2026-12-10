"""Workbench preference for picking an object's selection group."""

from pathlib import Path

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore


COMMAND = "CadLine_GroupMode"


class GroupMode(QtCore.QObject):
    changed = QtCore.Signal(bool)

    def __init__(self):
        super().__init__()
        self.settings = App.ParamGet("User parameter:BaseApp/Preferences/Mod/FreeCADCommandLine")
        self.enabled = self.settings.GetBool("GroupSelection", True)

    def GetResources(self):
        return {
            "MenuText": "ACTIVE/DEACTIVATE GROUP",
            "ToolTip": "Quando il pulsante è premuto, un clic seleziona il gruppo. Spegnilo per selezionare un solo pezzo.",
            "Pixmap": str(Path(__file__).with_name("icons") / "group-mode.svg"),
            "Checkable": self.enabled,
            "CmdType": "NoTransaction",
        }

    def Activated(self, checked):
        self.set_enabled(bool(checked))

    def set_enabled(self, enabled):
        if self.enabled != enabled:
            self.enabled = enabled
            self.settings.SetBool("GroupSelection", enabled)
            self.changed.emit(enabled)
        for action in Gui.Command.get(COMMAND).getAction():
            action.setChecked(enabled)
        message = "Selezione per gruppi attiva" if enabled else "Selezione dei singoli oggetti attiva"
        Gui.getMainWindow().statusBar().showMessage(message, 2500)


group_mode = GroupMode()
