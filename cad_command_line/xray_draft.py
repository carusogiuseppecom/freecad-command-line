"""Use Draft's native snap modes on geometry visible through an X-ray surface."""

import FreeCADGui as Gui
import Part
from draftguitools.gui_snapper import Snapper
from draftutils import params


_OBJECT_MODES = {"Endpoint", "Midpoint", "Center", "Perpendicular", "Intersection",
                 "Angle", "Special", "Near", "Extension", "Parallel"}


def _hits(view, screen, radius, include, index):
    raw = view.getObjectsInfo(screen, radius) or ()
    cycled = index % len(raw) if index and raw else None
    ordered = {}
    for i, hit in enumerate(raw):
        if not hit.get("Object") or not hit.get("Component") or (include and not include(hit)):
            continue
        key = hit.get("ParentObject"), hit["Object"], hit.get("SubName", hit["Component"])
        # A wire behind a face is often the intended intersection or perpendicular.
        # A manually cycled subelement still wins a tie at the same screen point.
        order = (i != cycled, hit["Component"].startswith("Face"), i)
        if key not in ordered or order < ordered[key][0]:
            ordered[key] = order, i == cycled, hit
    return [(selected, hit) for _, selected, hit in sorted(ordered.values(), key=lambda item: item[0])]


class _Candidate(Snapper):
    """Evaluate native object snap definitions without touching the displayed trackers."""

    def __init__(self, native, names, subelements):
        self.__dict__ = native.__dict__.copy()
        self.tracker = self.trackLine = None
        self.lastObj = list(names)
        self.lastObjSubelements = list(subelements)
        self.pick_points = {}

    def setCursor(self, mode=None):
        self.cursorMode = mode

    def setArchDims(self, *_):
        pass

    def cstr(self, lastpoint, constrain, point):
        return point  # Apply constraints and draw the marker only for the winner.

    def toWP(self, point):
        projected = super().toWP(point)
        if point != projected:
            self.pick_points.setdefault(tuple(projected), []).append(point)
        return projected

    def snapToCenter(self, shape):
        # Draft can acquire a center from designated points on an arc.
        candidates = super().snapToCenter(shape)
        for handle, _, center in candidates:
            self.pick_points.setdefault(tuple(center), []).append(handle)
        return candidates


class _RaySnap(Snapper):
    """Run Draft's normal snap pass with its single-object lookup replaced.

    The pass uses the live Snapper's trackers, constraints and working state.
    Its ray, preselected hit and object-cycle index are local to this invocation.
    """

    __slots__ = ("native", "view", "screen", "radius_px", "hits", "snapObjectIndex",
                 "lastObj", "lastObjSubelements", "lastExtensions")

    def __init__(self, native, view, screen, radius, include):
        self.__dict__ = native.__dict__
        self.native = native
        self.view = view
        self.screen = screen
        self.radius_px = radius
        self.snapObjectIndex = native.snapObjectIndex
        history = list(zip(native.lastObj, native.lastObjSubelements))
        if include:
            history = [(obj, sub) for obj, sub in history if include({"Object": obj, "Component": sub})]
        self.lastObj = [obj for obj, sub in history]
        self.lastObjSubelements = [sub for obj, sub in history]
        self.lastExtensions = native.lastExtensions if len(history) == len(native.lastObj) else []
        self.hits = (_hits(view, screen, radius, include, self.snapObjectIndex)
                     if native.isEnabled("Lock") and _OBJECT_MODES.intersection(native.active_snaps) else [])

    @property
    def snapInfo(self):
        return self.hits[0][1] if self.hits else None

    @snapInfo.setter
    def snapInfo(self, hit):
        # snap() also queries the default Coin pick radius and assigns its first
        # hit here. The expanded ray supplies our eligible hits, including misses
        # at the narrower radius. Publish only a hit that actually wins.
        self.native.snapInfo = None

    def snapToObject(self, lastpoint, active, constrain, eline, point):
        if not active:
            return None
        native = self.native
        probe = _Candidate(native, self.lastObj, self.lastObjSubelements)
        active_modes = set(native.active_snaps)
        face_modes = active_modes.intersection({"Near", "Center", "Perpendicular", "Intersection"})
        visited = set()
        best = remembered = None
        for cycled, hit in self.hits:
            obj_key = hit.get("ParentObject"), hit["Object"]
            if hit["Component"].startswith("Face") and not face_modes:
                # With only Special, every face of a solid offers the same SnapPoints.
                if "Special" not in active_modes or obj_key in visited:
                    continue
            visited.add(obj_key)
            probe.snapInfo = hit
            probe.cursorMode = None
            probe.pick_points.clear()
            try:
                result = probe.snapToObject(lastpoint, active, constrain, eline, point)
            except (IndexError, ValueError, RuntimeError, Part.OCCError):
                continue  # A redrawn object can invalidate a previously hit subelement.
            # Draft records each visited subelement even without a match. Keep
            # this local during traversal so intersecting hidden wires see each
            # other without crowding the user's eight-object snap history.
            if not probe.lastObj:
                continue
            recent = probe.lastObj[-1], probe.lastObjSubelements[-1]
            if remembered is None:
                remembered = recent
            if result is None or probe.cursorMode is None:
                continue
            handles = probe.pick_points.get(tuple(result), (result,))
            distance = min((x - self.screen[0]) ** 2 + (y - self.screen[1]) ** 2
                           for x, y in (self.view.getPointOnScreen(handle) for handle in handles))
            passive = probe.cursorMode == "passive"
            # A broad foreground face projects exactly onto the cursor at every
            # pixel. Prefer a nearby wire for Near unless the user cycled to
            # the face. A precise native snap still precedes every Near result.
            rank = passive, passive and not cycled, passive and hit["Component"].startswith("Face"), distance
            if distance <= self.radius_px ** 2 and (best is None or rank < best[0]):
                best = rank, result, probe.cursorMode, hit, recent
                if not passive and distance == 0:
                    break
        if best:
            _, result, mode, native.snapInfo, remembered = best
        if remembered:
            obj, sub = remembered
            previous = [(o, s) for o, s in zip(native.lastObj, native.lastObjSubelements) if o != obj]
            previous = [*previous[-7:], (obj, sub)]
            native.lastObj, native.lastObjSubelements = map(list, zip(*previous))
        if best is None:
            return None  # Draft continues to extensions and the grid.
        if native.tracker and not native.selectMode:
            native.tracker.setCoords(result)
            native.tracker.setMarker(native.mk[mode])
            native.tracker.on()
        native.setCursor(mode)
        native.spoint = native.cstr(lastpoint, constrain, result)
        if lastpoint is not None:
            native.setArchDims(lastpoint, native.spoint)
        return native.spoint


def snap(view, screen, lastpoint=None, include_hit=None):
    """Return a Draft snap point and update its feedback without changing snap modes."""
    native = Gui.Snapper
    if native.running:
        return None
    screen = tuple(screen)
    radius = max(1, params.get_param("snapRange"))
    scan = _RaySnap(native, view, screen, radius, include_hit)
    try:
        return scan.snap(screen, lastpoint=lastpoint, active=native.isEnabled("Lock"), noTracker=True)
    finally:
        native.running = False
