"""Viewport points for drawing in world coordinates or on a selected plane."""

import math

import FreeCAD as App
import FreeCADGui as Gui
import Part

from .circle import CirclePoints
from .input_tools import ortho_mode
from .move_snaps import MoveSnaps
from .presspull_input import OutlinePreview
from .selection_filter import world_element


_Z = App.Vector(0, 0, 1)


def circle_preselection(command):
    selected = Gui.Selection.getSelectionEx(command.document.Name, 0)
    if len(selected) != 1 or len(selected[0].SubElementNames) > 1:
        return
    item = selected[0]
    shape = world_element(item.Object, next(iter(item.SubElementNames), ""))
    if shape is None:
        return
    if shape.ShapeType == "Vertex":
        command.accept_point(shape.Point)
    elif shape.findPlane() is not None:
        command.set_face(shape)
    else:
        command.feed("F")
        raise ValueError("La faccia preselezionata è curva. Scegli una faccia piana o digita T per definire un piano.")


class DrawingCursor:
    def __init__(self, pointer):
        self.pointer = pointer
        self.command = pointer.command
        self.view = pointer.view
        self.circle = self.command if isinstance(self.command, CirclePoints) else None
        self.line = self.command.command == "LINE"
        self.snaps = MoveSnaps(self.view, self.command.document, ())
        self.copy_outline = None
        if self.command.command == "COPYFACE":
            try:
                outline = Part.makeCompound(list(self.command.faces))
                self.copy_outline = OutlinePreview(pointer, outline, "CadLineCopyFacePreview")
            except Exception:
                self.snaps.close()
                raise
        self.screen = None
        self.snapped = False
        self.snap_point = None
        if self.line:
            ortho_mode.changed.connect(self.ortho_changed)

    def _face(self, screen):
        hit = self.view.getObjectInfo(screen) or {}
        if not hit.get("Component", "").startswith("Face"):
            return None
        root = hit.get("ParentObject") or self.command.document.getObject(hit["Object"])
        if root is None:
            return None
        return world_element(root, hit.get("SubName") or hit["Component"])

    def _plane_point(self, screen, origin, normal):
        point, ray = self.pointer.mouse_ray(screen)
        denom = ray.dot(normal)
        if abs(denom) > 1e-6:
            return point + ray * ((origin - point).dot(normal) / denom)
        # Edge-on plane: use the cursor's depth at the anchor before projecting.
        sight = self.view.getViewDirection()
        on_screen = point + ray * ((origin - point).dot(sight) / ray.dot(sight))
        return on_screen - normal * ((on_screen - origin).dot(normal))

    def _ortho_point(self, screen, base):
        x, y = self.view.getPointOnScreen(base)
        dx, dy = screen[0] - x, screen[1] - y
        if dx == dy == 0:
            return base
        step = 100 * (self.view.getPoint(x + 1, y) - self.view.getPoint(x, y)).Length
        best, axis = -1, _Z
        for candidate in (App.Vector(1, 0, 0), App.Vector(0, 1, 0), _Z):
            sx, sy = self.view.getPointOnScreen(base + candidate * step)
            ax, ay = sx - x, sy - y
            length = math.hypot(ax, ay)
            if length > 2:
                score = abs(dx * ax + dy * ay) / length
                if score > best:
                    best, axis = score, candidate
        return self.pointer.axis_point(screen, base, axis)

    def point(self, screen):
        cmd = self.command
        self.screen = screen
        self.snapped = False
        self.snap_point = None
        if self.circle and self.circle.stage == "face":
            self.snaps.clear_markers()
            self.pointer.clear_native_marker()
            return None
        point = self.pointer.snap_target(screen, self.snaps)
        self.snapped = point is not None
        self.snap_point = point
        axis_base = getattr(cmd, "height_origin", None)
        if axis_base is not None:
            axis = cmd.height_axis
            if point is not None:
                return axis_base + axis * (point - axis_base).dot(axis)
            return self.pointer.axis_point(screen, axis_base, axis)
        if point is not None:
            return ortho_mode.constrain(cmd, point)
        base = cmd.last_point
        if cmd.command == "SLICE":
            return self.pointer.axis_point(screen, base, cmd.normal)
        if (self.line or self.copy_outline) and ortho_mode.enabled and base is not None:
            return self._ortho_point(screen, base)
        if self.circle and self.circle.stage in ("center", "size"):
            if self.circle.stage == "size" or self.circle.explicit_plane:
                return self._plane_point(screen, self.circle.origin, self.circle.normal)
        if self.line or self.copy_outline or base is None or (self.circle and self.circle.stage == "three_points"):
            hit = self.view.getObjectInfo(screen) or {}
            if hit.get("Object"):
                return App.Vector(hit["x"], hit["y"], hit["z"])
        if self.circle and self.circle.stage == "center":
            return self._plane_point(screen, self.circle.origin, self.circle.normal)
        origin = base if base is not None else App.Vector()
        normal = cmd.height_axis if cmd.command == "CYLINDER" else _Z
        if (self.line or self.circle or self.copy_outline) and abs(self.view.getViewDirection().z) < 1e-6:
            normal = self.view.getViewDirection()
        return self._plane_point(screen, origin, normal)

    def click(self, screen):
        panel = self.pointer.panel
        try:
            point = self.pointer.point(screen)
            if self.circle and self.circle.stage == "face":
                panel.advance(self.circle.set_face(self._face(screen)))
            elif point is not None:
                if self.line:
                    point = self.pointer.dimensions.destination(point)
                if self.circle and self.circle.stage == "center" and not self.circle.plane_locked and not self.snapped:
                    face = self._face(screen)
                    if face is not None and face.findPlane() is not None:
                        self.circle.set_face(face)
                panel.accept_click(self.pointer, point)
        except (ValueError, RuntimeError, Part.OCCError) as error:
            panel.report(str(error))
        panel.entry.setFocus()

    def hover(self, screen):
        point = self.pointer.point(screen)
        if self.line and point is not None:
            point = self.pointer.dimensions.move(point)
            self.command.aim(point)
        self.draw(point)
        if self.circle and self.circle.stage == "size" and point is not None:
            radius = self.circle.radius_at(point)
            mode = "D" if self.circle.use_diameter else "R"
            size = radius * 2 if self.circle.use_diameter else radius
            self.pointer.panel.entry.setPlaceholderText(
                f"CIRCLE · Piano {self.circle.plane_name} · {mode} {size:.7g} mm · Clic o misura · D/R, XY/XZ/YZ, T, F")

    def draw(self, point):
        if self.copy_outline is not None:
            delta = self.command.delta_at(point) if point is not None and self.command.last_point is not None else App.Vector()
            self.copy_outline.update(delta)
        if hasattr(self.command, "preview_paths"):
            paths = self.command.preview_paths(point)
            self.pointer.show_paths(paths)
        else:
            preview = point is not None or self.circle or self.command.command == "SLICE"
            self.pointer.show_preview(self.command.preview(point) if preview else ())

    def refresh(self):
        if self.screen is not None and self.pointer.active():
            self.pointer.hover_move(self.screen)

    def ortho_changed(self):
        self.pointer.dimensions.sync_stage()
        self.refresh()

    def close(self):
        if self.copy_outline is not None:
            self.copy_outline.close()
        if self.line:
            ortho_mode.changed.disconnect(self.ortho_changed)
        self.snaps.close()
