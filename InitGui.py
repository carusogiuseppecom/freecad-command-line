import FreeCADGui as Gui


class CommandLineWorkbench(Gui.Workbench):
    MenuText = "Disegno a comandi"
    ToolTip = "Riga di comando CAD con griglia, snap, estrusione e apertura DWG"
    Icon = ":/icons/Draft_Line.svg"

    def Initialize(self):
        import cad_command_line.panel as panel
        from cad_command_line.navigation import WorkbenchOrbit

        panel.register_commands()
        self.orbit = WorkbenchOrbit()
        self.appendToolbar("Riga di comando", ["CadLine_Show", "CadLine_OpenDwg"])
        self.appendToolbar("Griglia e snap", ["CadLine_Grid", *panel.SNAP_COMMANDS])
        self.appendMenu("Disegno a comandi", ["CadLine_Show", "CadLine_OpenDwg", "CadLine_Grid"])

    def Activated(self):
        from cad_command_line.panel import show_panel

        self.orbit.enable()
        show_panel()

    def Deactivated(self):
        from cad_command_line.panel import hide_panel

        self.orbit.disable()
        hide_panel()

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(CommandLineWorkbench())
