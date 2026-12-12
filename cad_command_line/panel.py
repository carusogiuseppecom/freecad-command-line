from pathlib import Path

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtWidgets
from pivy import coin

from . import editing, fillet_radius, groups, presspull, selection_cycling, slicing, xray_draft
from .box_dimensions import BoxDimensions
from .cartesian import GizmoOriginPoints, selection_center
from .circle import CirclePoints
from .copyface import CopyFacePoints
from .drawing import ALIASES, TOLERANCE, Drawing
from .drawing_cursor import DrawingCursor, circle_preselection
from .dwg import DwgImport
from .edit_dialog import EditDialog, show_data_properties
from .edit_dimensions import dimension_notice, fields_for
from .explode import explode_objects
from .extrusion_input import ExtrusionPoints
from .extrusion_preview import ExtrusionPreview
from .face_move import delete_selected_faces, edge_target, face_targets, target_from_hit
from .face_move_preview import FaceMovePreview
from .face_snap_hint import FaceSnapHint
from .input_tools import DimensionInput, LineDimensions, ortho_mode
from .grid import COMMAND as GRID_COMMAND, grid_control, prepare_plane
from .group_mode import COMMAND as GROUP_MODE_COMMAND, group_mode
from .measure import MEASURE_PROMPT, OPTIONS, MeasureView, PointMeasure, measure_shapes, quick_measure
from .move_preview import MovePreview
from .move_snaps import MoveSnaps
from .navigation import NAVIGATION_BUTTONS, primary_pointer_event
from .perpendicular_input import PerpendicularInput
from .presspull_input import OutlinePreview, PressPullPoints, point_on_normal
from .primitives import ALIASES as PRIMITIVE_ALIASES, PrimitivePoints
from .polysolid import PolySolidPoints
from .regions import make_regions, shape_of
from .rotate3d import RotateGizmo, RotatePoints, selection_names
from .scaling import ScalePoints
from .selection_filter import group_pick_members, selected_objects, selection_owner
from .selection_modes import selection_filter
from .solids import fillet_edges, fillet_selection
from .view_styles import _model_root, is_xray


SNAP_COMMANDS = [
    "Draft_Snap_Lock", "Draft_Snap_Grid", "Draft_Snap_Endpoint",
    "Draft_Snap_Midpoint", "Draft_Snap_Center", "Draft_Snap_Intersection",
    "Draft_Snap_Perpendicular",
]
_ICONS = Path(__file__).with_name("icons")
GROUP_TOOLS = ["CadLine_GROUP", "CadLine_UNGROUP", GROUP_MODE_COMMAND]
PRIMITIVE_TOOLS = (
    ("BOX", ":/icons/parametric/Part_Box_Parametric.svg"),
    ("CYLINDER", ":/icons/parametric/Part_Cylinder_Parametric.svg"),
    ("CONE", ":/icons/parametric/Part_Cone_Parametric.svg"),
    ("SPHERE", ":/icons/parametric/Part_Sphere_Parametric.svg"),
    ("PYRAMID", str(_ICONS / "pyramid.svg")),
    ("WEDGE", ":/icons/parametric/Part_Wedge_Parametric.svg"),
    ("TORUS", ":/icons/parametric/Part_Torus_Parametric.svg"),
    ("POLYSOLID", str(_ICONS / "polysolid.svg")),
)
PRIMITIVE_NAMES = frozenset(name for name, icon in PRIMITIVE_TOOLS)
MODELING_TOOLS = {
    "Profili e solidi": [
        ("LINE", "Draft_Line"), ("CIRCLE", "Draft_Circle"),
        ("REC", "Draft_Rectangle"),
        ("RECREG", ":/icons/parametric/Part_Plane_Parametric.svg"),
        ("POLYREG", "Draft_Polygon"),
        ("Primitives", PRIMITIVE_TOOLS[0][1]),
        ("REGION", ":/icons/tools/Part_MakeFace.svg"), ("EXTRUDE", "Part_Extrude"),
        ("PRESSPULL", ":/icons/PartDesign_Pad.svg"),
    ],
    "Modifica geometria": [
        ("EDIT", "Draft_Edit"), ("FILLET", "Part_Fillet"), ("TRIM", "Draft_Trimex"), ("UNION", "Part_Fuse"),
        ("SUBTRACT", "Part_Cut"), ("SLICE", "Part_SliceApart"),
        ("COPYFACE", "Part_Element_Copy"), ("EXPLODE", "Part_ExplodeCompound"),
        ("MOVE", "Draft_Move"), ("SCALE", "Draft_Scale"), ("MIRROR", "Draft_Mirror"),
        ("MIRROR3D", "Part_Mirror"), ("3DROTATE", "Draft_Rotate"),
    ],
}
_panel = None
BASE_PROMPT = "Comando · L, C, REC, EDIT, RECREG, POLYREG, BOX, CYLINDER, REGION, EXTRUDE, PRESSPULL, FILLET, UNION, SUBTRACT, SLICE, COPYFACE, EXPLODE, TRIM, MIRROR, MOVE, GROUP, UNGROUP, SCALE, 3DROTATE, MEA, DWG, DXF, EXPORTDXF"
SELECTION_PROMPTS = {
    **editing.SELECTION_PROMPTS,
    "edit": "EDIT · Clicca l’oggetto da modificare",
    "group": "GROUP · Seleziona gli oggetti con Alt o Ctrl e premi Invio",
    "ungroup": "UNGROUP · Seleziona un gruppo o uno dei suoi membri e premi Invio",
    "region": "REGION · Seleziona i contorni (Ctrl per aggiungere), poi premi Invio",
    "extrude": "EXTRUDE · Seleziona le regioni (Ctrl per aggiungere), poi premi Invio",
    "presspull": "PRESSPULL · Clicca una faccia piana",
    "scale": "SCALE · Seleziona l’oggetto da scalare",
    "copyface": "COPYFACE · Seleziona le facce da copiare (Ctrl per aggiungere), poi premi Invio",
    "explode": "EXPLODE · Seleziona gli oggetti da scomporre (Ctrl per aggiungere), poi premi Invio",
    "3DROTATE": "3DROTATE · Seleziona gli oggetti (Ctrl per aggiungere), poi premi Invio",
    "slice": "SLICE · Seleziona un solido o una regione e premi Invio · XY/XZ/YZ per il piano",
    "slice_region": "SLICE · Digita XY/XZ/YZ oppure seleziona la regione di taglio e premi Invio",
    "slice_solid": "SLICE · Seleziona il solido da dividere e premi Invio",
    "subtract_base": "SUBTRACT · Seleziona il solido o la regione di partenza e premi Invio",
    "subtract_tools": "SUBTRACT · Seleziona gli oggetti da sottrarre (Ctrl per aggiungere), poi premi Invio",
    "radius": "MEA R · Seleziona un cerchio o arco, poi premi Invio",
    "area": "MEA AR · Seleziona facce o contorni chiusi, poi premi Invio",
    "volume": "MEA V · Seleziona i solidi, poi premi Invio",
    "quick": "MEA Q · Passa su un bordo o una faccia. Clic per registrare, Esc per uscire",
}
SLICE_SELECTION_MODES = {"slice", "slice_region", "slice_solid"}


class Action:
    def __init__(self, label, icon, callback, *, shortcut=""):
        self.label = label
        self.icon = icon
        self.callback = callback
        self.shortcut = shortcut

    def GetResources(self):
        return {"MenuText": self.label, "ToolTip": self.label, "Pixmap": self.icon,
                "Accel": self.shortcut, "CmdType": "NoTransaction"}

    def Activated(self):
        self.callback()


class PrimitiveGroup:
    def GetCommands(self):
        return tuple("CadLine_" + name for name, icon in PRIMITIVE_TOOLS)

    def GetResources(self):
        return {"MenuText": "Primitive solide", "ToolTip": "Disegna una primitiva solida",
                "Pixmap": PRIMITIVE_TOOLS[0][1]}

    def GetDefaultCommand(self):
        return 0


def register_commands():
    import DraftTools  # Registers Draft's grid, snaps and trackers.
    import PartGui  # Registers the Part toolbar icons.
    import PartDesignGui  # Makes the PRESSPULL icon available on startup.
    from draftguitools import gui_snaps  # Registers checkable snap commands.

    Gui.addCommand("CadLine_Show", Action("Riga di comando", "Draft_Line", show_panel,
                                          shortcut="Ctrl+Shift+Space"))
    Gui.addCommand("CadLine_OpenDwg", Action("Apri DWG/DXF 2D + 3D…", "Std_Open", lambda: show_panel().open_dwg()))
    Gui.addCommand("CadLine_ExportDxf", Action("Esporta DXF modificabile 2D + 3D…", "Std_Export", lambda: show_panel().export_dxf()))
    Gui.addCommand(GRID_COMMAND, grid_control)
    Gui.addCommand("CadLine_Ortho", ortho_mode)
    Gui.addCommand(GROUP_MODE_COMMAND, group_mode)
    selection_filter.register()
    for name in ("GROUP", "UNGROUP"):
        Gui.addCommand("CadLine_" + name, Action(name, str(_ICONS / (name.lower() + ".svg")),
                                                lambda cmd=name: run_from_toolbar(cmd)))
    for items in (PRIMITIVE_TOOLS, *MODELING_TOOLS.values()):
        for name, icon in items:
            action = PrimitiveGroup() if name == "Primitives" else Action(
                name, icon, lambda cmd=name: run_from_toolbar(cmd))
            Gui.addCommand("CadLine_" + name, action)


def run_from_toolbar(name):
    panel = show_panel()
    panel.stop_input()
    panel.entry.setText(name)
    panel.submit()


def show_panel():
    global _panel
    QtWidgets.QApplication.instance().installEventFilter(ortho_mode)
    if _panel is None:
        window = Gui.getMainWindow()
        _panel = CommandPanel(window)
        window.addDockWidget(QtCore.Qt.DockWidgetArea.BottomDockWidgetArea, _panel)
    _panel.show()
    _panel.raise_()
    _panel.entry.setFocus()
    return _panel


def hide_panel():
    QtWidgets.QApplication.instance().removeEventFilter(ortho_mode)
    if _panel is not None:
        _panel.stop_input()
        _panel.hide()


def acquired_draft_snap(xray):
    snapper = Gui.Snapper
    # Draft uses the same cursor for Near and free motion. The X-ray picker
    # publishes a hit only when a geometric candidate actually wins.
    return (snapper.cursorMode not in (None, "passive") or
            (xray and snapper.cursorMode == "passive" and snapper.snapInfo is not None))


class ViewportMouse(QtCore.QObject):
    """Track the mouse and consume a command's click before FreeCAD changes the selection."""

    def __init__(self, stage):
        super().__init__(stage.panel)
        self.stage = stage
        self.press_value = None
        self.axis_press = None
        # Bind to this drawing even when typing in the dock leaves the MDI
        # area with no active Qt subwindow.
        viewer = stage.view.graphicsView()
        if viewer is None:
            raise ValueError("Attiva una vista 3D del disegno prima di avviare il comando.")
        self.canvas = next((w for w in viewer.findChildren(QtWidgets.QWidget)
                            if w.inherits("QOpenGLWidget")), viewer)
        self.tracking = self.canvas.hasMouseTracking()
        self.canvas.setMouseTracking(True)
        self.canvas.installEventFilter(self)
        self.canvas.destroyed.connect(self.canvas_closed)

    def canvas_closed(self, *_):
        self.canvas = None

    def screen_at(self, pos):
        ratio = self.canvas.devicePixelRatioF()
        return round(pos.x() * ratio), self.stage.view.getSize()[1] - 1 - round(pos.y() * ratio)

    def begin_axis_drag(self, global_position):
        pos = self.canvas.mapFromGlobal(global_position)
        command = self.stage.command
        screen = self.screen_at(pos)
        if command.axis is None:
            origin = self.stage.edge_plane_point(screen)
        else:
            origin = self.stage.axis_point(screen, command.last_point, command.axis)
        self.axis_press = pos, origin

    def axis_drag(self, event, screen):
        pos, origin = self.axis_press
        released = event.type() == QtCore.QEvent.Type.MouseButtonRelease
        if released:
            self.axis_press = None
        if (event.position().toPoint() - pos).manhattanLength() < QtWidgets.QApplication.startDragDistance():
            return
        # A handle is grabbed at its arrowhead. Measure from that pixel so
        # the face does not jump by the projected length of the arrow.
        stage = self.stage
        point = stage.move_point(screen, drag_origin=origin)
        delta = point - stage.command.last_point
        if released:
            QtCore.QTimer.singleShot(0, lambda: stage.panel.accept_click(stage, point) if stage.active() else None)
        else:
            stage.command.aim(point)
            stage.ghost.update(delta)
            stage.show_preview(stage.command.preview(point))

    def eventFilter(self, watched, event):
        kind = event.type()
        types = QtCore.QEvent.Type
        if kind in (types.Leave, types.Hide, types.Wheel, types.MouseButtonPress):
            snaps = getattr(self.stage, "move_snaps", None)
            if snaps is not None and (kind != types.MouseButtonPress or not primary_pointer_event(event)):
                snaps.clear_markers()
        if kind in (types.UngrabMouse, types.Hide):
            self.press_value = self.axis_press = None
            return False
        if kind == types.KeyPress and isinstance(self.stage, PointerInput) and self.stage.active():
            if self.stage.perpendicular_key(event):
                return True
        if kind not in (types.MouseMove, types.MouseButtonPress, types.MouseButtonRelease):
            return False
        if not primary_pointer_event(event):
            self.press_value = self.axis_press = None
            return False
        if kind == types.MouseMove and event.buttons() and self.axis_press is None:
            return False
        if not self.stage.active():
            return False
        screen = self.screen_at(event.position())
        if self.axis_press is not None:
            if kind == types.MouseButtonRelease or (kind == types.MouseMove and event.buttons()):
                self.axis_drag(event, screen)
                return True
            self.axis_press = None
        if kind == types.MouseMove:
            self.stage.hover_move(screen)
            return False
        if kind == types.MouseButtonPress:
            if isinstance(self.stage, SelectionInput) and event.modifiers():
                return False
            self.press_value = self.stage.press_move(screen)
            if isinstance(self.press_value, App.Vector):
                axis, self.press_value = self.press_value, None
                position = event.globalPosition().toPoint()
                if self.stage.command.axis == axis:
                    self.begin_axis_drag(position)
                else:
                    self.stage.panel.start_axis_move(axis, position)
                return True
            return self.press_value is not None
        if self.press_value is None:
            return False
        value, self.press_value = self.press_value, None
        stage = self.stage
        QtCore.QTimer.singleShot(0, lambda: stage.release_move(screen, value) if stage.active() else None)
        return True

    def close(self):
        if self.canvas is not None:
            self.canvas.removeEventFilter(self)
            self.canvas.setMouseTracking(self.tracking)
        self.deleteLater()


class PointerInput:
    """FreeCAD viewport events, a transient preview and Draft's native snaps."""

    def __init__(self, panel, point_command, view):
        self.panel = panel
        self.command = point_command
        self.view = view
        self.callbacks = []
        self.move_snaps = None
        self.snapped_point = None
        self.face_hint = None
        self.perpendicular = None
        self.drawing_cursor = None
        self.box_snaps = None
        self.face_preview = None
        self.extrusion_preview = None
        self.mouse_height = 0.0
        self.scale_preview = None
        self.xray_snaps = None
        self.ghost = None
        self.move_clicks = None
        self.native_marker = False
        self.dimensions = None
        name = getattr(point_command, "command", "")
        track_perpendicular = name == "LINE" or (name == "MOVE" and point_command.axis is None
                                                and not isinstance(point_command, editing.EdgeMovePoints))
        # FreeCAD 26.3 renders delayed Coin annotations in its model subtree.
        self.scene = _model_root(view) if track_perpendicular else view.getSceneGraph()
        self.preview = coin.SoSeparator()
        style = coin.SoDrawStyle()
        style.linePattern.setValue(0xCCCC)
        style.lineWidth.setValue(1.5)
        color = coin.SoBaseColor()
        color.rgb.setValue(0.25, 0.70, 0.95)
        unpickable = coin.SoPickStyle()
        unpickable.style.setValue(coin.SoPickStyle.UNPICKABLE)
        self.vertices = coin.SoCoordinate3()
        self.polyline = coin.SoLineSet()
        self.polyline.numVertices.setValue(0)
        for node in (unpickable, style, color, self.vertices):
            self.preview.addChild(node)
        self.base_face = None
        if name in ("BOX", "RECREG", "SLICE"):
            fill = coin.SoSeparator()
            material = coin.SoMaterial()
            material.diffuseColor = (0.25, 0.70, 0.95)
            material.transparency = 0.84
            self.base_face = coin.SoFaceSet()
            self.base_face.numVertices = 0
            fill.addChild(material)
            fill.addChild(self.base_face)
            self.preview.addChild(fill)
        if track_perpendicular:
            unpickable.setOverride(True)
            self.preview_color, self.preview_style = color, style
            self.guide_switch = coin.SoSwitch()
            annotation = coin.SoAnnotation()
            annotation.setName("CadLinePerpendicularGuide")
            lighting = coin.SoLightModel()
            lighting.model = coin.SoLightModel.BASE_COLOR
            annotation.addChild(lighting)
            annotation.addChild(self.polyline)
            self.guide_switch.addChild(self.polyline)
            self.guide_switch.addChild(annotation)
            self.guide_switch.whichChild = 0
            self.preview.addChild(self.guide_switch)
        else:
            self.preview.addChild(self.polyline)
        if track_perpendicular:
            self.scene.insertChild(self.preview, 0)
        else:
            self.scene.addChild(self.preview)
        try:
            if name in ("LINE", "CIRCLE", "COPYFACE", "POLYSOLID", "SLICE") or name in PRIMITIVE_ALIASES:
                self.drawing_cursor = DrawingCursor(self)
                self.move_clicks = ViewportMouse(self)
                if name == "LINE":
                    self.dimensions = LineDimensions(self)
            elif isinstance(point_command, GizmoOriginPoints):
                self.move_snaps = MoveSnaps(view, point_command.document, point_command.names)
                self.move_clicks = ViewportMouse(self)
            elif isinstance(point_command, ExtrusionPoints):
                self.extrusion_preview = ExtrusionPreview(view, point_command.profiles)
                self.move_clicks = ViewportMouse(self)
            elif isinstance(point_command, PressPullPoints):
                self.face_preview = OutlinePreview(self, point_command.face, "CadLinePressPullPreview")
                self.move_snaps = MoveSnaps(view, point_command.document, ())
                self.move_clicks = ViewportMouse(self)
            elif isinstance(point_command, ScalePoints):
                self.scale_preview = OutlinePreview(self, point_command.world_shape, "CadLineScalePreview")
                self.scale_preview.scale(None, None)
                self.move_snaps = MoveSnaps(view, point_command.document, [point_command.source_name])
                self.move_clicks = ViewportMouse(self)
            elif isinstance(point_command, RotatePoints):
                self.move_clicks = RotateGizmo(self)
            elif getattr(point_command, "command", "") == "BOX":
                self.dimensions = BoxDimensions(self)
                self.move_clicks = ViewportMouse(self)
                self.box_snaps = MoveSnaps(view, point_command.document, ())
            elif getattr(point_command, "command", "") == "POLYREG":
                self.box_snaps = MoveSnaps(view, point_command.document, ())
            elif getattr(point_command, "side_labels", ()):
                self.dimensions = DimensionInput(self)
                if point_command.command == "RECREG":
                    self.box_snaps = MoveSnaps(view, point_command.document, ())
            if isinstance(point_command, editing.MovePoints):
                self.move_clicks = ViewportMouse(self)
                if point_command.target is not None:
                    self.face_hint = FaceSnapHint(view, self.move_clicks.canvas)
                # Axis-constrained moves also accept references on the original
                # geometry, whose preview copy is unpickable.
                names = () if point_command.axis is not None and point_command.target is None else point_command.names
                self.move_snaps = MoveSnaps(view, point_command.document, names, face_target=point_command.target)
                if self.face_hint is not None:
                    self.move_snaps.on_clear = self.face_hint.hide
                if point_command.last_point is None:
                    self.move_snaps.resolve(view.getCursorPos(), None)
                self.ghost = (FaceMovePreview(self, point_command.target) if point_command.target is not None
                              else MovePreview(view, point_command.document, point_command.names))
            if track_perpendicular:
                snaps = self.drawing_cursor.snaps if self.drawing_cursor else self.move_snaps
                self.perpendicular = PerpendicularInput(self, snaps)
            events = [(coin.SoKeyboardEvent, self.key)]
            if self.move_clicks is None:
                events.extend(((coin.SoMouseButtonEvent, self.click), (coin.SoLocation2Event, self.move)))
            for event, callback in events:
                event_type = event.getClassTypeId()
                self.callbacks.append((event_type, view.addEventCallbackPivy(event_type, callback)))
        except Exception:
            self.close()
            raise

    def active(self):
        doc = Gui.activeDocument()
        return (self.panel.point_command is self.command and App.ActiveDocument == self.command.document
                and doc is not None and doc.activeView() == self.view)

    def point(self, screen):
        snapper = Gui.Snapper
        if self.drawing_cursor is not None:
            point = self.drawing_cursor.point(screen)
            if self.perpendicular is not None:
                return self.perpendicular.resolve(screen, point, self.drawing_cursor.snap_point)
            return point
        if self.face_preview is not None:
            base, normal = self.command.last_point, self.command.normal
            snap = self.snap_target(screen, self.move_snaps)
            if snap is not None:
                return base + normal * (snap - base).dot(normal)
            return point_on_normal(self, screen, base, normal)
        if self.extrusion_preview is not None:
            return point_on_normal(self, screen, self.command.last_point, self.command.normal)
        if self.box_snaps is not None:
            return self.box_point(screen)
        if isinstance(self.command, GizmoOriginPoints):
            point = self.move_snaps.resolve(screen, None)
            return point if point is not None else self.move_snaps.source_point(screen)
        if self.ghost is not None or self.scale_preview is not None:
            point = self.move_point(screen)
            if self.perpendicular is not None:
                if self.face_hint is not None and self.snapped_point is not None and not self.perpendicular.locked:
                    # A concrete anchor under the cursor supersedes automatic
                    # midpoint tracking; an explicit P constraint still wins.
                    self.perpendicular.sync_base()
                    self.perpendicular.highlight(False)
                    return point
                return self.perpendicular.resolve(screen, point, self.snapped_point)
            return point
        if is_xray(self.view) and snapper.isEnabled("Lock"):
            if self.xray_snaps is None:
                self.xray_snaps = MoveSnaps(self.view, self.command.document, ())
            point = self.xray_snaps.resolve_target(screen)
            if point is None:
                point = self.draft_point(screen, self.xray_snaps, xray=True)
            else:
                self.clear_native_marker()
                point = snapper.toWP(point)
        else:
            if self.xray_snaps is not None:
                self.xray_snaps.close()
                self.xray_snaps = None
                self.clear_native_marker()
            if snapper.isEnabled("Lock"):
                self.native_marker = True
                point = snapper.snap(screen, lastpoint=self.command.last_point, noTracker=True)
            else:
                self.clear_native_marker()
                point = snapper.getApparentPoint(*screen)
        if point is not None and self.command.project_to_xy:
            point = App.Vector(point.x, point.y, 0)
        return ortho_mode.constrain(self.command, point)

    def clear_native_marker(self):
        if self.native_marker:
            snapper = Gui.Snapper
            for tracker in (snapper.tracker, snapper.trackLine):
                if tracker is not None:
                    tracker.off()
            snapper.setCursor()
            self.native_marker = False

    def draft_point(self, screen, grips, xray, include_hit=None):
        snapper = Gui.Snapper
        self.native_marker = True
        if xray:
            point = xray_draft.snap(self.view, screen, self.command.last_point, include_hit)
            if point is not None and acquired_draft_snap(xray):
                grips.show_native(point, snapper.cursorMode)
            return point
        return snapper.snap(screen, lastpoint=self.command.last_point, noTracker=True)

    def snap_target(self, screen, grips):
        point = grips.resolve_target(screen)
        if point is None and Gui.Snapper.isEnabled("Lock"):
            xray = is_xray(self.view)
            point = self.draft_point(screen, grips, xray)
            return point if acquired_draft_snap(xray) else None
        self.clear_native_marker()
        return point

    def move_point(self, screen, *, drag_origin=None):
        base = self.command.last_point
        self.snapped_point = None
        axis = getattr(self.command, "axis", None)
        if self.scale_preview is not None and base is not None and self.move_snaps.names:
            # The pivot belongs to the source. Subsequent reference or target
            # points can snap to either the source or the surrounding model.
            self.move_snaps.close()
            self.move_snaps = MoveSnaps(self.view, self.command.document, ())
        target = self.move_snaps.resolve(screen, base)
        kind = self.move_snaps.winner_kind
        snapper = Gui.Snapper
        if target is None and self.move_snaps.allows_native(screen, base):
            xray = is_xray(self.view)
            point = self.draft_point(screen, self.move_snaps, xray,
                                     lambda hit: self.move_snaps.accepts_hit(hit, base is None))
            if point is not None and acquired_draft_snap(xray):
                target, kind = point, snapper.cursorMode
        else:
            self.clear_native_marker()
        if self.face_hint is not None:
            self.face_hint.update(screen, kind)
        if target is not None:
            self.snapped_point = target
            if axis is not None or isinstance(self.command, editing.EdgeMovePoints):
                return base + self.command.displacement(target)
            if self.face_hint is not None and base is not None:
                return self.command.target.snap_destination(base, target)
            return target
        if axis is not None:
            point = self.axis_point(screen, base, axis)
            return point if drag_origin is None else base + (point - drag_origin)
        if isinstance(self.command, editing.EdgeMovePoints):
            point = self.edge_plane_point(screen)
            if drag_origin is not None:
                point = base + (point - drag_origin)
            return base + self.command.displacement(point)
        if base is None:
            point = self.move_snaps.source_point(screen)
            return point if point is not None else snapper.getApparentPoint(*screen)
        if self.scale_preview is not None:
            point, ray = self.mouse_ray(screen)
            normal = self.view.getViewDirection()
            return point + ray * ((base - point).dot(normal) / ray.dot(normal))
        return ortho_mode.constrain(self.command, self.free_move_point(screen))

    def mouse_ray(self, screen):
        point = self.view.getPoint(*screen)
        if self.view.getCameraType() == "Perspective":
            eye = App.Vector(*self.view.getCameraNode().position.getValue().getValue())
            direction = point - eye
            return point, direction / direction.Length
        return point, self.view.getViewDirection()

    def axis_point(self, screen, base, axis):
        point, ray = self.mouse_ray(screen)
        across = axis - ray * axis.dot(ray)
        if across.Length < 0.14:
            # The axis is seen end-on. Use the same on-screen scale for a vertical drag.
            origin_y = self.view.getPointOnScreen(base)[1]
            scale = (self.view.getPoint(screen[0], screen[1] + 1) - point).Length
            distance = (screen[1] - origin_y) * scale
        else:
            distance = (point - base).dot(across) / across.dot(across)
        return base + axis * distance

    def hit_face_normal(self, hit):
        """Return the perpendicular world axis of a planar face, if it has one."""
        if not hit.get("Component", "").startswith("Face"):
            return None
        obj = hit.get("ParentObject") or self.command.document.getObject(hit["Object"])
        if obj is None:
            return None
        try:
            face = Part.getShape(obj, hit.get("SubName") or hit["Component"], needSubElement=True)
            if isinstance(face, Part.Face) and isinstance(face.Surface, Part.Plane):
                normal = face.normalAt(0, 0)
                return next((i for i in range(3) if abs(normal[i]) > 1 - 1e-8), None)
        except (ValueError, RuntimeError, Part.OCCError):
            pass
        return None

    def box_point(self, screen):
        command = self.command
        start = command.last_point
        snapper = Gui.Snapper
        target = self.box_snaps.resolve_target(screen)
        xray = is_xray(self.view)
        hit = self.box_snaps.winner_hit if xray and target is not None else None
        hit = hit or self.view.getObjectInfo(screen) or {}
        grid_point = None
        if target is None and snapper.isEnabled("Lock"):
            snapped = self.draft_point(screen, self.box_snaps, xray)
            if snapper.cursorMode == "grid":
                grid_point = snapped
                if xray and snapped is not None:
                    hit = {}
            elif snapped is not None and acquired_draft_snap(xray):
                target = snapped
                if xray and snapper.snapInfo:
                    hit = snapper.snapInfo
        else:
            self.clear_native_marker()
        if target is None and hit.get("Object"):
            target = App.Vector(hit["x"], hit["y"], hit["z"])
        if start is None:
            normal = 2 if xray and grid_point is not None else self.hit_face_normal(hit)
            direction = self.view.getViewDirection()
            # Prefer XY in an isometric view; in an elevation use the plane facing the viewer.
            command.preferred_normal = normal if normal is not None else max(
                (2, 1, 0), key=lambda i: round(abs(direction[i]), 5))
            command.orient_box()
            if target is not None:
                return target
            normal = command.box_axes[2]
            if grid_point is not None and normal == 2:
                return grid_point
            return self.plane_point(screen, App.Vector(), normal)
        if target is not None and not command.sides and not command.box_plane_locked:
            previous_axes = command.box_axes
            command.orient_box(target, self.hit_face_normal(hit))
            if previous_axes != command.box_axes:
                self.panel.update_prompt()
        normal = command.box_axes[2]
        axis = App.Vector(*(int(i == normal) for i in range(3)))
        if len(command.sides) == 2:
            corner = command.box_corner()
            if target is not None and abs(target[normal] - start[normal]) > TOLERANCE:
                return corner + axis * (target[normal] - start[normal])
            return self.axis_point(screen, corner, axis)
        if target is None and normal == 2:
            target = grid_point
        if target is not None:
            return target + axis * (start[normal] - target[normal])
        return self.plane_point(screen, start, normal)

    def plane_point(self, screen, origin, normal):
        point, ray = self.mouse_ray(screen)
        if abs(ray[normal]) < 1e-6:
            coords = list(point)
            coords[normal] = origin[normal]
            return App.Vector(*coords)
        return point + ray * ((origin[normal] - point[normal]) / ray[normal])

    def free_move_point(self, screen):
        base = self.command.last_point
        point, ray = self.mouse_ray(screen)
        # Use the horizontal plane through the grip, or the screen plane in an elevation.
        normal = App.Vector(0, 0, 1) if abs(ray.z) > 0.05 else self.view.getViewDirection()
        return point + ray * ((base - point).dot(normal) / ray.dot(normal))

    def edge_plane_point(self, screen):
        point, ray = self.mouse_ray(screen)
        normal = self.view.getViewDirection()
        return point + ray * ((self.command.last_point - point).dot(normal) / ray.dot(normal))

    def press_move(self, screen):
        if isinstance(self.command, editing.MovePoints) and self.command.target is not None:
            tool = getattr(Gui.activeWorkbench(), "cartesian", None)
            if tool is not None and tool.view == self.view:
                axis = tool.axis_at_screen(screen, preserve_origin=self.command.last_point is None)
                if axis is not None:
                    return axis
        return True

    def perpendicular_key(self, event):
        if (self.perpendicular is None or self.command.last_point is None or
                event.key() != QtCore.Qt.Key.Key_P or event.text().upper() != "P" or
                self.panel.entry.text() or event.modifiers() not in
                (QtCore.Qt.KeyboardModifier.NoModifier, QtCore.Qt.KeyboardModifier.ShiftModifier)):
            return False
        self.perpendicular.begin_pick()
        if self.face_hint is not None:
            self.face_hint.hide()
        self.panel.entry.setFocus()
        return True

    def color_guide(self, active):
        self.preview_color.rgb.setValue(*((1.0, 0.84, 0.05) if active else (0.25, 0.70, 0.95)))
        self.preview_style.linePattern = 0xFFFF if active else 0xCCCC
        self.preview_style.lineWidth = 2.5 if active else 1.5
        self.guide_switch.whichChild = 1 if active else 0

    def show_extrusion_height(self, text):
        if text.strip():
            try:
                height = self.command.parse_height(text)
            except ValueError:
                height = 0.0  # An incomplete number has no solid to display yet.
        else:
            height = self.mouse_height
            self.panel.entry.setPlaceholderText(f"EXTRUDE · {height:+.7g} mm · Clic per confermare oppure digita l’altezza")
        self.extrusion_preview.update(height)

    def hover_move(self, screen):
        if self.perpendicular is not None and self.perpendicular.picking:
            return
        if self.drawing_cursor is not None:
            if self.move_clicks.canvas.hasFocus():
                self.panel.entry.setFocus()
            self.drawing_cursor.hover(screen)
            return
        point = self.point(screen)
        if isinstance(self.command, GizmoOriginPoints):
            self.command.hover(point)
            return
        if point is not None and self.command.last_point is not None:
            if self.extrusion_preview is not None:
                self.mouse_height = self.command.height_at(point)
                if self.move_clicks.canvas.hasFocus():
                    self.panel.entry.setFocus()
                if not self.panel.entry.text().strip():
                    self.show_extrusion_height("")
                return
            if self.scale_preview is not None:
                factor = self.command.factor_at(point)
                self.scale_preview.scale(self.command.last_point, factor)
                self.show_preview(self.command.preview(point))
                if factor is None:
                    self.panel.update_prompt()
                else:
                    self.panel.entry.setPlaceholderText(f"SCALE · ×{factor:.5g} · Clic per confermare, digita un fattore o R per riferimento")
                return
            if self.box_snaps is not None:
                self.dimensions.move(point)
                return
            if self.face_preview is not None:
                delta = point - self.command.last_point
                self.face_preview.update(delta)
                self.show_preview((self.command.last_point, point))
                self.panel.entry.setPlaceholderText(f"PRESSPULL · {delta.dot(self.command.normal):+g} mm · Clicca o digita la distanza")
                return
            self.command.aim(point)
            self.ghost.update(point - self.command.last_point)
            self.show_preview(self.command.preview(point))

    def release_move(self, screen, _):
        guide = self.perpendicular
        if guide is not None and guide.picking:
            try:
                guide.pick(screen)
            except (ValueError, RuntimeError, Part.OCCError) as error:
                self.panel.report(str(error))
            self.panel.entry.setFocus()
            return
        if guide is not None and self.command.last_point is None:
            point = self.point(screen)
            if point is not None:
                self.panel.accept_click(self, point)
                if self.active() and self.command.last_point is not None:
                    guide.acquire_midpoint(screen)
            return
        if self.drawing_cursor is not None:
            self.drawing_cursor.click(screen)
            return
        if self.extrusion_preview is not None and self.panel.entry.text().strip():
            self.panel.entry.setFocus()
            self.panel.submit()
            return
        point = self.point(screen)
        if point is not None:
            if self.box_snaps is not None and self.command.last_point is not None:
                self.dimensions.move(point)
                self.dimensions.submit()
            else:
                self.panel.accept_click(self, point)

    def click(self, callback):
        event = callback.getEvent()
        if (event.getButton() != coin.SoMouseButtonEvent.BUTTON1 or event.getState() != coin.SoButtonEvent.DOWN
                or QtWidgets.QApplication.mouseButtons() & NAVIGATION_BUTTONS or not self.active()):
            return
        point = self.point(tuple(event.getPosition().getValue()))
        if point is not None:
            callback.setHandled()
            if self.dimensions and self.dimensions.frame is not None:
                self.dimensions.move(point)
                QtCore.QTimer.singleShot(0, lambda: self.dimensions.submit() if self.active() else None)
                return
            QtCore.QTimer.singleShot(0, lambda: self.panel.accept_click(self, point))

    def move(self, callback):
        if not (QtWidgets.QApplication.mouseButtons() & NAVIGATION_BUTTONS) and self.active():
            point = self.point(tuple(callback.getEvent().getPosition().getValue()))
            if point is not None:
                self.show_preview(self.command.preview(point))
                if self.dimensions and self.command.last_point is not None:
                    self.dimensions.move(point)

    def key(self, callback):
        event = callback.getEvent()
        if (event.getState() == coin.SoButtonEvent.DOWN
                and event.getKey() == coin.SoKeyboardEvent.ESCAPE and self.active()):
            callback.setHandled()
            QtCore.QTimer.singleShot(0, lambda: self.panel.cancel() if self.active() else None)

    def show_preview(self, points=()):
        if points:
            self.vertices.point.setValues(0, len(points), [(p.x, p.y, p.z) for p in points])
        if self.base_face is not None:
            self.base_face.numVertices = 4 if len(points) == 5 else 0
        self.polyline.numVertices.setValue(len(points))

    def show_paths(self, paths):
        paths = [path for path in paths if len(path) >= 2]
        points = [tuple(point) for path in paths for point in path]
        if points:
            self.vertices.point.setValues(0, len(points), points)
        self.polyline.numVertices.setNum(len(paths))
        if paths:
            self.polyline.numVertices.setValues(0, len(paths), [len(path) for path in paths])

    def close(self):
        if self.drawing_cursor is not None:
            self.drawing_cursor.close()
        if self.face_hint is not None:
            self.face_hint.close()
        if self.dimensions:
            self.dimensions.close()
        for event_type, handle in self.callbacks:
            try:
                self.view.removeEventCallbackPivy(event_type, handle)
            except (ReferenceError, RuntimeError):
                pass  # The associated view may already have closed.
        self.callbacks.clear()
        if self.move_clicks is not None:
            self.move_clicks.close()
        if self.move_snaps is not None:
            self.move_snaps.close()
        if self.box_snaps is not None:
            self.box_snaps.close()
        if self.xray_snaps is not None:
            self.xray_snaps.close()
        if self.ghost is not None:
            self.ghost.close()
        if self.face_preview is not None:
            self.face_preview.close()
        if self.extrusion_preview is not None:
            self.extrusion_preview.close()
        if self.scale_preview is not None:
            self.scale_preview.close()
        self.scene.removeChild(self.preview)
        Gui.Snapper.off()


class SelectionInput:
    """Use FreeCAD's normal selection while accepting Enter and Escape in the view."""

    @property
    def prompt(self):
        if self.mode == "MOVE" and self.panel.selection_filter.currentData() == "Face":
            return "MOVE facce · Clicca una faccia o uno dei suoi snap · Per più pareti usa Alt+clic e Invio"
        if self.mode == "MOVE" and self.panel.selection_filter.currentData() == "Edge":
            return "MOVE spigolo · Seleziona un solo spigolo del solido e premi Invio"
        if self.slice_plane is not None:
            return f"SLICE · Piano {self.slice_plane} · Seleziona il solido e premi Invio"
        return SELECTION_PROMPTS[self.mode]

    def __init__(self, panel, mode, document, view, base_name=None):
        self.panel = panel
        self.mode = mode
        self.document = document
        self.view = view
        self.base_name = base_name
        self.slice_plane = None
        self.callbacks = []
        self.hover_name = None
        self.face_hit = None
        self.face_hint = None
        self.move_snaps = None
        self.xray_snaps = None
        self.native_grip = False
        self.move_clicks = None
        self.watching_selection = False
        self.picked_point = None
        try:
            if mode == "MOVE" and panel.selection_filter.currentData() != "Edge":
                self.move_clicks = ViewportMouse(self)
            elif mode in ("presspull", "scale", "edit"):
                Gui.Selection.addObserver(self)
                self.watching_selection = True
            self.listen(coin.SoKeyboardEvent, self.key)
            if mode == "quick":
                self.listen(coin.SoLocation2Event, self.move)
                self.listen(coin.SoMouseButtonEvent, self.click)
        except Exception:
            self.close()
            raise

    def listen(self, event_type, callback):
        type_id = event_type.getClassTypeId()
        self.callbacks.append((type_id, self.view.addEventCallbackPivy(type_id, callback)))

    def active(self):
        doc = Gui.activeDocument()
        return (self.panel.selection is self and App.ActiveDocument == self.document
                and doc is not None and doc.activeView() == self.view)

    def addSelection(self, doc, name, sub, point):
        if self.active() and doc == self.document.Name:
            self.picked_point = App.Vector(*point) if point is not None else None
            QtCore.QTimer.singleShot(0, lambda: self.panel.confirm_selection() if self.active() else None)

    def key(self, callback):
        event = callback.getEvent()
        if event.getState() != coin.SoButtonEvent.DOWN or not self.active():
            return
        key = event.getKey()
        if key == coin.SoKeyboardEvent.RETURN:
            action = self.panel.confirm_selection
        elif key == coin.SoKeyboardEvent.ESCAPE:
            action = self.panel.cancel
        else:
            return
        callback.setHandled()
        QtCore.QTimer.singleShot(0, lambda: action() if self.active() else None)

    def value_at(self, event):
        hits = self.view.getObjectsInfo(tuple(event.getPosition().getValue())) or ()
        for hit in hits:
            component = hit.get("Component", "")
            if not component.startswith(("Edge", "Face")):
                continue
            obj = self.document.getObject(hit.get("Object", ""))
            if obj is not None:
                try:
                    value = quick_measure(Part.getShape(obj, component, needSubElement=True))
                except (Part.OCCError, RuntimeError):
                    continue
                if value:
                    return value
        return ""

    def move(self, callback):
        if not (QtWidgets.QApplication.mouseButtons() & NAVIGATION_BUTTONS) and self.active():
            value = self.value_at(callback.getEvent())
            self.panel.entry.setPlaceholderText(value or SELECTION_PROMPTS["quick"])

    def hover_move(self, screen):
        self.press_move(screen)

    def move_hit_object(self, hit):
        if not hit or not hit.get("Object"):
            return None
        obj = self.document.getObject(hit["Object"])
        root = hit.get("ParentObject") or obj
        if root is None:
            return None
        if self.panel.selection_filter.currentData():
            return obj
        path = hit.get("SubName") or hit.get("Component", "")
        owner = selection_owner(root, path, whole_bodies=True)
        return owner if owner.Document == self.document else None

    def face_grip(self, screen):
        # Once the pointer has identified a wall, its circular centre remains
        # acquirable even if the ray through the centre hits empty space.
        if self.face_hit is not None:
            point = self.move_snaps.resolve(screen, None)
            self.face_hint.update(screen, self.move_snaps.winner_kind)
            if point is not None:
                return dict(self.face_hit, x=point.x, y=point.y, z=point.z)
        for hit in self.view.getObjectsInfo(screen) or ():
            root = hit.get("ParentObject") or self.document.getObject(hit.get("Object", ""))
            path = hit.get("SubName") or hit.get("Component", "")
            if (root is None or not getattr(root.ViewObject, "Selectable", True)
                    or not self.panel.selection_filter.allow(self.document, root, path)):
                continue
            key = root.Name, path
            if key == self.hover_name:
                return hit
            self.clear_hover()
            if not Gui.Snapper.isEnabled("Lock"):
                return hit
            try:
                target = target_from_hit(self.document, hit)
            except (ValueError, RuntimeError, Part.OCCError):
                return hit  # Let the click report an unsupported face.
            self.move_snaps = MoveSnaps(self.view, self.document, [target.source.Name], face_target=target)
            self.hover_name, self.face_hit = key, hit
            if self.face_hint is None:
                self.face_hint = FaceSnapHint(self.view, self.move_clicks.canvas)
            self.move_snaps.on_clear = self.face_hint.hide
            point = self.move_snaps.resolve(screen, None)
            self.face_hint.update(screen, self.move_snaps.winner_kind)
            return dict(hit, x=point.x, y=point.y, z=point.z) if point is not None else hit
        # Retain this face for acquisition across a hole. Clear its markers
        # when the cursor no longer lies in its screen-space bounds.
        if self.face_hit is not None:
            box = self.move_snaps.face_target.world_faces[0].BoundBox
            points = [self.view.getPointOnScreen(box.getPoint(i)) for i in range(8)]
            if (min(p[0] for p in points) <= screen[0] <= max(p[0] for p in points)
                    and min(p[1] for p in points) <= screen[1] <= max(p[1] for p in points)):
                return None
        self.clear_hover()
        return None

    def press_move(self, screen):
        if self.panel.selection_filter.currentData() == "Face":
            self.clear_xray()
            return self.face_grip(screen)
        if self.face_hit is not None:
            self.clear_hover()
        if is_xray(self.view):
            self.clear_hover()
            return self.xray_grip(screen)
        self.clear_xray()
        hit = self.view.getObjectInfo(screen) or {}
        obj = self.move_hit_object(hit)
        component = hit.get("Component", "")
        gate = self.panel.selection_filter
        if obj is not None and (not hasattr(obj, "Placement")
                or not getattr(obj.ViewObject, "Selectable", True)
                or (gate.currentData() and not gate.allow(self.document, obj, component))):
            obj = None
        if obj is not None and obj.Name != self.hover_name:
            self.clear_hover()
            self.hover_name = obj.Name
            self.move_snaps = MoveSnaps(self.view, self.document, [obj.Name])
        if self.move_snaps is not None:
            snap = self.move_snaps.resolve(screen, None)
            if snap is not None and (obj is not None or not gate.currentData()):
                return self.hover_name, component, snap
        if obj is not None:
            return obj.Name, component, App.Vector(hit["x"], hit["y"], hit["z"])
        return None

    def xray_grip(self, screen):
        if self.xray_snaps is None:
            self.xray_snaps = MoveSnaps(self.view, self.document, ())
        gate = self.panel.selection_filter

        def selectable(hit):
            obj = self.move_hit_object(hit)
            return (obj is not None and hasattr(obj, "Placement")
                    and getattr(obj.ViewObject, "Selectable", True)
                    and (not gate.currentData() or gate.allow(self.document, obj, hit.get("Component", ""))))

        target = self.xray_snaps.resolve_target(screen, component_filter=gate.currentData() or "")
        hit = self.xray_snaps.winner_hit
        snapper = Gui.Snapper
        if (target is None and snapper.isEnabled("Lock") and
                any(snapper.isEnabled(mode) for mode in ("Intersection", "Near", "Angle", "Special"))):
            point = xray_draft.snap(self.view, screen, None, selectable)
            self.native_grip = True
            if point is not None and snapper.snapInfo and acquired_draft_snap(True):
                target, hit = point, snapper.snapInfo
                self.xray_snaps.show_native(target, snapper.cursorMode)
        elif self.native_grip:
            self.clear_grip_marker()
        if target is not None and hit and selectable(hit):
            return self.move_hit_object(hit).Name, hit.get("Component", ""), target
        for hit in self.view.getObjectsInfo(screen) or ():
            if selectable(hit):
                return self.move_hit_object(hit).Name, hit.get("Component", ""), App.Vector(hit["x"], hit["y"], hit["z"])
        return None

    def clear_grip_marker(self):
        snapper = Gui.Snapper
        if snapper.tracker is not None:
            snapper.tracker.off()
        snapper.setCursor()
        self.native_grip = False

    def clear_xray(self):
        if self.xray_snaps is not None:
            self.xray_snaps.close()
            self.xray_snaps = None
        if self.native_grip:
            self.clear_grip_marker()

    def release_move(self, screen, grip):
        if self.panel.selection_filter.currentData() == "Face":
            if isinstance(grip, dict):
                self.panel.grab_face(self, grip)
        elif not isinstance(grip, dict):
            self.panel.grab_move(self, *grip, screen=screen)

    def clear_hover(self):
        if self.move_snaps is not None:
            self.move_snaps.close()
        self.hover_name = self.move_snaps = None
        self.face_hit = None
        if self.face_hint is not None:
            self.face_hint.hide()

    def click(self, callback):
        event = callback.getEvent()
        if (event.getButton() != coin.SoMouseButtonEvent.BUTTON1
                or QtWidgets.QApplication.mouseButtons() & NAVIGATION_BUTTONS or not self.active()):
            return
        if event.getState() == coin.SoButtonEvent.DOWN:
            value = self.value_at(event)
            if value:
                callback.setHandled()
                self.panel.report(value)

    def close(self):
        if self.watching_selection:
            Gui.Selection.removeObserver(self)
            self.watching_selection = False
        self.clear_hover()
        self.clear_xray()
        if self.face_hint is not None:
            self.face_hint.close()
        if self.move_clicks is not None:
            self.move_clicks.close()
        for event_type, handle in self.callbacks:
            try:
                self.view.removeEventCallbackPivy(event_type, handle)
            except (ReferenceError, RuntimeError):
                pass  # The associated view may already have closed.
        self.callbacks.clear()


class CommandPanel(QtWidgets.QDockWidget):
    def __init__(self, parent):
        super().__init__("Riga di comando", parent)
        self.setObjectName("CadLineCommandPanel")
        self.point_command = None
        self.pointer = None
        self.selection = None
        self.fillet = None
        self.edit_dialog = None
        self.measure_menu = False
        self.measure_view = None
        self.last_command = None
        self.dwg = DwgImport(self)
        self.dwg.message.connect(self.report)
        self.dwg.opened.connect(self.focus_on_drawing)

        contents = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(contents)
        layout.setContentsMargins(8, 4, 8, 6)
        layout.setSpacing(4)
        self.history = QtWidgets.QPlainTextEdit(readOnly=True, maximumBlockCount=80)
        self.history.setAccessibleName("Cronologia comandi")
        self.history.setFixedHeight(self.history.fontMetrics().lineSpacing() * 3 + 12)
        self.entry = QtWidgets.QLineEdit()
        self.entry.setAccessibleName("Riga di comando")
        self.entry.returnPressed.connect(self.submit)
        self.entry.textEdited.connect(self.edited_height)
        self.entry.installEventFilter(self)
        layout.addWidget(self.history)
        self.selection_filter = selection_filter
        layout.addWidget(self.entry)
        self.setWidget(contents)
        self.update_prompt()
        mdi = parent.findChild(QtWidgets.QMdiArea)
        if mdi is not None:
            mdi.subWindowActivated.connect(self.check_command_view)

    def check_command_view(self, *_):
        measurement = self.measure_view
        if measurement is not None:
            QtCore.QTimer.singleShot(0, lambda: self.cancel() if
                                     self.measure_view is measurement and
                                     Gui.getMainWindow().getActiveWindow() != measurement.view else None)
        stage = self.pointer or self.selection
        if stage is not None and (stage.move_clicks is not None or getattr(stage, "box_snaps", None) is not None
                                  or getattr(stage, "mode", None) in ("extrude", "presspull", "scale", "3DROTATE", "slice",
                                                                     "slice_region", "slice_solid", "copyface", "explode", "edit")):
            QtCore.QTimer.singleShot(0, lambda: self.cancel() if
                                     stage in (self.pointer, self.selection) and not stage.active() else None)

    def grab_move(self, stage, name, component, point, screen):
        obj = stage.document.getObject(name)
        if obj is None:
            return
        if self.selection_filter.currentData():
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(obj, component)
            moving = [obj]
        else:
            moving = group_pick_members(obj)
            if not moving:
                return
            Gui.Selection.clearSelection()
            for member in moving:
                Gui.Selection.addSelection(member)
        self.stop_input()
        self.start_points(editing.MovePoints(stage.document, [member.Name for member in moving], base=point))
        self.pointer.perpendicular.acquire_midpoint(screen)
        self.entry.setFocus()

    def grab_face(self, stage, hit):
        try:
            target = target_from_hit(stage.document, hit)
            root = hit.get("ParentObject") or stage.document.getObject(hit["Object"])
            path = hit.get("SubName") or hit["Component"]
            point = App.Vector(hit["x"], hit["y"], hit["z"])
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(stage.document.Name, root.Name, path, *point)
            self.stop_input()
            self.start_points(editing.MovePoints(stage.document, base=point, target=target))
            self.entry.setFocus()
        except (ValueError, RuntimeError, Part.OCCError) as error:
            self.report(str(error))

    def start_axis_move(self, axis, drag_from=None, *, base=None):
        try:
            self.require_document()
            document = App.ActiveDocument
            current = self.point_command
            if isinstance(current, editing.MovePoints) and current.target is not None:
                target = current.target
                base = current.last_point if current.last_point is not None else target.center
                command = type(current)(document, base=base, axis=axis, target=target)
            elif self.selection_filter.currentData() == "Face":
                target = face_targets(document)
                command = editing.MovePoints(document, base=target.center if base is None else base,
                                             axis=axis, target=target)
            elif self.selection_filter.currentData() == "Edge":
                target = edge_target(document)
                if axis is not None and max(range(3), key=lambda i: abs(axis[i])) not in target.axes:
                    raise ValueError("Scegli una freccia compatibile con le facce dello spigolo.")
                command = editing.EdgeMovePoints(document, base=target.center if base is None else base,
                                                 axis=axis, target=target)
            else:
                objects = selected_objects(document, whole_bodies=True)
                if base is None:
                    base = selection_center(objects)
                if base is None or not objects:
                    return
                command = editing.MovePoints(document, [obj.Name for obj in objects], base=base, axis=axis)
            self.stop_input()
            self.show()
            self.start_points(command)
            if drag_from is not None:
                self.pointer.move_clicks.begin_axis_drag(drag_from)
            self.last_command = "MOVE"
            self.entry.setFocus()
        except (ValueError, RuntimeError, Part.OCCError) as error:
            self.report(str(error))

    def report(self, text):
        self.history.appendPlainText(text)

    def delete_faces(self):
        if self.selection_filter.currentData() != "Face":
            return
        try:
            self.require_document()
            if (self.point_command or self.selection or self.fillet or self.measure_menu
                    or Gui.activeDocument().getInEdit() or Gui.Control.activeDialog()):
                raise ValueError("Completa il comando in corso oppure esci con Esc per eliminare le facce.")
            results = delete_selected_faces(App.ActiveDocument)
            Gui.Selection.clearSelection()
            self.report(f"Elimina facce · Oggetti modificati: {len(results)}")
        except (ValueError, RuntimeError, Part.OCCError) as error:
            self.report(str(error))

    def edited_height(self, text):
        if self.pointer is not None and self.pointer.extrusion_preview is not None:
            self.pointer.show_extrusion_height(text)

    def update_prompt(self):
        text = BASE_PROMPT
        if self.point_command:
            guide = self.pointer.perpendicular if self.pointer is not None else None
            text = guide.prompt() if guide is not None else self.point_command.prompt
        elif self.selection:
            text = self.selection.prompt
        elif self.fillet:
            text = fillet_radius.prompt("FILLET")
        elif self.measure_menu:
            text = MEASURE_PROMPT
        self.entry.setPlaceholderText(text)

    def submit(self):
        text = self.entry.text().strip()
        if isinstance(self.point_command, ExtrusionPoints):
            self.entry.selectAll()  # An invalid height stays available for correction.
        else:
            self.entry.clear()
        if text:
            self.report(f"> {text}")
        try:
            if self.point_command:
                if App.ActiveDocument != self.point_command.document:
                    self.stop_input()
                    raise ValueError("Il documento attivo è cambiato. Ripeti il comando.")
                guide = self.pointer.perpendicular
                completed = guide.feed(text) if guide is not None else self.point_command.feed(text)
                if completed is not None:
                    self.advance(completed)
                return
            if self.selection:
                if text:
                    if self.selection.mode in SLICE_SELECTION_MODES:
                        plane = slicing.plane_name(text)
                        if plane is not None:
                            self.choose_slice_plane(self.selection, plane)
                            return
                    raise ValueError("Completa la selezione con Invio oppure esci con Esc.")
                self.confirm_selection()
                return
            if self.fillet:
                self.finish_fillet(text)
                return
            if self.measure_menu:
                self.start_measure(text or "D")
                return
            command, _, argument = text.partition(" ")
            command = command.upper() or self.last_command
            if "=" in text and text.partition("=")[0].strip().upper() == "SELECTIONCYCLING":
                command, argument = "SELECTIONCYCLING", text.partition("=")[2].strip()
            if command in ALIASES or command in PRIMITIVE_ALIASES or command == "POLYSOLID":
                if argument:
                    raise ValueError("Premi Invio dopo il nome del comando, poi immetti i punti.")
                self.start_drawing(ALIASES.get(command, PRIMITIVE_ALIASES.get(command, command)))
            elif command in ("DWG", "OPENDWG", "DXF", "OPENDXF"):
                self.open_dwg(argument.strip().strip('"'))
            elif command in ("EXPORTDXF", "DXFOUT"):
                self.export_dxf(argument.strip().strip('"'))
            elif command == "SELECTIONCYCLING":
                if argument.strip():
                    mode = selection_cycling.set_mode(argument)
                    self.report(f"SELECTIONCYCLING = {mode}")
                else:
                    self.report(f"SELECTIONCYCLING = {selection_cycling.mode()} · Digita 2 per l’elenco o 0 per disattivarlo.")
                    self.entry.setText("SELECTIONCYCLING ")
                    self.entry.setFocus()
            elif command in ("GROUP", "UNGROUP"):
                option = argument.strip().upper()
                if command == "GROUP" and option in ("ON", "OFF"):
                    group_mode.set_enabled(option == "ON")
                    self.report("GROUP · " + option)
                elif option:
                    raise ValueError(f"Premi Invio dopo {command} per selezionare gli oggetti.")
                else:
                    self.start_with_preselection(command, command.lower())
            elif command in ("REG", "REGION"):
                if argument:
                    raise ValueError("Premi Invio dopo REGION, poi seleziona i contorni.")
                self.start_selection("region")
                self.last_command = "REGION"
            elif command in ("EXT", "EXTRUDE"):
                if argument:
                    raise ValueError("Premi Invio dopo EXTRUDE, poi inserisci l'altezza quando richiesta.")
                self.start_with_preselection("EXTRUDE", "extrude")
            elif command == "SLICE" and argument.strip():
                plane = slicing.plane_name(argument)
                if plane is None:
                    raise ValueError("Usa SLICE seguito da XY, XZ o YZ per scegliere il piano.")
                self.start_selection("slice")
                self.last_command = "SLICE"
                self.choose_slice_plane(self.selection, plane)
            elif command in ("EDIT", "PRESSPULL", "3DROTATE", "SLICE", "SCALE", "SC", "COPYFACE", "EXPLODE", "X"):
                if command == "SC":
                    command = "SCALE"
                elif command == "X":
                    command = "EXPLODE"
                if argument:
                    raise ValueError(f"Premi Invio dopo {command}, poi segui i prompt.")
                mode = "3DROTATE" if command == "3DROTATE" else command.lower()
                self.start_with_preselection(command, mode)
            elif command in ("SU", "SUBTRACT"):
                if argument:
                    raise ValueError("Premi Invio dopo SUBTRACT, poi seleziona i solidi.")
                self.start_subtraction()
            elif command in editing.COMMANDS:
                editing.start(self, command, argument)
            elif command in ("MEA", "MEASUREGEOM"):
                self.require_document()
                self.last_command = "MEA"
                if argument.strip():
                    self.start_measure(argument)
                else:
                    self.begin_measure_view()
                    self.measure_menu = True
                    self.update_prompt()
                    self.report(MEASURE_PROMPT)
            elif command:
                raise ValueError(f"Comando sconosciuto: {command}. {BASE_PROMPT}")
        except (ValueError, RuntimeError, Part.OCCError) as error:
            self.report(str(error))

    def start_drawing(self, command):
        if self.dwg.busy:
            raise ValueError("Attendi il completamento dell'apertura DWG/DXF.")
        if App.ActiveDocument is None:
            App.newDocument()
            view = Gui.activeDocument().activeView()
            if command in PRIMITIVE_NAMES:
                view.viewAxonometric()
            else:
                view.viewTop()
        if command == "CIRCLE":
            drawing = CirclePoints(App.ActiveDocument)
            try:
                circle_preselection(drawing)
            except (ValueError, RuntimeError, Part.OCCError) as error:
                self.report(str(error))
        elif command in PRIMITIVE_ALIASES:
            drawing = PrimitivePoints(command, App.ActiveDocument)
        elif command == "POLYSOLID":
            drawing = PolySolidPoints(App.ActiveDocument)
        else:
            drawing = Drawing(command, App.ActiveDocument)
        self.start_points(drawing)
        self.last_command = command
        self.entry.setFocus()

    def start_points(self, point_command):
        if not isinstance(point_command, ExtrusionPoints):
            prepare_plane()
        self.point_command = point_command
        try:
            self.pointer = PointerInput(self, point_command, Gui.activeDocument().activeView())
        except Exception:
            self.stop_input()
            raise
        self.update_prompt()
        self.report(point_command.prompt)

    def require_document(self):
        if self.dwg.busy:
            raise ValueError("Attendi il completamento dell'apertura DWG/DXF.")
        if App.ActiveDocument is None or Gui.activeDocument() is None:
            raise ValueError("Apri o crea prima un disegno.")

    def begin_measure_view(self):
        if self.measure_view is None:
            self.measure_view = MeasureView(self, Gui.activeDocument().activeView())

    def start_measure(self, option):
        self.require_document()
        mode = OPTIONS.get(" ".join(option.upper().split()))
        if mode is None:
            raise ValueError(MEASURE_PROMPT)
        self.begin_measure_view()
        try:
            self.measure_menu = False
            if mode in ("distance", "angle", "polygon"):
                self.start_points(PointMeasure(mode, App.ActiveDocument))
            else:
                self.start_selection(mode)
        except Exception:
            self.stop_input()
            raise

    def start_selection(self, mode, base_name=None):
        self.require_document()
        self.selection = SelectionInput(self, mode, App.ActiveDocument, Gui.activeDocument().activeView(), base_name)
        self.update_prompt()
        self.report(self.selection.prompt)

    def start_with_preselection(self, command, mode):
        self.start_selection(mode)
        self.last_command = command
        if Gui.Selection.getSelection(App.ActiveDocument.Name):
            self.confirm_selection()

    def start_presspull(self, document):
        # Preserve the selected instance and its subobject path, including links.
        selection = Gui.Selection.getSelectionEx(document.Name, 0)
        source, face_name = presspull.face_target(selection, document)
        picked = selection[0].PickedPoints
        anchor = self.selection.picked_point
        if anchor is None and picked:
            anchor = picked[0]
        command = PressPullPoints(document, source, face_name, anchor)
        self.stop_input()
        self.start_points(command)
        self.entry.setFocus()

    def edit_object(self, document):
        objects = selected_objects(document)
        if len(objects) != 1:
            raise ValueError("EDIT · Seleziona un solo oggetto da modificare.")
        obj = objects[0]
        values = fields_for(obj)
        notice = dimension_notice(obj)
        self.stop_input()
        if not values:
            if notice:
                self.report(f"EDIT · {obj.Label} · {notice}")
            show_data_properties()
            if not notice:
                self.report(f"EDIT · {obj.Label} · Modifica le proprietà disponibili nella scheda Dati.")
            return
        dialog = EditDialog(obj, values, notice)
        self.edit_dialog = dialog
        label = obj.Label

        def finish(_):
            if self.edit_dialog is dialog:
                self.edit_dialog = None
            if dialog.applied:
                self.report(f"EDIT · Dimensioni aggiornate per {label}.")

        dialog.finished.connect(finish)
        dialog.open()

    def slice_next_operand(self, stage, obj, mode):
        stage.base_name = obj.Name
        stage.mode = mode
        Gui.Selection.clearSelection()
        self.update_prompt()
        self.report(SELECTION_PROMPTS[mode])

    def choose_slice_plane(self, stage, plane):
        if stage.document != App.ActiveDocument:
            self.stop_input()
            raise ValueError("Il documento attivo è cambiato. Ripeti SLICE.")
        if stage.mode == "slice_region" and stage.base_name:
            source = stage.document.getObject(stage.base_name)
            if source is not None:
                self.position_slice_plane(stage, source, plane)
                return
        stage.mode = "slice_solid"
        stage.base_name = None
        stage.slice_plane = plane
        self.update_prompt()
        self.confirm_selection()

    def position_slice_plane(self, stage, source, plane):
        command = slicing.SlicePlanePoints(stage.document, source, plane)
        self.stop_input()
        self.start_points(command)
        self.pointer.drawing_cursor.draw(None)
        self.entry.setFocus()

    def confirm_slice(self, stage):
        document = stage.document
        objects = selected_objects(document)
        if stage.slice_plane is not None:
            if len(objects) != 1:
                raise ValueError("Per il taglio con un piano seleziona un solo solido.")
            self.position_slice_plane(stage, objects[0], stage.slice_plane)
            return
        if len(objects) == 1 and stage.base_name:
            first = document.getObject(stage.base_name)
            if first is None:
                stage.base_name = None
                stage.mode = "slice"
                self.update_prompt()
                raise ValueError("Il primo oggetto è stato rimosso. Ripeti la selezione.")
            if objects[0] == first:
                raise ValueError(SELECTION_PROMPTS[stage.mode])
            objects.append(first)
        if len(objects) == 1:
            kind = slicing.classify(document, objects[0])
            self.slice_next_operand(stage, objects[0], "slice_region" if kind == "solid" else "slice_solid")
            return
        if len(objects) != 2:
            raise ValueError("Seleziona un solo solido e una sola regione piana.")
        operands = {slicing.classify(document, obj): obj for obj in objects}
        if "solid" not in operands or "region" not in operands:
            raise ValueError("Servono un solido e una regione piana distinta.")
        try:
            pieces = slicing.split_solid(document, operands["solid"], operands["region"])
        except (ValueError, RuntimeError, Part.OCCError):
            # Keep the solid so another cutting face can be tried immediately.
            self.slice_next_operand(stage, operands["solid"], "slice_region")
            raise
        self.stop_input()
        self.select_result(pieces)
        self.report(f"SLICE · Solidi ottenuti: {len(pieces)}")
        self.entry.setFocus()

    def start_subtraction(self):
        self.require_document()
        selection = Gui.Selection.getSelectionEx(App.ActiveDocument.Name)
        if len(selection) == 1:
            self.ask_subtraction_tools(selection[0].Object)
        else:
            self.start_selection("subtract_base")
        self.last_command = "SUBTRACT"

    def ask_subtraction_tools(self, base):
        editing.boolean_shape(base)
        self.stop_input()
        Gui.Selection.clearSelection()
        self.start_selection("subtract_tools", base.Name)

    def ask_fillet_radius(self, document, selection):
        source, indices = fillet_selection(selection)
        self.stop_input()
        self.fillet = document, source.Name, indices
        self.update_prompt()
        self.report(self.entry.placeholderText())
        self.entry.setFocus()

    def finish_fillet(self, text):
        document, name, indices = self.fillet
        if App.ActiveDocument != document:
            self.stop_input()
            raise ValueError("Il documento attivo è cambiato. Ripeti FILLET.")
        source = document.getObject(name)
        if source is None:
            self.stop_input()
            raise ValueError("Il solido selezionato è stato rimosso. Ripeti FILLET.")
        radius = fillet_radius.read(text)
        result = fillet_edges(document, source, indices, radius)
        fillet_radius.remember(radius)
        self.select_result([result])
        self.report(f"FILLET · Spigoli raccordati: {len(indices)} · Raggio {radius:.7g} mm")
        self.stop_input()

    @staticmethod
    def select_result(objects):
        Gui.Selection.clearSelection()
        for obj in objects:
            Gui.Selection.addSelection(obj)

    def confirm_selection(self):
        command = self.selection
        if command is None:
            return
        if App.ActiveDocument != command.document:
            self.stop_input()
            self.report("Il documento attivo è cambiato. Ripeti il comando.")
            return
        if command.mode == "quick":
            self.stop_input()
            return
        selection = Gui.Selection.getSelectionEx(command.document.Name)
        if not selection:
            self.report(command.prompt)
            return
        try:
            if command.mode == "edit":
                self.edit_object(command.document)
                return
            if command.mode in ("group", "ungroup"):
                objects = selected_objects(command.document, whole_bodies=True)
                if command.mode == "group":
                    group = groups.create_group(command.document, objects)
                    members = list(group.Members)
                    self.report(f"GROUP · {group.Label} · {len(members)} oggetti")
                else:
                    members = groups.ungroup(command.document, objects)
                    self.report(f"UNGROUP · {len(members)} oggetti ora indipendenti")
                self.stop_input()
                self.select_result(members)
                self.entry.setFocus()
                return
            if command.mode in SLICE_SELECTION_MODES:
                self.confirm_slice(command)
                return
            if command.mode == "presspull":
                self.start_presspull(command.document)
                return
            if command.mode == "copyface":
                copy = CopyFacePoints(command.document, Gui.Selection.getSelectionEx(command.document.Name, 0))
                self.stop_input()
                self.start_points(copy)
                self.entry.setFocus()
                return
            if command.mode == "explode":
                pieces = explode_objects(command.document, selected_objects(command.document, whole_bodies=True))
                self.stop_input()
                self.select_result(pieces)
                self.report(f"EXPLODE · Elementi creati: {len(pieces)}")
                self.entry.setFocus()
                return
            if command.mode == "scale":
                objects = selected_objects(command.document, whole_bodies=True)
                if len(objects) != 1:
                    raise ValueError("Seleziona un solo oggetto da scalare.")
                scale = ScalePoints(command.document, objects[0])
                self.stop_input()
                self.start_points(scale)
                self.entry.setFocus()
                return
            if command.mode == "3DROTATE":
                rotation = RotatePoints(command.document, selection_names(command.document))
                self.stop_input()
                self.start_points(rotation)
                self.entry.setFocus()
                return
            if command.mode in editing.SELECTION_PROMPTS:
                editing.confirm(self, command, selection)
                return
            if command.mode == "region":
                regions = make_regions(command.document, [item.Object for item in selection])
                self.select_result(regions)
                self.report(f"REGION · Regioni create: {len(regions)}")
            elif command.mode == "extrude":
                sources = selected_objects(command.document)
                picks = selection[0].PickedPoints
                anchor = picks[0] if picks else None
                if anchor is None and sources:
                    # FreeCAD omits PickedPoints for whole top-level objects.
                    router = getattr(Gui.activeWorkbench(), "alt_selection", None)
                    if router is not None:
                        anchor = router.point_for(sources[0])
                extrusion = ExtrusionPoints(command.document, sources, anchor)
                self.stop_input()
                self.start_points(extrusion)
                self.entry.setFocus()
                return
            elif command.mode == "subtract_base":
                if len(selection) != 1:
                    raise ValueError("Seleziona un solo solido o una sola regione di partenza.")
                self.ask_subtraction_tools(selection[0].Object)
                return
            elif command.mode == "subtract_tools":
                base = command.document.getObject(command.base_name)
                if base is None:
                    self.stop_input()
                    raise ValueError("Il solido di partenza è stato rimosso. Ripeti SUBTRACT.")
                result = editing.subtract(command.document, base, [item.Object for item in selection])
                self.select_result([result])
                self.report("SUBTRACT · Sottrazione completata.")
            else:
                shapes = []
                for item in selection:
                    shape = shape_of(item.Object)
                    if command.mode == "radius" and item.SubObjects:
                        shapes.extend(item.SubObjects)
                    elif command.mode == "area" and shape.Solids and item.SubObjects:
                        shapes.extend(item.SubObjects)
                    else:
                        shapes.append(shape)
                self.report(measure_shapes(command.mode, shapes))
        except (ValueError, RuntimeError, Part.OCCError) as error:
            self.report(str(error))
            return
        self.stop_input()
        self.entry.setFocus()

    def advance(self, completed):
        if completed:
            if isinstance(self.point_command, ExtrusionPoints):
                self.select_result(self.point_command.solids)
            if isinstance(self.point_command, slicing.SlicePlanePoints):
                self.select_result(self.point_command.pieces)
            if getattr(self.point_command, "command", "") == "COPYFACE":
                self.select_result(self.point_command.created_objects)
            if getattr(self.point_command, "command", "") == "POLYREG":
                self.select_result([self.point_command.created_region])
            if isinstance(self.point_command, ScalePoints):
                self.select_result([self.point_command.result])
                self.report(f"SCALE · Fattore applicato ×{self.point_command.applied_factor:.7g}")
            elif self.point_command.result:
                self.report(self.point_command.result)
            self.stop_input()
        else:
            if self.pointer.perpendicular is not None:
                self.pointer.perpendicular.sync_base()
            cursor = self.pointer.drawing_cursor
            if cursor is not None:
                if cursor.screen is not None and (isinstance(self.point_command, slicing.SlicePlanePoints)
                        or self.point_command.command == "CYLINDER" and self.point_command.stage == "radius"):
                    cursor.refresh()
                else:
                    cursor.draw(None)
            elif getattr(self.point_command, "command", "") == "POLYREG":
                self.pointer.show_preview(self.point_command.preview(None))
            else:
                self.pointer.show_preview()
            if self.pointer.scale_preview is not None:
                self.pointer.scale_preview.scale(None, None)
            self.update_prompt()
            self.report(self.point_command.prompt)
            if isinstance(self.pointer.dimensions, (BoxDimensions, LineDimensions)):
                self.pointer.dimensions.sync_stage()

    def accept_click(self, pointer, point):
        if self.pointer is not pointer or not pointer.active():
            return
        suffix = f",{point.z:.6g}" if point.z else ""
        self.report(f"> {point.x:.6g},{point.y:.6g}{suffix}")
        self.entry.setFocus()
        try:
            self.advance(self.point_command.accept_point(point))
        except (ValueError, RuntimeError, Part.OCCError) as error:
            self.report(str(error))

    def stop_input(self):
        if self.edit_dialog is not None:
            self.edit_dialog.reject()
        measurement, self.measure_view = self.measure_view, None
        pointer, self.pointer = self.pointer, None
        selection, self.selection = self.selection, None
        if isinstance(self.point_command, ExtrusionPoints):
            self.entry.clear()
        self.point_command = None
        self.fillet = None
        self.measure_menu = False
        if measurement:
            measurement.close()
        if pointer:
            pointer.close()
        if selection:
            selection.close()
        self.update_prompt()

    def cancel(self):
        if self.point_command or self.selection or self.fillet or self.measure_menu:
            self.stop_input()
            self.report("Comando interrotto.")
        elif self.dwg.busy:
            self.dwg.cancel()
        self.entry.clear()

    def eventFilter(self, watched, event):
        if watched is self.entry and event.type() == QtCore.QEvent.Type.KeyPress:
            if event.key() == QtCore.Qt.Key.Key_Escape:
                self.cancel()
                return True
            if self.pointer is not None and self.pointer.perpendicular_key(event):
                return True
        return super().eventFilter(watched, event)

    def closeEvent(self, event):
        self.stop_input()
        super().closeEvent(event)

    def open_dwg(self, path=""):
        if self.dwg.busy:
            self.report("Un'apertura DWG/DXF è già in corso.")
            return
        self.stop_input()
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, "Apri DWG/DXF 2D + 3D", "", "Disegni DWG/DXF (*.dwg *.dxf *.DWG *.DXF)"
            )
        if path:
            self.dwg.open(path)

    def export_dxf(self, path=""):
        from .dxf_export import export_document

        try:
            self.require_document()
            self.stop_input()
            doc = App.ActiveDocument
            selected = Gui.Selection.getSelection(doc.Name)
            scope = f"selezione ({len(selected)} oggetti)" if selected else "intero documento"
            if not path:
                source = Path(doc.FileName) if doc.FileName else Path.home() / doc.Name
                dialog = QtWidgets.QFileDialog(self, "Esporta DXF · " + scope)
                dialog.setAcceptMode(QtWidgets.QFileDialog.AcceptMode.AcceptSave)
                dialog.setNameFilter("Disegno DXF 2D + 3D (*.dxf)")
                dialog.setDefaultSuffix("dxf")
                dialog.selectFile(str(source.with_name(source.stem + "-export.dxf")))
                if not dialog.exec():
                    return
                target = Path(dialog.selectedFiles()[0])
            else:
                target = Path(path).expanduser()
                if not target.suffix:
                    target = target.with_suffix(".dxf")
                if target.exists() and QtWidgets.QMessageBox.question(
                    self, "Esporta DXF", f"Sostituire il file {target}?",
                    QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                    QtWidgets.QMessageBox.StandardButton.No,
                ) != QtWidgets.QMessageBox.StandardButton.Yes:
                    return
            self.report(f"Esportazione DXF · {scope}…")
            status = Gui.getMainWindow().statusBar()

            def progress(text):
                status.showMessage(text)
                QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
            try:
                counts = export_document(doc, target, selected or None, progress)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
                status.clearMessage()
            self.last_command = "EXPORTDXF"
            summary = ", ".join(f"{n} {name}" for name, n in counts.items())
            self.report(f"DXF salvato · {target} · {summary}")
        except (OSError, ValueError, RuntimeError, Part.OCCError) as error:
            self.report(f"Esportazione DXF interrotta · {error}")

    def focus_on_drawing(self):
        if self.dwg.keep_grid:
            grid_control.Activated(1)
        grid_control.schedule_refresh()
        self.entry.setFocus()
