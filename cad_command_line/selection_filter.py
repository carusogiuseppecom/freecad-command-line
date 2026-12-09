import re

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtWidgets

from .move_preview import parent_placement


def selection_owner(root, path, whole_bodies=False):
    chain = root.getSubObjectList(path) if path else [root]
    if not chain:
        raise ValueError("Il percorso della selezione non è più disponibile.")
    for obj in chain:
        if obj.isDerivedFrom("App::Link"):
            return obj
    obj = chain[-1]
    if whole_bodies:
        body = obj.getParentGeoFeatureGroup()
        if body is not None and body.TypeId == "PartDesign::Body":
            return body
    return obj


class AltClickSelection(QtCore.QObject):
    """Toggle 3D picks through FreeCAD's selection API and tree rows through Qt."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.pressed = None
        self.view = None
        self.start = None
        QtWidgets.QApplication.instance().installEventFilter(self)

    def close(self):
        QtWidgets.QApplication.instance().removeEventFilter(self)
        self.pressed = self.view = None
        self.deleteLater()

    def toggle_pick(self, view, widget, position):
        document = Gui.activeDocument()
        if document is None or document.activeView() != view:
            return
        ratio = widget.devicePixelRatioF()
        screen = round(position.x() * ratio), view.getSize()[1] - 1 - round(position.y() * ratio)
        hit = view.getObjectInfo(screen) or {}
        if not hit.get("Object"):
            return
        doc = App.ActiveDocument
        root = hit.get("ParentObject") or doc.getObject(hit["Object"])
        path = hit.get("SubName") or hit.get("Component", "")
        gate = self.panel.selection_filter
        if (root is None or not getattr(root.ViewObject, "Selectable", True) or
                (gate.currentData() and not gate.allow(doc, root, path))):
            return
        stage = self.panel.selection
        whole = not gate.currentData() and (stage is None or stage.mode == "MOVE")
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

    def eventFilter(self, watched, event):
        types = QtCore.QEvent.Type
        kind = event.type()
        if kind == types.ApplicationDeactivate:
            self.pressed = self.view = None
        if kind in (types.ShortcutOverride, types.KeyPress):
            stage = self.panel.selection
            if (stage is not None and stage.mode == "MOVE" and
                    event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter) and
                    not event.modifiers() and watched.inherits("Gui::TreeWidget")):
                event.accept()
                if kind == types.KeyPress:
                    self.panel.confirm_selection()
                return True
            return False
        left = QtCore.Qt.MouseButton.LeftButton
        if kind == types.MouseMove:
            return self.pressed is watched and bool(event.buttons() & left)
        if kind not in (types.MouseButtonPress, types.MouseButtonRelease, types.MouseButtonDblClick) or event.button() != left:
            return False
        if kind == types.MouseButtonRelease:
            if self.pressed is not watched:
                return False
            view = self.view
            self.pressed = self.view = None
            if (event.position() - self.start).manhattanLength() > QtWidgets.QApplication.startDragDistance():
                return True
            if view is None:
                self.toggle_row(watched.parentWidget(), event.position())
            else:
                self.toggle_pick(view, watched, event.position())
            return True
        self.pressed = self.view = None
        if (event.modifiers() != QtCore.Qt.KeyboardModifier.AltModifier or
                self.panel.point_command is not None or not isinstance(watched, QtWidgets.QWidget) or
                QtWidgets.QApplication.activeModalWidget() or QtWidgets.QApplication.activePopupWidget()):
            return False
        document = Gui.activeDocument()
        if document is None or document.getInEdit():
            return False
        parent = watched.parentWidget()
        view = document.activeView()
        if hasattr(view, "graphicsView") and (watched == view.graphicsView() or
                (watched.inherits("QOpenGLWidget") and parent == view.graphicsView())):
            self.view = view
        elif parent is None or not parent.inherits("Gui::TreeWidget") or watched != parent.viewport():
            return False
        self.pressed = watched
        self.start = event.position()
        return True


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


class SubselectionFilter(QtWidgets.QComboBox):
    """Use FreeCAD's native picking gate for the selected topology type."""

    def __init__(self, parent):
        super().__init__(parent)
        self.addItem("Tutto", "")
        self.addItem("Vertici", "Vertex")
        self.addItem("Spigoli", "Edge")
        self.addItem("Facce", "Face")
        self.setAccessibleName("Filtro di selezione")
        self.setToolTip("Scegli quali elementi puoi selezionare nella vista 3D")
        self.gated = False
        self.currentIndexChanged.connect(self.apply_filter)

    def allow(self, document, obj, sub):
        element = (sub or "").split(".")[-1]
        return bool(re.fullmatch(self.currentData() + r"[1-9][0-9]*", element))

    def apply_filter(self, index):
        if self.gated:
            Gui.Selection.removeSelectionGate()
            self.gated = False
        if self.itemData(index):
            Gui.Selection.addSelectionGate(self)
            self.gated = True
