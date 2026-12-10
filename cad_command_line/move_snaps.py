"""Viewport object snaps for drawing and choosing the two points of MOVE."""

from collections import OrderedDict
from itertools import product
from typing import NamedTuple

import FreeCAD as App
import FreeCADGui as Gui
import Part
from draftutils import params
from pivy import coin

from .move_preview import parent_placement
from .reference_edge import pickable_hit, reference_for_grip, visible_at, world_shape
from .view_styles import _model_root, is_xray


_SYMBOLS = {"Endpoint": "SQUARE_LINE", "Midpoint": "TRIANGLE_LINE", "Center": "CIRCLE_LINE"}
# Opaque picking inspects the hit subelement on large shapes. In X-ray an
# index includes hidden features and centres that cannot be found by a ray.
_WHOLE_SHAPE_LIMIT = 128


def _enabled_modes():
    active = set(Gui.Snapper.active_snaps)
    if "Lock" not in active:
        return set()
    return set(_SYMBOLS) if active == {"Lock"} else active.intersection(_SYMBOLS)


def _large_shape(shape):
    return (shape.countElement("Edge") > _WHOLE_SHAPE_LIMIT or
            shape.countElement("Vertex") > 2 * _WHOLE_SHAPE_LIMIT)


class Grip(NamedTuple):
    kind: str
    point: App.Vector
    name: str
    component: str
    parent: str
    prefix: str


def _candidates(shape, owner, whole=None):
    name, parent, prefix = owner

    def elements(kind, parts):
        if not parts:
            return ()
        if whole is None:
            return ((kind + str(i), part) for i, part in enumerate(parts, 1))
        return ((k + str(i), part) for (k, i), part in zip(whole.findSubShape(parts), parts) if k)

    points = [Grip("Endpoint", vertex.Point, name, comp, parent, prefix)
              for comp, vertex in elements("Vertex", shape.Vertexes)]
    for comp, edge in elements("Edge", shape.Edges):
        if edge.Degenerated or edge.Length <= 1e-9:
            continue
        try:
            parameter = edge.getParameterByLength(edge.Length / 2)
            points.append(Grip("Midpoint", edge.valueAt(parameter), name, comp, parent, prefix))
            curve = edge.Curve
            if isinstance(curve, (Part.Circle, Part.Ellipse)):
                points.append(Grip("Center", curve.Center, name, comp, parent, prefix))
        except (Part.OCCError, ValueError):
            continue  # Imported edges may lack a usable 3D curve.
    for comp, face in elements("Face", shape.Faces):
        points.append(Grip("Center", face.CenterOfMass, name, comp, parent, prefix))
    return points


class _Markers:
    def __init__(self, view):
        self.scene = _model_root(view)
        self.root = coin.SoAnnotation()
        self.root.setName("CadLineMoveSnapGrips")
        style = coin.SoPickStyle()
        style.style = coin.SoPickStyle.UNPICKABLE
        style.setOverride(True)
        self.root.addChild(style)
        self.groups = {}
        self.current = {}
        for kind, symbol in _SYMBOLS.items():
            self._add_group(kind, symbol, 7, (0.25, 1.0, 0.63))
            self._add_group(kind + "Active", symbol, 9, (1.0, 0.82, 0.16))
        self._add_group("Native", "DIAMOND_LINE", 9, (1.0, 0.82, 0.16))
        self.scene.insertChild(self.root, 0)

    def _add_group(self, key, symbol, size, rgb):
        group = coin.SoSeparator()
        color = coin.SoBaseColor()
        color.rgb = rgb
        coords = coin.SoCoordinate3()
        coords.point.deleteValues(0)
        marker = coin.SoMarkerSet()
        marker.markerIndex = getattr(coin.SoMarkerSet, f"{symbol}_{size}_{size}")
        marker.numPoints = 0
        for node in (color, coords, marker):
            group.addChild(node)
        self.root.addChild(group)
        self.groups[key] = (coords, marker)

    def show(self, candidates, winner=None):
        visible = {key: [] for key in self.groups}
        for grip in candidates:
            if grip != winner:
                visible[grip.kind].append(tuple(grip.point))
        if winner is not None:
            visible[winner.kind + "Active"].append(tuple(winner.point))
        for key, values in visible.items():
            if self.current.get(key) == values:
                continue
            coords, marker = self.groups[key]
            if values:
                coords.point.setValues(0, len(values), values)
            marker.numPoints = len(values)
        self.current = visible

    def show_native(self, point, mode):
        symbol = Gui.Snapper.mk.get(mode)
        if symbol is None:
            return
        coords, marker = self.groups["Native"]
        coords.point.setValue(*point)
        marker.markerIndex = Gui.getMarkerIndex(symbol, 9)
        marker.numPoints = 1
        self.current["Native"] = [tuple(point)]

    def close(self):
        if self.scene.findChild(self.root) >= 0:
            self.scene.removeChild(self.root)


class MoveSnaps:
    def __init__(self, view, document, names, *, face_target=None):
        self.view = view
        self.document = document
        self.names = frozenset(names)
        self.face_target = face_target
        self.face_grips = None
        self.on_clear = None
        self.markers = _Markers(view)
        self.cache = OrderedDict()
        self.recent_target = []
        self.world_bounds = None
        self.camera_key = None
        self.screen_bounds = []
        self.bounds_xray = False
        self.indexes = OrderedDict()
        self.midpoint_key = None
        self.midpoint_edge = None
        self.winner_hit = None
        self.winner_kind = None
        App.addDocumentObserver(self)
        Gui.addDocumentObserver(self)
        self.display_actions = []
        commands = Gui.listCommands()
        observed = ["Std_DrawStyle", "Draft_Snap_Lock"]
        if face_target is not None:
            observed.extend(name for name in commands if name.startswith("Draft_Snap_") and name not in observed)
        for name in observed:
            if name in commands:
                self.display_actions.extend(Gui.Command.get(name).getAction())
        for action in self.display_actions:
            action.triggered.connect(self.clear_markers)

    def clear_markers(self, *_):
        self.winner_hit = None
        self.winner_kind = None
        self.markers.show([])
        if self.on_clear is not None:
            self.on_clear()

    def invalidate_bounds(self):
        self.world_bounds = None
        self.recent_target = []
        self.midpoint_key = None
        self.midpoint_edge = None

    def invalidate(self, obj):
        if not isinstance(obj, App.DocumentObject):
            return
        self.invalidate_bounds()
        # A link's displayed shape can change when a dependency changes in
        # another document. Both short-lived caches are rebuilt on demand.
        self.cache.clear()
        self.indexes.clear()

    slotCreatedObject = slotDeletedObject = invalidate

    def slotChangedObject(self, obj, prop):
        if isinstance(obj, App.DocumentObject):
            if prop in ("Shape", "Placement", "LinkPlacement", "LinkedObject", "Group",
                        "Visibility", "Selectable", "Scale", "ScaleVector", "LinkTransform"):
                self.invalidate(obj)
        elif prop in ("Visibility", "Selectable"):
            # A GUI observer also receives providers with no attached Object
            # during setup/teardown. Only eligibility changes here, not geometry.
            self.invalidate_bounds()

    def show_native(self, point, mode):
        self.winner_kind = mode
        if is_xray(self.view) and Gui.Snapper.isEnabled("Lock"):
            self.markers.show_native(point, mode)

    def _source_hit(self, hit):
        parent = hit.get("ParentObject")
        return (hit.get("Object") in self.names
                or (parent is not None and parent.Name in self.names)
                or any(name in self.names for name in hit.get("SubName", "").split(".")[:-1]))

    def accepts_hit(self, hit, base):
        if self.face_target is not None:
            owner = self._face_hit_owner(hit)
            if owner is None:
                return False
            if not base:
                return True
            if owner != self.face_target.source:
                return False
            if not all(key in hit for key in ("x", "y", "z")):
                # Draft's tracked-edge history supplies only Object/Component.
                sub = (hit.get("SubName") or hit.get("Component", "")).rsplit(".", 1)[-1]
                return any(grip.component == sub for grip in self._face_source_grips())
            vertex = Part.Vertex(App.Vector(hit["x"], hit["y"], hit["z"]))
            return any(f.distToShape(vertex)[0] < 1e-6 for f in self.face_target.world_faces)
        if self._source_hit(hit) != base or not hit.get("Object"):
            return False
        obj = self.document.getObject(hit["Object"])
        parent = hit.get("ParentObject") or obj
        return bool(obj is not None and parent.Visibility
                    and (obj.Visibility or parent.isDerivedFrom("App::Link"))
                    and getattr(obj.ViewObject, "Selectable", True)
                    and getattr(parent.ViewObject, "Selectable", True))

    def source_point(self, position):
        hits = self.view.getObjectsInfo(tuple(position)) or ()
        if self.face_target is not None:
            if not is_xray(self.view):
                hits = hits[:1]
            hit = next((h for h in hits if self.accepts_hit(h, True)), None)
        else:
            hit = next((h for h in hits if self._source_hit(h)), None)
        return App.Vector(hit["x"], hit["y"], hit["z"]) if hit is not None else None

    def allows_native(self, position, last_point):
        """Only let Draft acquire geometry from the current stage's objects."""
        active = set(Gui.Snapper.active_snaps)
        if "Lock" not in active:
            return False
        other = active.difference(_SYMBOLS, {"Lock", "WorkingPlane", "Ortho"})
        if not getattr(Gui.Snapper.grid, "Visible", False):
            other.discard("Grid")
        if last_point is None:
            other.discard("Perpendicular")
        if not other:
            return False
        if is_xray(self.view):
            # The native X-ray resolver owns the full snap aperture and can
            # acquire a grid or a tracked extension even with an empty ray.
            return True
        hits = self.view.getObjectsInfo(tuple(position)) or ()
        if not hits:
            return "Grid" in other
        return self.accepts_hit(hits[0], last_point is None)

    def _owner(self, obj, hit=None):
        if hit and hit.get("ParentObject") is not None:
            prefix = hit.get("SubName", "").rpartition(".")[0]
            return obj.Name, hit["ParentObject"].Name, prefix + "." if prefix else ""
        names = []
        parent = obj.getParentGeoFeatureGroup()
        child = obj
        while parent is not None:
            names.insert(0, child.Name)
            child, parent = parent, parent.getParentGeoFeatureGroup()
        return obj.Name, child.Name if names else "", ".".join(names) + "." if names else ""

    def _points(self, obj, hit=None, full=False):
        shape = getattr(obj, "Shape", None)
        if shape is None or shape.isNull():
            return []
        detail = not full and _large_shape(shape)
        if detail and hit is None:
            return []
        component = hit["Component"] if detail else ""
        owner = self._owner(obj, hit)
        key = (*owner, component)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        root = self.document.getObject(owner[1]) if owner[1] else obj
        whole = world_shape(root, owner[2])
        shape = whole.getElement(component) if detail else whole
        if detail and shape.countElement("Edge") > _WHOLE_SHAPE_LIMIT:
            return []
        points = _candidates(shape, owner, whole if detail else None)
        self.cache[key] = points
        if len(self.cache) > 48:
            self.cache.popitem(last=False)
        return points

    def _hit_points(self, position, base, radius, modes, component_filter):
        hits = self.view.getObjectsInfo(tuple(position), radius) or ()
        hits = [h for h in hits if self._source_hit(h) == base and h.get("Object")]
        if not hits:
            return None, []

        def distance(hit):
            point = App.Vector(hit["x"], hit["y"], hit["z"])
            x, y = self.view.getPointOnScreen(point)
            return (x - position[0]) ** 2 + (y - position[1]) ** 2

        # Coin sorts ray picks by depth. Several nearby coplanar DWG lines
        # can therefore appear in creation order rather than cursor distance.
        hit = min(hits, key=distance)
        obj = self.document.getObject(hit["Object"])
        if obj is None or not getattr(obj.ViewObject, "Selectable", True):
            return None, []
        points = self._points(obj, hit)
        if not base and len(hits) > 1:
            # A coplanar wire can appear after a face in Coin's pick list.
            # Include its nearby grips when they are visible at their pixel.
            owner = self._owner(obj, hit)
            seen = {owner}
            extra = []
            direction = self.view.getViewDirection()
            for other in hits:
                candidate = self.document.getObject(other["Object"])
                if candidate is None:
                    continue
                other_owner = self._owner(candidate, other)
                if other_owner in seen or not self.accepts_hit(other, False):
                    continue
                seen.add(other_owner)
                projected = self._project(self._points(candidate, other), modes, component_filter)
                for (x, y), (depth, grip) in projected.items():
                    if (x - position[0]) ** 2 + (y - position[1]) ** 2 > radius ** 2:
                        continue
                    front = self.view.getObjectInfo((x, y))
                    if front:
                        hit_point = App.Vector(front["x"], front["y"], front["z"])
                        pixel_size = (self.view.getPoint(x + 1, y) - self.view.getPoint(x, y)).Length
                        if depth - direction.dot(hit_point) > max(1e-7, pixel_size):
                            continue
                    extra.append(grip)
            if extra:
                points = points + extra  # Keep the primary object's cached list intact.
        return obj, points

    def _target_bounds(self, through=False):
        bounds = []
        objects = self.document.Objects
        if not through and len(objects) > 96:
            return bounds
        # MOVE of complete objects excludes its sources at the destination.
        # A face edit still has stationary reference edges on its own solid.
        moving = self.names if self.face_target is None else ()
        excluded = set(moving)
        for name in moving:
            obj = self.document.getObject(name)
            parent = obj.getParentGeoFeatureGroup() if obj is not None else None
            while parent is not None:
                excluded.add(parent.Name)
                parent = parent.getParentGeoFeatureGroup()
        for obj in objects:
            if obj.Name in excluded or not getattr(obj.ViewObject, "Visibility", False):
                continue
            if not getattr(obj.ViewObject, "Selectable", True):
                continue
            shape = getattr(obj, "Shape", None)
            if shape is None or shape.isNull() or (not through and shape.countElement("Edge") > _WHOLE_SHAPE_LIMIT):
                continue
            if through and obj.TypeId == "App::Part":
                continue  # Its visible children have their own grips and owners.
            if (self.face_target is not None and obj.TypeId == "PartDesign::Body"
                    and obj.Tip is not None and obj.Tip.Visibility):
                continue  # Snap to the visible Tip in its own coordinate system.
            parent = obj.getParentGeoFeatureGroup()
            while parent is not None and parent.Name not in moving and parent.Visibility:
                if self.face_target is not None and not getattr(parent.ViewObject, "Selectable", True):
                    break
                parent = parent.getParentGeoFeatureGroup()
            if parent is not None:
                continue
            box = shape.BoundBox
            if through and shape.ShapeType != "Vertex" and not shape.countElement("Face"):
                # The centre of a short circular arc can be outside the arc's bounds.
                for edge in shape.Edges:
                    if not edge.isClosed() and isinstance(edge.Curve, (Part.Circle, Part.Ellipse)):
                        box.add(edge.Curve.Center)
            corners = [App.Vector(*xyz) for xyz in product((box.XMin, box.XMax), (box.YMin, box.YMax),
                                                           (box.ZMin, box.ZMax))]
            transform = parent_placement(obj)
            if not transform.isIdentity():
                corners = [transform.multVec(corner) for corner in corners]
            bounds.append((obj.Name, corners))
        return bounds

    def _near_objects(self, position, radius, through=False):
        dirty = self.world_bounds is None or self.bounds_xray != through
        if dirty:
            self.bounds_xray = through
            self.world_bounds = self._target_bounds(through)
        key = self.view.getCamera(), tuple(self.view.getSize())
        if key != self.camera_key:
            self.indexes.clear()
        if dirty or key != self.camera_key:
            self.screen_bounds = []
            for name, corners in self.world_bounds:
                xs, ys = zip(*(self.view.getPointOnScreen(corner) for corner in corners))
                self.screen_bounds.append((name, min(xs), max(xs), min(ys), max(ys)))
            self.camera_key = key
        x, y = position
        for name, xmin, xmax, ymin, ymax in self.screen_bounds:
            if not (xmin - radius <= x <= xmax + radius and ymin - radius <= y <= ymax + radius):
                continue
            obj = self.document.getObject(name)
            if obj is not None and obj.Visibility and getattr(obj.ViewObject, "Selectable", True):
                yield obj

    def _screen_pick(self, position, modes, radius, component_filter):
        # A thin contour, a silhouette vertex or the centre of a wire can miss
        # a Coin ray. Inspect only objects whose projected bounds are nearby.
        x, y = position
        best, candidates, winner = None, {}, None
        for obj in self._near_objects(position, radius):
            projected = self._project(self._points(obj), modes, component_filter)
            for (sx, sy), (depth, grip) in projected.items():
                rank = (sx - x) ** 2 + (sy - y) ** 2, depth
                if rank[0] <= radius * radius and (best is None or rank < best):
                    best, candidates, winner = rank, projected, grip
        return ([grip for depth, grip in candidates.values()], winner) if winner else ([], None)

    def _project(self, candidates, modes, component_filter=""):
        direction = self.view.getViewDirection()
        projected = {}
        for grip in candidates:
            if grip.kind in modes and grip.component.startswith(component_filter):
                xy = tuple(self.view.getPointOnScreen(grip.point))
                depth = direction.dot(grip.point)
                if xy not in projected or depth < projected[xy][0]:
                    projected[xy] = (depth, grip)
        return projected

    @staticmethod
    def _closest(position, projected, radius):
        ranked = (((x - position[0]) ** 2 + (y - position[1]) ** 2, depth, grip)
                  for (x, y), (depth, grip) in projected.items())
        best = min(ranked, key=lambda item: item[:2], default=None)
        return best[2] if best and best[0] <= radius * radius else None

    def resolve(self, position, last_point):
        return self._resolve(position, base=last_point is None)

    def resolve_target(self, position, component_filter=""):
        """Pick any eligible model point, including before the first corner of a BOX."""
        return self._resolve(position, base=False, component_filter=component_filter)

    def midpoint_reference(self, screen):
        """Find an enabled edge midpoint on the source or any nearby visible instance."""
        if "Midpoint" not in _enabled_modes():
            return None
        screen = tuple(screen)
        radius = max(2, params.get_param("snapRange"))
        through = is_xray(self.view)
        direction = self.view.getViewDirection()
        ranked = []
        seen = set()
        large = {}
        for hit in self.view.getObjectsInfo(screen, radius) or ():
            if not pickable_hit(self.document, hit):
                continue
            obj = self.document.getObject(hit["Object"])
            if obj is None or not hasattr(obj, "Shape"):
                continue
            owner = self._owner(obj, hit)
            if obj.Name not in large:
                large[obj.Name] = _large_shape(obj.Shape)
            key = (*owner, hit["Component"] if large[obj.Name] else "")
            if key in seen:
                continue
            seen.add(key)
            for grip in self._points(obj, hit):
                if grip.kind != "Midpoint":
                    continue
                x, y = self.view.getPointOnScreen(grip.point)
                distance = (x - screen[0]) ** 2 + (y - screen[1]) ** 2
                if distance <= radius ** 2:
                    ranked.append((distance, direction.dot(grip.point), grip))
        for _, _, grip in sorted(ranked, key=lambda entry: entry[:2]):
            if visible_at(self.view, grip.point, through):
                key = grip.name, grip.parent, grip.prefix, grip.component
                if self.midpoint_key != key:
                    self.midpoint_edge = reference_for_grip(self.document, grip)
                    self.midpoint_key = key
                return self.midpoint_edge
        return None

    def _resolve(self, position, base, component_filter=""):
        self.winner_hit = None
        self.winner_kind = None
        modes = _enabled_modes()
        if not modes:
            self.markers.show([])
            return None
        radius = max(2, params.get_param("snapRange"))
        if self.face_target is not None:
            return self._resolve_face(position, base, modes, radius)
        if is_xray(self.view):
            return self._resolve_xray(position, base, modes, radius, component_filter)
        obj, points = self._hit_points(position, base, radius, modes, component_filter)
        if base:
            # Show all the handles of a small selection as soon as the user
            # begins picking. Large selections are explored under the pointer.
            if len(self.names) <= 8:
                for name in self.names:
                    source = self.document.getObject(name)
                    if source is not None and source != obj:
                        points = points + self._points(source)
        elif points:
            self.recent_target = points
        elif self.recent_target:
            points = self.recent_target
        projected = self._project(points, modes, component_filter)
        winner = self._closest(position, projected, radius)
        candidates = [grip for depth, grip in projected.values()]
        if not base and obj is None and projected:
            xs, ys = zip(*projected)
            if not (min(xs) - radius <= position[0] <= max(xs) + radius and
                    min(ys) - radius <= position[1] <= max(ys) + radius):
                candidates = []
        if not base and obj is None and winner is None:
            nearby, winner = self._screen_pick(position, modes, radius, component_filter)
            if nearby:
                candidates = nearby
        return self.finish(candidates, winner)

    def finish(self, candidates, winner):
        self.markers.show(candidates, winner)
        self.winner_kind = winner.kind if winner is not None else None
        if winner is None:
            return None
        self.winner_hit = dict(Object=winner.name, Component=winner.component,
                               x=winner.point.x, y=winner.point.y, z=winner.point.z)
        if winner.parent:
            self.winner_hit.update(ParentObject=self.document.getObject(winner.parent),
                                   SubName=winner.prefix + winner.component)
        return winner.point

    def _face_hit_owner(self, hit):
        # Coin can report the definition as Object and the displayed instance
        # as ParentObject/SubName. Keep the instance's scale and placement.
        root = hit.get("ParentObject") or self.document.getObject(hit.get("Object", ""))
        if root is None:
            return None
        path = hit.get("SubName") or hit.get("Component", "")
        chain = root.getSubObjectList(path) if path else [root]
        if not chain:
            return None
        owner = next((obj for obj in chain if obj.isDerivedFrom("App::Link")), chain[-1])
        if owner.isDerivedFrom("PartDesign::Body") and owner.Tip is not None and owner.Tip.Visibility:
            owner = owner.Tip
        obj = owner
        while obj is not None:
            if not obj.Visibility or not getattr(obj.ViewObject, "Selectable", True):
                return None
            obj = obj.getParentGeoFeatureGroup()
        return owner

    def _face_source_grips(self):
        if self.face_grips is None:
            target = self.face_target
            owner = self._owner(target.source)
            parent = parent_placement(target.source)
            unique = {}
            for name in target.names:
                # Map local subshapes to their actual indices before applying
                # the parent transform; copied world faces have new identities.
                face = target.original.getElement(name)
                for grip in _candidates(face, owner, target.original):
                    point = grip.point
                    if grip.component == name and isinstance(face.Surface, Part.Cylinder):
                        # Imported barrels may be split into half faces; their
                        # area centroids do not lie on the centreline.
                        u0, u1, v0, v1 = face.ParameterRange
                        mid = face.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
                        axis, centre = face.Surface.Axis, face.Surface.Center
                        point = centre + axis * axis.dot(mid - centre)
                    unique[grip.component, grip.kind] = grip._replace(point=parent.multVec(point))
            self.face_grips = list(unique.values())
        return self.face_grips

    def _resolve_face(self, position, base, modes, radius):
        through = is_xray(self.view)
        if base:
            projected = self._project(self._face_source_grips(), modes)
        else:
            # Use camera-space bounds even when the ray misses (e.g. at the
            # centre of a circular rim). Large solids use the per-view buckets.
            objects = {o.Name: o for o in self._near_objects(position, radius, through=True)}
            for hit in self.view.getObjectsInfo(tuple(position), radius) or ():
                obj = self._face_hit_owner(hit)
                if obj is not None and hasattr(obj, "Shape"):
                    objects[obj.Name] = obj
            camera = self.camera_key
            candidates = (grip for obj in objects.values()
                          for grip in self._near_grips((*self._owner(obj), camera), obj, None, position, radius))
            projected = self._project(candidates, modes)
        visible = {}
        for xy, (depth, grip) in projected.items():
            distance = (xy[0] - position[0]) ** 2 + (xy[1] - position[1]) ** 2
            if (not base or len(projected) > _WHOLE_SHAPE_LIMIT) and distance > (2 * radius) ** 2:
                continue
            if not visible_at(self.view, grip.point, through):
                # The virtual centre of a selected cylinder can be obscured
                # by its own wall. Another solid still occludes it in shaded mode.
                if not (base and grip.kind == "Center"
                        and self._face_hit_owner(self.view.getObjectInfo(xy) or {}) == self.face_target.source):
                    continue
            visible[xy] = depth, grip
        winner = self._closest(position, visible, radius)
        return self.finish([grip for _, grip in visible.values()], winner)

    def _resolve_xray(self, position, base, modes, radius, component_filter):
        hits = self.view.getObjectsInfo(tuple(position), radius) or ()
        # Multiple faces/edges in one ray share their object's candidate set.
        targets = {}
        for hit in hits:
            if self.accepts_hit(hit, base):
                obj = self.document.getObject(hit["Object"])
                targets.setdefault(self._owner(obj, hit), (obj, hit))
        if base:
            nearby = self._source_objects()
        else:
            nearby = self._near_objects(position, radius, through=True)
        for obj in nearby:
            if obj is not None:
                targets.setdefault(self._owner(obj), (obj, None))
        projected = {}
        camera = self.view.getCamera(), tuple(self.view.getSize())
        for owner, (obj, hit) in targets.items():
            points = self._near_grips((*owner, camera), obj, hit, position, radius)
            for xy, item in self._project(points, modes, component_filter).items():
                if xy not in projected or item[0] < projected[xy][0]:
                    projected[xy] = item
        winner = self._closest(position, projected, radius)
        candidates = [grip for depth, grip in projected.values()]
        return self.finish(candidates, winner)

    def _source_objects(self):
        pending = [self.document.getObject(name) for name in self.names]
        while pending:
            obj = pending.pop()
            if obj is None or not obj.Visibility or not getattr(obj.ViewObject, "Selectable", True):
                continue
            if obj.TypeId == "App::Part":
                pending.extend(obj.Group)
            else:
                yield obj

    def _near_grips(self, key, obj, hit, position, radius):
        """Bucket complex objects once per camera, preserving off-edge centres."""
        buckets = self.indexes.get(key)
        cell = 64
        if buckets is None:
            points = self._points(obj, hit, full=True)
            if len(points) <= _WHOLE_SHAPE_LIMIT * 2:
                return points
            buckets = {}
            for grip in points:
                x, y = self.view.getPointOnScreen(grip.point)
                buckets.setdefault((x // cell, y // cell), []).append(grip)
            self.indexes[key] = buckets
            if len(self.indexes) > 16:
                self.indexes.popitem(last=False)
        self.indexes.move_to_end(key)
        x, y = position
        reach = 2 * radius
        return (grip for i in range((x - reach) // cell, (x + reach) // cell + 1)
                for j in range((y - reach) // cell, (y + reach) // cell + 1)
                for grip in buckets.get((i, j), ()))

    def close(self):
        for action in self.display_actions:
            action.triggered.disconnect(self.clear_markers)
        self.display_actions.clear()
        Gui.removeDocumentObserver(self)
        App.removeDocumentObserver(self)
        self.markers.close()
