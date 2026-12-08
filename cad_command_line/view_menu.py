import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import view_styles
from .navigation import VIEWER


class ViewStyleButton(QtWidgets.QToolButton):
    def __init__(self, viewer, subwindow, view, controller):
        super().__init__(viewer)
        self.subwindow = subwindow
        self.view = view
        self.controller = controller
        self.setObjectName("CadLineViewStyle")
        self.setAccessibleName("Stile di visualizzazione")
        self.setToolTip("Scegli lo stile di visualizzazione della vista 3D")
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setStyleSheet(
            "QToolButton#CadLineViewStyle { padding: 3px 17px 3px 7px; }"
            "QToolButton#CadLineViewStyle::menu-indicator {"
            " subcontrol-origin: border; subcontrol-position: center right; right: 3px; }"
        )
        menu = QtWidgets.QMenu(self)
        self.setMenu(menu)
        for key, label in view_styles.STYLES:
            action = menu.addAction(label)
            action.setData(key)
            action.setCheckable(True)
        menu.aboutToShow.connect(self.prepare_menu)
        menu.triggered.connect(self.choose)
        self.refresh()
        self.move(8, 8)
        self.show()
        self.raise_()

    def prepare_menu(self):
        mdi = self.controller.mdi
        if mdi is not None and mdi.activeSubWindow() != self.subwindow:
            mdi.setActiveSubWindow(self.subwindow)
        self.refresh()

    def refresh(self):
        key = view_styles.current_style(self.view)
        for action in self.menu().actions():
            active = action.data() == key
            action.setChecked(active)
            if active:
                self.setText(action.text())
        self.adjustSize()

    def choose(self, action):
        if self.view != Gui.getMainWindow().getActiveWindow():
            return
        self.controller.applying = True
        try:
            view_styles.set_style(self.view, action.data())
        finally:
            self.controller.applying = False
            self.controller.refresh_document()


class ViewStyleMenu:
    def __init__(self):
        self.mdi = None
        self.native_actions = []
        self.applying = False

    def enable(self):
        if self.mdi is not None:
            return
        self.mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
        if self.mdi is None:
            return
        self.mdi.subWindowActivated.connect(self.schedule_attach)
        self.native_actions = Gui.Command.get("Std_DrawStyle").getAction()
        for action in self.native_actions:
            action.triggered.connect(self.native_changed)
        self.schedule_attach()

    def schedule_attach(self, *_):
        QtCore.QTimer.singleShot(0, self.attach)

    def attach(self):
        if self.mdi is None:
            return
        subwindow = self.mdi.activeSubWindow()
        view = Gui.getMainWindow().getActiveWindow()
        if subwindow is None or not hasattr(view, "getSceneGraph"):
            return
        self.applying = True
        try:
            view_styles.sync_view(view)
        finally:
            self.applying = False
        button = subwindow.findChild(ViewStyleButton, "CadLineViewStyle")
        if button is None:
            viewer = next((w for w in subwindow.findChildren(QtWidgets.QWidget) if w.inherits(VIEWER)), None)
            if viewer is not None:
                ViewStyleButton(viewer, subwindow, view, self)
        self.refresh_document()

    def refresh_document(self):
        views = view_styles.document_views()
        for button in self.mdi.findChildren(ViewStyleButton, "CadLineViewStyle"):
            if button.view in views:
                button.refresh()

    def native_changed(self, *_):
        if self.applying or self.mdi is None:
            return
        if hasattr(Gui.getMainWindow().getActiveWindow(), "getSceneGraph"):
            for view in view_styles.document_views():
                view_styles.clear_xray(view)
            self.schedule_attach()

    def disable(self):
        if self.mdi is None:
            return
        self.mdi.subWindowActivated.disconnect(self.schedule_attach)
        for action in self.native_actions:
            action.triggered.disconnect(self.native_changed)
        self.native_actions = []
        view_type = App.Base.TypeId.fromName("Gui::View3DInventor")
        for view in Gui.getMainWindow().getWindowsOfType(view_type):
            view_styles.clear_xray(view)
        for button in self.mdi.findChildren(ViewStyleButton, "CadLineViewStyle"):
            button.hide()
            button.setObjectName("")
            button.deleteLater()
        self.mdi = None
