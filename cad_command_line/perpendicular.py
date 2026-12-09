"""Perpendicular tracking relative to a world-space edge and drawing base."""

import math

import FreeCAD as App
import Part

from .drawing import TOLERANCE


_Z = App.Vector(0, 0, 1)


def _anchor(edge, point):
    if edge.isNull() or edge.ShapeType != "Edge" or edge.Length <= TOLERANCE:
        raise ValueError("Scegli un bordo di lunghezza non nulla.")
    if point is None:
        parameter = edge.getParameterByLength(edge.Length / 2)
    else:
        # A click can lie just outside a trimmed arc or spline. OCC returns
        # the nearest point on the edge, including its end vertices.
        _, pairs, details = edge.distToShape(Part.Vertex(point))
        if not pairs:
            raise ValueError("Impossibile individuare il punto sul bordo.")
        anchor = pairs[0][0]
        if details[0][0] == "Edge":
            parameter = details[0][2]
        elif (anchor - edge.valueAt(edge.FirstParameter)).Length <= TOLERANCE:
            parameter = edge.FirstParameter
        else:
            parameter = edge.LastParameter
    tangent = edge.tangentAt(parameter)
    if tangent.Length <= TOLERANCE:
        raise ValueError("La tangente non è definita nel punto scelto.")
    return edge.valueAt(parameter), tangent / tangent.Length


def _plane_normal(edge_ref, anchor, tangent, base, view):
    sight = view.getViewDirection()
    offset = base - anchor if base is not None else App.Vector()
    faces = getattr(edge_ref, "faces", ())
    candidates = []
    for index, normal in enumerate(edge_ref.normals):
        if normal.Length <= TOLERANCE:
            continue
        normal = normal / normal.Length
        if abs(normal.dot(tangent)) >= 1e-5:
            continue
        on_face = base is not None and abs(normal.dot(offset)) <= TOLERANCE
        if on_face and index < len(faces):
            # A cylinder centre above the plate can lie in the infinite plane
            # of its side wall while being outside the actual bounded face.
            on_face = faces[index].isInside(base, TOLERANCE, True)
        # The workbench draws on XY. Keep a horizontal plate edge in that
        # plane when visible, even if a side wall also faces the camera.
        use_xy = abs(normal.z) > 1 - 1e-7 and abs(sight.z) > 0.15
        rank = on_face, use_xy, round(abs(normal.dot(sight)), 7), abs(normal.z), abs(normal.y)
        candidates.append((rank, normal))
    if candidates:
        return max(candidates, key=lambda entry: entry[0])[1]
    if not isinstance(edge_ref.edge.Curve, (Part.Line, Part.LineSegment)):
        plane = edge_ref.edge.findPlane()
        if plane is not None:
            return plane.Axis
    if abs(tangent.z) <= 1e-8:
        return _Z
    through_base = tangent.cross(offset)
    if through_base.Length > TOLERANCE:
        return through_base / through_base.Length
    # For a spatial wire with no supporting plane choose the plane containing
    # its tangent that faces the camera most directly.
    normal = sight - tangent * sight.dot(tangent)
    if normal.Length < 1e-5:
        right = view.getCameraOrientation().multVec(App.Vector(1, 0, 0))
        normal = tangent.cross(right)
    return normal / normal.Length


class Reference:
    def __init__(self, edge_ref, base, view):
        self.origin, self.tangent = _anchor(edge_ref.edge, edge_ref.point)
        normal = _plane_normal(edge_ref, self.origin, self.tangent, base, view)
        direction = normal.cross(self.tangent)
        if direction.Length < 1e-8:
            raise ValueError("Non è possibile definire la perpendicolare su questo piano.")
        self.direction = direction / direction.Length
        self.normal = self.tangent.cross(self.direction)

    def project(self, point, base):
        """Constrain a precise world snap to either side of the base."""
        return base + self.direction * (point - base).dot(self.direction)

    def _screen_frame(self, pointer, base):
        view = pointer.view
        screen = view.getPointOnScreen(base)
        origin, ray = pointer.mouse_ray(screen)
        adjacent, adjacent_ray = pointer.mouse_ray((screen[0] + 1, screen[1]))
        # Scale one viewport pixel at the depth of the base, including
        # perspective cameras where getPoint() uses the focal plane instead.
        depth = (base - origin).dot(ray)
        here = origin + ray * depth
        other = adjacent + adjacent_ray * ((base - adjacent).dot(ray) / adjacent_ray.dot(ray))
        return screen, ray, (other - here).Length

    @staticmethod
    def _screen_direction(view, base, screen, ray, scale, unit):
        visible = unit.cross(ray).Length
        if visible < 0.14 or scale <= 0:
            return None
        # Step away from the camera, so the projected sample cannot cross the
        # camera eye. A long sample limits integer pixel rounding in FreeCAD.
        step = math.copysign(scale * 64 / visible, unit.dot(ray))
        x, y = view.getPointOnScreen(base + unit * step)
        dx, dy = x - screen[0], y - screen[1]
        length = math.hypot(dx, dy)
        return (dx / length, dy / length) if length > 2 else None

    def near_guide(self, pointer, screen, base, tolerance_px=8):
        if base is None:
            return False
        at, ray, scale = self._screen_frame(pointer, base)
        dx, dy = screen[0] - at[0], screen[1] - at[1]
        distance = math.hypot(dx, dy)
        if distance < max(10, tolerance_px):
            return False
        guide = self._screen_direction(pointer.view, base, at, ray, scale, self.direction)
        if guide is None:
            return False
        across = abs(dx * guide[1] - dy * guide[0])
        if across > min(tolerance_px, 0.23 * distance):
            return False
        along_edge = self._screen_direction(pointer.view, base, at, ray, scale, self.tangent)
        if along_edge is not None:
            edge_distance = abs(dx * along_edge[1] - dy * along_edge[0])
            if edge_distance <= across + 2:
                return False
        return True

    def point_at(self, pointer, screen, base):
        at, base_ray, scale = self._screen_frame(pointer, base)
        point, ray = pointer.mouse_ray(screen)
        across = self.direction - ray * self.direction.dot(ray)
        if self.direction.cross(base_ray).Length < 0.14 or across.Length < 1e-5:
            # An end-on axis has no measurable screen projection. Keep the
            # explicit constraint operable with a vertical drag in both signs.
            displacement = (screen[1] - at[1]) * scale
        else:
            displacement = (point - base).dot(across) / across.dot(across)
        return base + self.direction * displacement
