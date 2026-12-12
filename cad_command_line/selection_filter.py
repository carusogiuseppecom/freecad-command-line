import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

from . import groups, selection_cycling
from .group_mode import group_mode
from .move_preview import parent_placement
from .navigation import primary_pointer_event


# Group expansion applies only where the command accepts a set of objects.
_GROUP_STAGES = {"MOVE", "3DROTATE", "MIRROR", "MIRROR3D", "UNION", "TRIM",
                 "subtract_tools", "explode", "region", "volume"}
_OBJECT_STAGES = _GROUP_STAGES | {"group", "ungroup", "edit", "extrude", "scale", "subtract_base",
                                  "slice", "slice_region", "slice_solid"}
_BACKGROUND = object()


class _CyclePick:
    def __init__(self, choices, screen):
        self.choices = choices
        self.screen = screen


def selection_owner(root, path, whole_bodies=False):
    chain = root.getSubObjectList(path) if path else [root]
    if not chain:
        raise ValueError("Il percorso della selezione non Ã¨ piÃ¹ disponibile.")
    for obj in chain:
        if obj.isDerivedFrom("App::Link"):
            return obj
    obj = chain[-1]
    if whole_bodies:
        body = obj.getParentGeoFeatureGroup()
        if body is not None and body.TypeId == "PartDesign::Body":
            return body
    return obj


def _accessible(obj):
    while obj is not None:
        if not obj.Visibility or not getattr(obj.ViewObject, "Selectable", True):
            return False
        obj = obj.getParentGeoFeatureGroup()
    return True


def _group_members(obj):
    records = groups.groups_for(obj)
    if not records:
        return None
    return [member for member in groups.expand(records) if _accessible(member)]


def group_pick_members(obj):
    """Members acquired by an object pick, including actual Link instances."""
    members = _group_members(obj) if group_mode.enabled else None
    return [obj] if members is None else members


class AltClickSelection(QtCore.QObject):
    """Toggle 3D picks through FreeCAD's selection API and tree rows through Qt."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.pressed = None
        self.view = None
        self.start = None
        self.group_click = None
        self.consume = False
        self.dragged = False
        self.revision = 0
        self.pick_points = {}
        self.cycle_menu = None
        self.face_delete = QtGui.QAction("Elimina facce", self)
        self.face_delete.setObjectName("CadLine_DeleteFaces")
        self.face_delete.triggered.connect(panel.delete_faces)
        self.hidden_delete_actions = set()
        Gui.Selection.addObserver(self, 0)
        group_mode.changed.connect(self.invalidate)
        panel.selection_filter.changed.connect(self.invalidate)
        panel.selection_filter.changed.connect(self.update_face_delete)
        QtWidgets.QApplication.instance().installEventFilter(self)
        self.update_face_delete()

    def invalidate(self, *_):
        self.revision += 1
        if self.cycle_menu is not None:
            self.cycle_menu.close()
            self.cycle_menu = None
        self.pressed = self.view = self.group_click = None
        self.pick_points.clear()

    def clearSelection(self, *_):
        self.pick_points.clear()

    setSelection = clearSelection

    def removeSelection(self, document, name, path, *_):
        if self.pick_points:
            doc = App.listDocuments().get(document)
            root = doc.getObject(name) if doc else None
            if root is not None:
                try:
                    self.pick_points.pop(selection_owner(root, path, True), None)
                except (ValueError, ReferenceError, RuntimeError):
                    self.pick_points.clear()

    addSelection = removeSelection

    def point_for(self, obj):
        """Recover the world hit when FreeCAD drops PickedPoints for a whole object."""
        cached = self.pick_points.get(obj)
        document = Gui.activeDocument()
        if cached and document and obj.Document == App.ActiveDocument and cached[0] == document.activeView():
            return App.Vector(*cached[1])
        return None

    def close(self):
        QtWidgets.QApplication.instance().removeEventFilter(self)
        Gui.Selection.removeObserver(self)
        group_mode.changed.disconnect(self.invalidate)
        self.panel.selection_filter.changed.disconnect(self.invalidate)
        self.panel.selection_filter.changed.disconnect(self.update_face_delete)
        self.restore_native_delete()
        self.invalidate()
        self.deleteLater()

    def update_face_delete(self, *_):
        if self.panel.selection_filter.currentData() != "Face":
            self.restore_native_delete()
            return
        native = Gui.Command.get("Std_Delete")
        if native is None:
            return
        for action in native.getAction():
            self.face_delete.setShortcuts(action.shortcuts())
            self.face_delete.setShortcutContext(action.shortcutContext())
            for widget in action.associatedObjects():
                if isinstance(widget, QtWidgets.QMenu) and self.face_delete not in widget.actions():
                    widget.insertAction(action, self.face_delete)
            if action.isVisible():
                self.hidden_delete_actions.add(action)
                action.setVisible(False)

    def restore_native_delete(self):
        for widget in self.face_delete.associatedObjects():
            widget.removeAction(self.face_delete)
        for action in self.hidden_delete_actions:
            try:
                action.setVisible(True)
            except RuntimeError:
                pass  # Qt may have rebuilt the menu during a workbench switch.
        self.hidden_delete_actions.clear()

    def toggle_pick(self, view, widget, position):
        document = Gui.activeDocument()
        if document is None or document.activeView() != view:
            return
        ratio = widget.devicePixelRatioF()
        screen = round(position.x() * ratio), view.getSize()[1] - 1 - round(position.y() * ratio)
        doc = App.ActiveDocument
        gate = self.panel.selection_filter
        # A native topology gate looks past an ineligible hit. Alt+click must
        # do the same, e.g. for an edge seen through a front face in X-ray.
        hits = view.getObjectsInfo(screen) if gate.currentData() else (view.getObjectInfo(screen),)
        for hit in hits or ():
            if not hit or not hit.get("Object"):
                continue
            root = hit.get("ParentObject") or doc.getObject(hit["Object"])
            path = hit.get("SubName") or hit.get("Component", "")
            if (root is not None and _accessible(selection_owner(root, path))
                    and gate.allow(doc, root, path)):
                break
        else:
            return
        stage = self.panel.selection
        whole = not gate.currentData() and (stage is None or stage.mode in ("MOVE", "group", "ungroup"))
        owner = selection_owner(root, path, True) if whole else None
        matches = []
        for item in Gui.Selection.getSelectionEx(doc.Name, 0):
            for sub in item.SubElementNames or ("",):
                if ((item.Object == root and sub == path) or
                        (whole and selection_owner(item.Object, sub, True) == owner)):
                    matches.append((item.Object, sub))
        if matches:
            for obj, sub in matches:
                Gui.Selection.removeSelection(obj, sub)
            return
        if whole:
            Gui.Selection.addSelection(doc.Name, owner.Name, "", hit["x"], hit["y"], hit["z"])
        else:
            Gui.Selection.addSelection(doc.Name, root.Name, path, hit["x"], hit["y"], hit["z"])

    @staticmethod
    def toggle_row(tree, position):
        index = tree.indexAt(position.toPoint())
        if not index.isValid() or not (index.flags() & QtCore.Qt.ItemFlag.ItemIsSelectable):
            return
        selection = tree.selectionModel()
        flags = QtCore.QItemSelectionModel.SelectionFlag
        selection.setCurrentIndex(index, flags.NoUpdate)
        selection.select(index, flags.Toggle | flags.Rows)

    def object_stage(self):
        if self.panel.selection_filter.currentData():
            return False
        stage = self.panel.selection
        return stage is None or stage.mode in _OBJECT_STAGES

    def idle_selection(self):
        return (self.panel.selection is None and self.panel.point_command is None and not self.panel.fillet
                and not self.panel.measure_menu and not self.panel.dwg.busy)

    def expand_groups(self):
        stage = self.panel.selection
        return group_mode.enabled and (stage is None or stage.mode in _GROUP_STAGES)

    def ambiguous_pick(self, view, widget, event):
        stage = self.panel.selection
        if selection_cycling.mode() != 2 or not (self.idle_selection() or stage is not None):
            return None
        key = self.panel.selection_filter.currentData()
        if stage is not None and not key and not self.object_stage():
            return None  # Let commands with their own subelement picker handle the click.
        if key == "Face" and ((stage is not None and stage.mode == "MOVE")
                              or event.modifiers() == QtCore.Qt.KeyboardModifier.AltModifier):
            return None  # MOVE and Alt+click already pick a face or a grip directly.
        ratio = widget.devicePixelRatioF()
        pos = event.position()
        screen = round(pos.x() * ratio), view.getSize()[1] - 1 - round(pos.y() * ratio)
        choices = selection_cycling.candidates(view, App.ActiveDocument, screen, key)
        return _CyclePick(choices, screen) if len(choices) > 1 else None

    def choose_overlap(self, view, click, position, additive):
        doc, stage, revision = App.ActiveDocument, self.panel.selection, self.revision

        def current():
            return (revision == self.revision and doc == App.ActiveDocument and stage is self.panel.selection
                    and self.panel.point_command is None and Gui.activeDocument() is not None
                    and Gui.activeDocument().activeView() == view)

        def pick(choice):
            if not current():
                return
            try:
                if doc.getObject(choice.owner.Name) != choice.owner or choice.root.Document != doc:
                    return
                if choice.path and not choice.root.getSubObject(choice.path):
                    return
            except (ReferenceError, RuntimeError):
                return  # The object was removed while the popup was open.
            point = tuple(choice.hit[k] for k in ("x", "y", "z"))
            if stage is not None and stage.mode == "MOVE" and not additive:
                if self.panel.selection_filter.currentData() == "Face":
                    self.panel.grab_face(stage, choice.hit)
                else:
                    self.panel.grab_move(stage, choice.owner.Name, choice.hit["Component"],
                                         App.Vector(*point), click.screen)
            elif not choice.path:
                before = set(selected_objects(doc, whole_bodies=True)) if additive else set()
                self.finish_object_click((doc, stage, revision, choice.owner, additive, before, point))
            else:
                root, path = choice.root, choice.path
                if additive and any(item.Object == root and path in item.SubElementNames
                                    for item in Gui.Selection.getSelectionEx(doc.Name, 0)):
                    Gui.Selection.removeSelection(root, path)
                else:
                    if not additive:
                        Gui.Selection.clearSelection(doc.Name)
                    Gui.Selection.addSelection(doc.Name, root.Name, path, *point)

        def clear():
            if current():
                Gui.Selection.clearSelection(doc.Name)

        self.cycle_menu = selection_cycling.choose(Gui.getMainWindow(), position, click.choices, pick, clear)
        self.cycle_menu.aboutToHide.connect(self.forget_menu)

    def forget_menu(self):
        self.cycle_menu = None

    def record_object_click(self, doc, view, widget, position, additive):
        stage = self.panel.selection
        idle_click = view is not None and not additive and self.idle_selection()
        objects = self.object_stage()
        if not objects and not idle_click:
            return None
        if view is not None and not additive and stage is not None and stage.mode == "MOVE":
            return None
        owner = None
        point = None
        if view is not None:
            ratio = widget.devicePixelRatioF()
            xy = round(position.x() * ratio), view.getSize()[1] - 1 - round(position.y() * ratio)
            hit = view.getObjectInfo(xy) or {}
            if not hit.get("Object") and not hit.get("ParentObject"):
                return _BACKGROUND if idle_click else None
            if not objects:
                return None  # The native topology gate handles this model hit.
            root = hit.get("ParentObject") or (doc.getObject(hit["Object"]) if hit.get("Object") else None)
            if root is None:
                return None
            owner = selection_owner(root, hit.get("SubName") or hit.get("Component", ""), True)
            if not _accessible(owner):
                return None
            point = (hit["x"], hit["y"], hit["z"])
        else:
            if not self.expand_groups():
                return None
            tree = widget.parentWidget()
            index = tree.indexAt(position.toPoint())
            if not index.isValid() or not (index.flags() & QtCore.Qt.ItemFlag.ItemIsSelectable):
                return None
            if position.x() < tree.visualRect(index).left():
                return None  # The tree's disclosure arrow expands or collapses a branch.
        before = set(selected_objects(doc, whole_bodies=True)) if additive or view is None else set()
        return doc, stage, self.revision, owner, additive, before, point

    def finish_background_click(self, view):
        document = Gui.activeDocument()
        if not self.idle_selection() or document is None or document.activeView() != view:
            return
        # Older deferred object picks must not restore a just-cleared selection.
        self.revision += 1
        revision = self.revision
        doc = App.ActiveDocument
        if doc is None or not Gui.Selection.hasSelection(doc.Name):
            return

        def release(info):
            if (info["Button"] == "BUTTON1" and info["State"] == "UP" and revision == self.revision
                    and App.ActiveDocument == doc and Gui.activeDocument().activeView() == view):
                hit = view.getObjectInfo(info["Position"]) or {}
                if not hit.get("Object") and not hit.get("ParentObject"):
                    Gui.Selection.clearSelection(doc.Name)

        # The navigation cube handles its clicks before they reach Coin. Only
        # an actual release in the model scene is eligible to clear selection.
        handle = view.addEventCallback("SoMouseButtonEvent", release)

        def detach():
            try:
                view.removeEventCallback("SoMouseButtonEvent", handle)
            except (ReferenceError, RuntimeError):
                pass  # The view closed before the next Qt event loop.

        QtCore.QTimer.singleShot(0, detach)

    def finish_object_click(self, click):
        doc, stage, revision, owner, additive, before, point = click
        if (revision != self.revision or App.ActiveDocument != doc or self.panel.point_command is not None
                or self.panel.selection is not stage or not self.object_stage()):
            return
        if owner is None:
            # Use FreeCAD's selection resolution for tree rows. Labels can be
            # duplicated and multiple rows can refer to an instance or source.
            after = set(selected_objects(doc, whole_bodies=True))
            changed = before ^ after if additive else after
            if len(changed) != 1:
                return
            owner = changed.pop()
            members = _group_members(owner)
            if members is None:
                return
        else:
            members = group_pick_members(owner) if self.expand_groups() else [owner]
            Gui.Selection.clearPreselection()
        if additive:
            remove = set(members) | {owner}
            # A native Ctrl pick can leave both the old whole-object entry and
            # a new edge entry. The aggregated SelectionEx only lists the edge.
            for obj in remove:
                Gui.Selection.removeSelection(obj)
            for item in Gui.Selection.getSelectionEx(doc.Name, 0):
                for sub in item.SubElementNames or ("",):
                    if selection_owner(item.Object, sub, True) in remove:
                        Gui.Selection.removeSelection(item.Object, sub)
            if set(members).issubset(before):
                return
        else:
            Gui.Selection.clearSelection()
        for obj in members:
            if obj == owner and point is not None:
                Gui.Selection.addSelection(doc.Name, obj.Name, "", *point)
                self.pick_points[obj] = (Gui.activeDocument().activeView(), point)
            else:
                Gui.Selection.addSelection(obj)

    def eventFilter(self, watched, event):
        types = QtCore.QEvent.Type
        kind = event.type()
        if self.hidden_delete_actions and kind == types.Show and isinstance(watched, QtWidgets.QMenu):
            for action in watched.actions():
                if action in self.hidden_delete_actions and self.face_delete not in watched.actions():
                    watched.insertAction(action, self.face_delete)
        if kind == types.ApplicationDeactivate:
            self.invalidate()
        if kind in (types.ShortcutOverride, types.KeyPress):
            stage = self.panel.selection
            if (stage is not None and stage.mode in ("MOVE", "group", "ungroup") and
                    event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter) and
                    not event.modifiers() and isinstance(watched, QtWidgets.QWidget)):
                tree = watched if watched.inherits("Gui::TreeWidget") else watched.parentWidget()
                if tree is None or not tree.inherits("Gui::TreeWidget") or watched not in (tree, tree.viewport()):
                    return False
                event.accept()
                if kind == types.KeyPress:
                    self.panel.confirm_selection()
                return True
            return False
        left = QtCore.Qt.MouseButton.LeftButton
        if kind == types.MouseMove:
            if self.pressed is watched and event.buttons() & left:
                if event.buttons() != left:
                    self.pressed = self.view = self.group_click = None
                    return False
                if (event.position() - self.start).manhattanLength() > QtWidgets.QApplication.startDragDistance():
                    self.dragged = True
            return self.consume and self.pressed is watched and bool(event.buttons() & left)
        if kind not in (types.MouseButtonPress, types.MouseButtonRelease, types.MouseButtonDblClick):
            return False
        if event.button() != left or not primary_pointer_event(event):
            self.pressed = self.view = self.group_click = None
            return False  # Native CAD navigation also uses left+middle/right chords.
        if kind == types.MouseButtonRelease:
            if self.pressed is not watched:
                return False
            view, click, consume = self.view, self.group_click, self.consume
            self.pressed = self.view = self.group_click = None
            if self.dragged or (event.position() - self.start).manhattanLength() > QtWidgets.QApplication.startDragDistance():
                return consume
            if isinstance(click, _CyclePick):
                self.choose_overlap(view, click, event.globalPosition().toPoint(), bool(event.modifiers()))
                return True
            if click is _BACKGROUND:
                if not event.modifiers():
                    self.finish_background_click(view)
                return False
            if consume and view is None:
                self.toggle_row(watched.parentWidget(), event.position())
            elif consume and click is None:
                self.toggle_pick(view, watched, event.position())
            if click is not None:
                if view is None or not consume:
                    # Preserve native drag and double-click handling. Normalize an
                    # ordinary click after the view/tree has processed its release.
                    QtCore.QTimer.singleShot(0, lambda: self.finish_object_click(click))
                else:
                    self.finish_object_click(click)
            return consume
        # Qt can propagate one press from the GL canvas up through the viewer
        # and MDI window. Keep tracking the widget that will receive the release.
        if (self.pressed is not None and isinstance(watched, QtWidgets.QWidget)
                and watched.isAncestorOf(self.pressed)):
            return False
        self.pressed = self.view = self.group_click = None
        modifiers = QtCore.Qt.KeyboardModifier
        mod = event.modifiers()
        alt = mod == modifiers.AltModifier
        if ((not alt and (kind == types.MouseButtonDblClick
                          or mod not in (modifiers.NoModifier, modifiers.ControlModifier))) or
                self.panel.point_command is not None or not isinstance(watched, QtWidgets.QWidget) or
                QtWidgets.QApplication.activeModalWidget() or QtWidgets.QApplication.activePopupWidget()):
            return False
        document = Gui.activeDocument()
        if document is None or document.getInEdit() or Gui.Control.activeDialog():
            return False
        parent = watched.parentWidget()
        view = document.activeView()
        if hasattr(view, "graphicsView") and (watched == view.graphicsView() or
                (watched.inherits("QOpenGLWidget") and parent == view.graphicsView())):
            self.view = view
        elif parent is None or not parent.inherits("Gui::TreeWidget") or watched != parent.viewport():
            return False
        if self.view is not None:
            tool = getattr(Gui.activeWorkbench(), "cartesian", None)
            if not mod and tool is not None and tool.press_handle(self.view, event):
                self.revision += 1
                self.view = None
                return True
            cycle = self.ambiguous_pick(self.view, watched, event)
            if cycle is not None:
                self.revision += 1
                self.group_click = cycle
                self.pressed, self.start = watched, event.position()
                self.consume, self.dragged = True, False
                return True
        self.group_click = self.record_object_click(App.ActiveDocument, self.view, watched, event.position(), bool(mod))
        if not alt and self.group_click is None:
            self.view = None
            return False
        self.consume = alt or (self.view is not None and self.panel.selection is not None)
        self.pressed = watched
        self.start = event.position()
        self.dragged = False
        return self.consume


def world_element(root, path):
    """Return a selected face or vertex in world space, retaining link instances."""
    shape = Part.getShape(root, path, needSubElement=True, noElementMap=True)
    if shape.isNull():
        return None
    if shape.ShapeType in ("Compound", "Shell") and not shape.Solids and len(shape.Faces) == 1:
        shape = shape.Faces[0]
    if shape.ShapeType not in ("Face", "Vertex"):
        return None
    if root.getParentGeoFeatureGroup() is not None:
        shape = shape.copy()
        shape.Placement = parent_placement(root) * shape.Placement
    return shape


def selected_objects(document, *, whole_bodies=False):
    """Resolve picks to document objects while preserving selected link instances."""
    objects = []
    for selected in Gui.Selection.getSelectionEx(document.Name, 0):
        root = selected.Object
        for path in selected.SubElementNames or ("",):
            obj = selection_owner(root, path, whole_bodies)
            if obj.Document != document:
                raise ValueError("Seleziona un oggetto o un collegamento nel documento attivo.")
            if obj not in objects:
                objects.append(obj)
    return objects
