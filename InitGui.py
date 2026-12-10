import FreeCADGui as Gui


class CommandLineWorkbench(Gui.Workbench):
    MenuText = "Disegno a comandi"
    ToolTip = "Riga di comando CAD per disegno, solidi, griglia, snap e apertura DWG/DXF 2D e 3D"
    Icon = ":/icons/Draft_Line.svg"

    def Initialize(self):
        import cad_command_line.panel as panel
        from cad_command_line.grid import COMMAND as GRID_COMMAND
        from cad_command_line.navigation import WorkbenchOrbit
        from cad_command_line.selection_modes import COMMAND as FILTER_COMMAND
        from cad_command_line.view_menu import ViewStyleMenu

        panel.register_commands()
        self.orbit = WorkbenchOrbit()
        self.view_menu = ViewStyleMenu()
        file_commands = ["CadLine_Show", "CadLine_OpenDwg", "CadLine_ExportDxf", FILTER_COMMAND]
        self.appendToolbar("Riga di comando", file_commands)
        self.appendToolbar("Gruppi", panel.GROUP_TOOLS)
        self.appendMenu(["Disegno a comandi", "Gruppi"], panel.GROUP_TOOLS)
        self.appendToolbar("Griglia e snap", [GRID_COMMAND, "CadLine_Ortho", *panel.SNAP_COMMANDS])
        for title, items in panel.MODELING_TOOLS.items():
            commands = ["CadLine_" + name for name, icon in items]
            self.appendToolbar(title, commands)
            self.appendMenu(["Disegno a comandi", title], commands)
        self.appendMenu("Disegno a comandi", [*file_commands, GRID_COMMAND])

    def Activated(self):
        from cad_command_line.cartesian import CartesianTools
        from cad_command_line.grip_input import GripNumericInput
        from cad_command_line.grid import grid_control
        from cad_command_line.panel import show_panel
        from cad_command_line.selection_filter import AltClickSelection

        self.orbit.enable()
        self.view_menu.enable()
        grid_control.enable()
        panel = show_panel()
        panel.selection_filter.enable()
        self.cartesian = CartesianTools(panel)
        self.alt_selection = AltClickSelection(panel)
        self.grip_input = GripNumericInput()

    def Deactivated(self):
        from cad_command_line.grid import grid_control
        from cad_command_line.panel import hide_panel
        from cad_command_line.selection_modes import selection_filter

        self.grip_input.close()
        self.alt_selection.close()
        selection_filter.disable()
        self.cartesian.close()
        self.orbit.disable()
        self.view_menu.disable()
        grid_control.disable()
        hide_panel()

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(CommandLineWorkbench())
