"""Resolve the displayed instance of a picked edge and its incident planar faces."""

import re
from typing import NamedTuple

import FreeCAD as App
import Part

from .move_preview import parent_placement
from .view_styles import is_xray


class EdgeReference(NamedTuple):
    edge: Part.Edge
    point: App.Vector
    normals: tuple
    faces: tuple = ()


def world_shape(root, prefix=""):
    """Include the selected link path (including scale) and the root's ancestors."""
    shape = Part.getShape(root, prefix, noElementMap=True) if prefix else root.Shape
    frame = parent_placement(root)
    if not frame.isIdentity():
        shape = shape.copy()
        shape.Placement = frame * shape.Placement
    return shape


def _hit_owner(document, hit):
    return hit.get("ParentObject") or document.getObject(hit["Object"])


def pickable_hit(document, hit):
    if not hit or not hit.get("Object"):
        return False
    owner = _hit_owner(document, hit)
    return owner is not None and owner.Visibility and getattr(owner.ViewObject, "Selectable", True)


def visible_at(view, point, through):
    if through:
        return True
    x, y = view.getPointOnScreen(point)
    front = view.getObjectInfo((x, y))
    if not front:
        return True
    front_point = App.Vector(front["x"], front["y"], front["z"])
    pixel = (view.getPoint(x + 1, y) - view.getPoint(x, y)).Length
    return view.getViewDirection().dot(point - front_point) <= max(1e-7, 0.5 * pixel)


def _make_reference(whole, edge, point):
    normals, faces = [], []
    for face in whole.ancestorsOfType(edge, Part.Face):
        if face.findPlane() is not None:
            normal = face.normalAt(0, 0)
            if normal.Length > 1e-9:
                normals.append(normal / normal.Length)
                faces.append(face)
    return EdgeReference(edge, point, tuple(normals), tuple(faces))


def reference_for_grip(document, grip):
    root = document.getObject(grip.parent or grip.name)
    if root is None:
        return None
    whole = world_shape(root, grip.prefix)
    edge = whole.getElement(grip.component)
    point = edge.valueAt(edge.getParameterByLength(edge.Length / 2))
    return _make_reference(whole, edge, point)


def edge_at_screen(view, document, screen):
    """Return a real picked topological edge, with the point lying on its trim."""
    screen = tuple(screen)
    direct = view.getObjectInfo(screen)
    hits = view.getObjectsInfo(screen) or ()
    through = is_xray(view)
    direction = view.getViewDirection()
    seen = set()
    best = None
    for hit in (direct, *hits):
        if not pickable_hit(document, hit):
            continue
        path = hit.get("SubName") or hit.get("Component", "")
        prefix, separator, component = path.rpartition(".")
        if not re.fullmatch(r"Edge[1-9]\d*", component):
            continue
        owner = _hit_owner(document, hit)
        key = owner.Name, path
        if key in seen:
            continue
        seen.add(key)
        try:
            whole = world_shape(owner, prefix + separator)
            edge = whole.getElement(component)
            if edge.Degenerated or edge.Length <= 1e-9:
                continue
            picked = App.Vector(hit["x"], hit["y"], hit["z"])
            point = edge.distToShape(Part.Vertex(picked))[1][0][0]
            if not visible_at(view, point, through):
                continue
            x, y = view.getPointOnScreen(point)
            rank = (x - screen[0]) ** 2 + (y - screen[1]) ** 2, direction.dot(point)
            if best is None or rank < best[0]:
                best = rank, whole, edge, point
        except (Part.OCCError, RuntimeError, ValueError, IndexError):
            continue  # Coin may still contain the previous shape during recompute.
    return _make_reference(*best[1:]) if best else None
