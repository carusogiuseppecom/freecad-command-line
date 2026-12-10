"""Numerical editing of the selected object's dimensions in millimetres."""

import math

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtWidgets

from .edit_dimensions import apply_dimensions
from .editing import transaction


def show_data_properties():
    """Reveal FreeCAD's own property editor for the current selection."""
    window = Gui.getMainWindow()
    tabs = window.findChild(QtWidgets.QTabWidget, "propertyTab")
    editor = window.findChild(QtWidgets.QWidget, "propertyEditorData")
    if editor is None or tabs is None or tabs.indexOf(editor) < 0:
        raise ValueError("Apri il pannello delle proprietà di FreeCAD e scegli la scheda Dati.")
    tabs.setCurrentWidget(editor)
    dock = tabs.parentWidget()
    while dock is not None and not isinstance(dock, QtWidgets.QDockWidget):
        dock = dock.parentWidget()
    if dock is not None:
        dock.show()
        dock.raise_()
    editor.setFocus()


def millimetres(text):
    try:
        value = float(text.strip().replace(",", "."))
        if math.isfinite(value):
            return value
    except ValueError:
        pass
    raise ValueError("Inserisci una misura numerica finita in mm.")


class EditDialog(QtWidgets.QDialog):
    def __init__(self, obj, values, notice=""):
        super().__init__(Gui.getMainWindow())
        self.setObjectName("CadLineEditDialog")
        self.setWindowTitle(f"EDIT · {obj.Label}")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.document = obj.Document
        self.obj = obj
        self.obj_name = obj.Name
        self.initial = values
        self.inputs = {}
        self.radial_factor = 1
        self.applied = False

        layout = QtWidgets.QVBoxLayout(self)
        if notice:
            explanation = QtWidgets.QLabel(notice)
            explanation.setWordWrap(True)
            layout.addWidget(explanation)
        form = QtWidgets.QFormLayout()
        layout.addLayout(form)
        labels = {"Length": "Lunghezza", "Width": "Larghezza", "Height": "Altezza",
                  "Radius1": "Raggio di base", "Radius2": "Raggio superiore"}
        if obj.TypeId.endswith("Torus"):
            labels.update(Radius1="Raggio centrale", Radius2="Raggio del tubo")
        for key, value in values.items():
            field = QtWidgets.QLineEdit(format(value, ".15g"))
            field.setObjectName("Edit" + key)
            self.inputs[key] = field
            if key == "Radius":
                self.radial_mode = QtWidgets.QComboBox()
                self.radial_mode.setObjectName("EditRadialMode")
                self.radial_mode.setAccessibleName("Misura radiale")
                self.radial_mode.addItems(["Raggio (mm)", "Diametro (mm)"])
                self.radial_mode.currentIndexChanged.connect(self.change_radial_mode)
                form.addRow(self.radial_mode, field)
                field.setAccessibleName("Raggio (mm)")
            else:
                form.addRow(labels[key] + " (mm)", field)

        self.error = QtWidgets.QLabel()
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        standard = QtWidgets.QDialogButtonBox.StandardButton
        buttons = QtWidgets.QDialogButtonBox(standard.Ok | standard.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        first = next(iter(self.inputs.values()))
        first.setFocus()
        first.selectAll()

    def change_radial_mode(self, index):
        field = self.inputs["Radius"]
        factor = 2 if index else 1
        try:
            initial = self.initial["Radius"]
            if field.text() == format(initial * self.radial_factor, ".15g"):
                radius = initial
            else:
                radius = millimetres(field.text()) / self.radial_factor
            value = radius * factor
            if not math.isfinite(value):
                raise ValueError("La misura supera l’intervallo numerico.")
        except ValueError as error:
            with QtCore.QSignalBlocker(self.radial_mode):
                self.radial_mode.setCurrentIndex(self.radial_factor - 1)
            self.show_error(error)
        else:
            self.radial_factor = factor
            field.setText(format(value, ".15g"))
            field.setAccessibleName(self.radial_mode.currentText())
            self.error.hide()
        field.setFocus()
        field.selectAll()

    def show_error(self, error):
        self.error.setText(str(error))
        self.error.show()

    def accept(self):
        try:
            if App.ActiveDocument != self.document or self.document.getObject(self.obj_name) != self.obj:
                raise ValueError("L’oggetto da modificare non è più attivo. Chiudi EDIT e riselezionalo.")
            changes = {}
            for key, field in self.inputs.items():
                factor = self.radial_factor if key == "Radius" else 1
                if field.text() == format(self.initial[key] * factor, ".15g"):
                    continue
                try:
                    value = millimetres(field.text()) / factor
                except ValueError:
                    field.setFocus()
                    field.selectAll()
                    raise
                if value != self.initial[key]:
                    changes[key] = value
            if changes:
                with transaction(self.document, "EDIT", recompute=False):
                    apply_dimensions(self.obj, changes)
                self.applied = True
        except (ValueError, RuntimeError, ReferenceError, OverflowError, Part.OCCError) as error:
            self.show_error(error)
            return
        super().accept()
