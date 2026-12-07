import FreeCAD as App
import FreeCADGui as Gui


REVIT_NAVIGATION = "Gui::RevitNavigationStyle"
OBJECT_CENTER = 2


class WorkbenchOrbit:
    """Use FreeCAD's native Shift+middle-button orbit while this workbench is active."""

    def __init__(self):
        self.window = Gui.getMainWindow()
        self.preferences = App.ParamGet("User parameter:BaseApp/Preferences/View")
        self.previous_rotation_mode = None
        self.previous_style = None
        self.previous_view_styles = []
        self.separate_styles = False
        self.enabled = False
        self.window.mainWindowClosed.connect(self.disable)

    def views(self):
        view_type = App.Base.TypeId.fromName("Gui::View3DInventor")
        return self.window.getWindowsOfType(view_type)

    def enable(self):
        if self.enabled:
            return
        self.enabled = True
        self.separate_styles = not self.preferences.GetBool("SameStyleForAllViews", True)
        if self.separate_styles:
            self.previous_view_styles = [(view, view.getNavigationType()) for view in self.views()]
        self.previous_rotation_mode = self.preferences.GetInt("RotationMode", -1)
        if self.previous_rotation_mode != OBJECT_CENTER:
            self.preferences.SetInt("RotationMode", OBJECT_CENTER)
        # FreeCAD reapplies this preference when it refreshes a viewport's settings.
        self.previous_style = self.preferences.GetString("NavigationStyle", "")
        self.preferences.SetString("NavigationStyle", REVIT_NAVIGATION)
        for view, _previous in self.previous_view_styles:
            if view.getNavigationType() != REVIT_NAVIGATION:
                view.setNavigationType(REVIT_NAVIGATION)

    def disable(self):
        if not self.enabled:
            return
        self.enabled = False
        if self.preferences.GetString("NavigationStyle") == REVIT_NAVIGATION:
            overrides = []
            if self.separate_styles:
                for view in self.views():
                    current = view.getNavigationType()
                    if current != REVIT_NAVIGATION:
                        overrides.append((view, current))
                    else:
                        previous = next((style for old, style in self.previous_view_styles if old == view), None)
                        if previous is not None:
                            overrides.append((view, previous))
            if self.previous_style:
                self.preferences.SetString("NavigationStyle", self.previous_style)
            else:
                self.preferences.RemString("NavigationStyle")
            for view, style in overrides:
                view.setNavigationType(style)
        self.previous_view_styles.clear()

        if self.preferences.GetInt("RotationMode", -1) == OBJECT_CENTER:
            if self.previous_rotation_mode == -1:
                self.preferences.RemInt("RotationMode")
            elif self.previous_rotation_mode != OBJECT_CENTER:
                self.preferences.SetInt("RotationMode", self.previous_rotation_mode)
