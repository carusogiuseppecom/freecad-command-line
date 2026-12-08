import re

import FreeCADGui as Gui
from PySide import QtWidgets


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
