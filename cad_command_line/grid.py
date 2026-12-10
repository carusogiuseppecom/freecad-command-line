import math

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets
from pivy import coin


COMMAND = "CadLine_Grid"


def prepare_plane():
    import WorkingPlane

    WorkingPlane.get_working_plane().set_to_top()


def grid_materials(grid):
    """Choose contrasting ink; the low opacity lets the viewport background show through."""
    prefs = App.ParamGet("User parameter:BaseApp/Preferences/View")
    background = prefs.GetUnsigned("BackgroundColor", 0x515151FF)
    colors = [background]
    if not prefs.GetBool("Simple", True):
        colors = [prefs.GetUnsigned(key, background) for key in ("BackgroundColor2", "BackgroundColor3")]
        if prefs.GetBool("UseBackgroundColorMid", False):
            colors.append(prefs.GetUnsigned("BackgroundColor4", background))

    def luminance(rgb):
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

    brightness = sum(luminance(tuple(((c >> n) & 255) / 255 for n in (24, 16, 8)))
                     for c in colors) / len(colors)
    native, x_axis, y_axis, _, transparency = grid.getGridColors()
    ink = native
    if abs(luminance(ink) - brightness) < 0.38:
        ink = (0.80, 0.83, 0.86) if brightness < 0.5 else (0.15, 0.18, 0.21)
    if x_axis == y_axis == native:
        x_axis = y_axis = ink
    strength = 1 - max(0.0, min(1.0, transparency))
    for rgb, opacity in ((ink, 0.10), (ink, 0.18), (x_axis, 0.25), (y_axis, 0.25)):
        material = coin.SoMaterial()
        material.diffuseColor.setValue(*rgb)
        material.transparency.setValue(1 - opacity * strength)
        yield material


def viewport_bounds(view, node, size):
    """Bounds of the intersection of the visible camera frustum with world XY."""
    width, height = size
    if node is None or min(width, height) < 2:
        return None
    forward = view.getViewDirection()
    eye = App.Vector(*node.position.getValue().getValue())
    near, far = node.nearDistance.getValue(), node.farDistance.getValue()
    near_ring, far_ring = [], []
    perspective = view.getCameraType() == "Perspective"
    for x, y in ((0, 0), (width - 1, 0), (width - 1, height - 1), (0, height - 1)):
        point = view.getPoint(x, y)
        depth = (point - eye).dot(forward)
        if perspective and abs(depth) < 1e-12:
            return None
        ray = (point - eye) / depth if perspective else forward
        near_ring.append(point + ray * (near - depth))
        far_ring.append(point + ray * (far - depth))
    edges = list(zip(near_ring, far_ring))
    for ring in (near_ring, far_ring):
        edges.extend(zip(ring, ring[1:] + ring[:1]))
    points = []
    for a, b in edges:
        if a.z == 0:
            points.append(a)
        if (a.z < 0 < b.z) or (b.z < 0 < a.z):
            points.append(a + (b - a) * (a.z / (a.z - b.z)))
    if not points:
        return None
    return (min(p.x for p in points), max(p.x for p in points),
            min(p.y for p in points), max(p.y for p in points), width, height)


class ViewGrid:
    """Render the visible part of Draft's XY snap lattice in one view."""

    def __init__(self, view, grid):
        self.view, self.grid = view, grid
        self.extent = None
        self.view_state = None
        self.node = coin.SoSeparator()
        group = coin.SoType.fromName("SoSkipBoundingGroup").createInstance()
        self.node.addChild(group)
        pick = coin.SoPickStyle()
        pick.style = coin.SoPickStyle.UNPICKABLE
        group.addChild(pick)
        light = coin.SoLightModel()
        light.model = coin.SoLightModel.BASE_COLOR
        group.addChild(light)
        # Keep the XY coordinates for projection and snapping, but draw the ruling
        # at the back of the depth buffer, including where an edge lies on the grid.
        depth = coin.SoDepthBuffer()
        depth.range.setValue(1.0, 1.0)
        depth.function = coin.SoDepthBuffer.LEQUAL
        depth.write = False
        group.addChild(depth)
        blend = coin.SoTransparencyType()
        blend.value = coin.SoTransparencyType.BLEND
        group.addChild(blend)
        self.lines = []
        for material in grid_materials(grid):
            coords, lines = coin.SoCoordinate3(), coin.SoLineSet()
            lines.numVertices.setValue(0)
            for child in (material, coords, lines):
                group.addChild(child)
            self.lines.append((coords, lines))
        # Draft still owns the switch and its original branch. It uses child 0
        # when visible, and getClosestNode() keeps the exact document spacing.
        grid.switch.insertChild(self.node, 0)

    def detach(self):
        switch = self.grid.switch
        if switch is not None and switch.findChild(self.node) >= 0:
            switch.removeChild(self.node)

    def update(self):
        if not self.grid.Visible:
            return
        node = self.view.getCameraNode()
        size = tuple(self.view.getSize())
        # Coin changes the node ID when camera fields (including clipping) change.
        state = (node.getNodeId() if node is not None else None, size, self.grid.space, self.grid.mainlines)
        if self.view_state == state:
            return
        bounds = viewport_bounds(self.view, node, size)
        self.view_state = state
        extent = None
        if bounds is not None and self.grid.space > 0:
            xmin, xmax, ymin, ymax, width, height = bounds
            minimum = max((xmax - xmin) / width, (ymax - ymin) / height) * 12
            # At distant zoom levels, display a subset of the native snap nodes.
            ratio = max(1.0, minimum / self.grid.space)
            power = 10 ** math.floor(math.log10(ratio))
            multiple = next(n for n in (1, 2, 5, 10) if n * power >= ratio)
            step = self.grid.space * power * multiple
            extent = (math.floor(xmin / step), math.ceil(xmax / step),
                      math.floor(ymin / step), math.ceil(ymax / step), step, max(2, self.grid.mainlines))
        if self.extent == extent:
            return
        self.extent = extent
        minor, major, horizontal_axis, vertical_axis = [], [], [], []
        if extent is not None:
            x0, x1, y0, y1, step, major_every = extent
            for x in range(x0, x1 + 1):
                target = major if x % major_every == 0 else minor
                if x == 0:
                    target = vertical_axis
                target.extend(((x * step, y0 * step, 0), (x * step, y1 * step, 0)))
            for y in range(y0, y1 + 1):
                target = major if y % major_every == 0 else minor
                if y == 0:
                    target = horizontal_axis
                target.extend(((x0 * step, y * step, 0), (x1 * step, y * step, 0)))
        for (coords, lines), points in zip(self.lines, (minor, major, horizontal_axis, vertical_axis)):
            if points:
                coords.point.setValues(0, len(points), points)
            coords.point.setNum(len(points))
            counts = [2] * (len(points) // 2) or [0]
            lines.numVertices.setValues(counts)
            lines.numVertices.setNum(len(counts))
        self.view.redraw()


class GridControl:
    def __init__(self):
        self.mdi = None
        self.overlay = None
        self.timer = QtCore.QTimer()
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.update_overlay)

    def GetResources(self):
        return {
            "Pixmap": "Draft_Grid",
            "MenuText": "Griglia XY",
            "ToolTip": "Mostra o nasconde la griglia XY nella vista attiva",
            "CmdType": "NoTransaction",
            "Checkable": False,
        }

    def IsActive(self):
        from draftutils.gui_utils import get_3d_view

        return get_3d_view() is not None

    def enable(self):
        window = Gui.getMainWindow()
        self.mdi = window.findChild(QtWidgets.QMdiArea)
        if self.mdi is not None:
            self.mdi.subWindowActivated.connect(self.schedule_refresh)
        self.schedule_refresh()

    def disable(self):
        self.detach()
        if self.mdi is not None:
            self.mdi.subWindowActivated.disconnect(self.schedule_refresh)
            self.mdi = None

    def schedule_refresh(self, *_):
        QtCore.QTimer.singleShot(0, self.refresh)

    @staticmethod
    def active_grid():
        from draftutils.gui_utils import get_3d_view

        view = get_3d_view()
        if view is None:
            return None, None
        Gui.Snapper.setTrackers(update_grid=False)
        return view, Gui.Snapper.grid

    def refresh(self):
        if self.mdi is None:
            return
        view, grid = self.active_grid()
        if self.overlay is not None and self.overlay.view != view:
            self.detach()
        if grid is not None and (grid.show_always or grid.Visible):
            self.show_grid(view, grid)
        checked = bool(grid and grid.Visible)
        action, = Gui.Command.get(COMMAND).getAction()
        with QtCore.QSignalBlocker(action):
            action.setChecked(checked)
        for button in Gui.getMainWindow().findChildren(QtWidgets.QToolButton):
            if button.defaultAction() == action:
                button.setChecked(checked)
                button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

    def Activated(self, checked=0):
        view, grid = self.active_grid()
        if grid is None:
            return
        if checked:
            grid.show_always = True
            self.show_grid(view, grid)
        else:
            grid.show_always = False
            grid.show_during_command = False
            grid.off()
            self.detach()
            view.redraw()

    def show_grid(self, view, grid):
        from draftutils.todo import ToDo

        prepare_plane()
        grid.set()
        if self.overlay is None or self.overlay.grid is not grid:
            self.detach()
            self.overlay = ViewGrid(view, grid)
        self.update_overlay()
        self.timer.start()
        # Draft queues tracker insertion, so confirm its parent after that insertion.
        ToDo.delay(self.attach, (view, view.getSceneGraph(), grid))
        view.redraw()

    @staticmethod
    def attach(state):
        view, scene, grid = state
        if grid.switch is None:
            return
        for other_view in Gui.Snapper.trackers[0]:
            if other_view != view:
                try:
                    other_scene = other_view.getSceneGraph()
                except (ReferenceError, RuntimeError):
                    continue
                if other_scene.findChild(grid.switch) >= 0:
                    other_scene.removeChild(grid.switch)
        if scene.findChild(grid.switch) < 0:
            scene.addChild(grid.switch)
        try:
            view.redraw()
        except (ReferenceError, RuntimeError):
            pass  # The view may have closed while its tracker was queued.

    def update_overlay(self):
        if self.overlay is not None:
            try:
                self.overlay.update()
            except (ReferenceError, RuntimeError):
                self.detach()

    def detach(self):
        self.timer.stop()
        if self.overlay is not None:
            self.overlay.detach()
            self.overlay = None


grid_control = GridControl()
