import re

import FreeCADGui as Gui
from PySide import QtWidgets


def selected_objects(document, *, whole_bodies=False):
    """Resolve picks to document objects while preserving selected link instances."""
    objects = []
    for selected in Gui.Selection.getSelectionEx(document.Name, 0):
        root = selected.Object
        for path in selected.SubElementNames or ("",):
            chain = root.getSubObjectList(path) if path else [root]
            if not chain:
                raise ValueError("Il percorso della selezione non è più disponibile.")
            obj = next((item for item in chain if item.isDerivedFrom("App::Link")), None)
            if obj is None:
                obj = chain[-1]
                if whole_bodies:
                    body = obj.getParentGeoFeatureGroup()
                    if body is not None and body.TypeId == "PartDesign::Body":
                        obj = body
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
