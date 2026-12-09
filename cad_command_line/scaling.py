"""Uniform scaling about a world-space pivot, with typed and measured factors."""

import math
from itertools import product

import FreeCAD as App

from .drawing import TOLERANCE, coordinates, number
from .editing import transaction
from .move_preview import parent_placement
from .presspull import _copy_style


class ScalePoints:
    command = "SCALE"
    project_to_xy = False

    def __init__(self, document, obj):
        if obj is None or obj.Document != document or App.ActiveDocument != document:
            raise ValueError("Seleziona un oggetto nel documento attivo.")
        parent = obj.getParentGeoFeatureGroup()
        if parent is not None and parent.isDerivedFrom("PartDesign::Body"):
            if parent.Tip != obj:
                raise ValueError("Seleziona il risultato corrente del Body.")
            obj = parent
        shape = getattr(obj, "Shape", None)
        if shape is None or shape.isNull() or not hasattr(obj, "Placement"):
            raise ValueError("Scegli un oggetto con geometria da scalare.")
        self.document = document
        self.source = obj
        self.source_name = obj.Name
        self.world_shape = shape.copy()
        self.world_shape.Placement = parent_placement(obj) * self.world_shape.Placement
        self.last_point = None
        self.reference_length = None
        self.choosing_reference = False
        self.result = None
        self.applied_factor = None

    @property
    def prompt(self):
        if self.last_point is None:
            return "SCALE · Indica il punto base"
        if self.choosing_reference:
            return "SCALE · Clicca il riferimento per 1× o digita la lunghezza in mm"
        return (f"SCALE · Fattore positivo o clic sulla destinazione "
                f"({self.reference_length:.7g} mm dal punto base = 1×, R per cambiare riferimento)")

    def factor_at(self, point):
        if self.last_point is None or self.choosing_reference or point is None:
            return None
        distance = (point - self.last_point).Length
        if distance <= TOLERANCE or not math.isfinite(distance):
            return None
        return distance / self.reference_length

    def preview(self, point):
        return (self.last_point, point) if self.last_point is not None else ()

    def set_reference(self, distance):
        if not math.isfinite(distance) or distance <= TOLERANCE:
            raise ValueError("Il riferimento deve avere una lunghezza positiva.")
        self.reference_length = distance
        self.choosing_reference = False
        return False

    def accept_point(self, point):
        if not all(math.isfinite(value) for value in point):
            raise ValueError("Indica un punto finito.")
        if self.last_point is None:
            self.last_point = point
            box = self.world_shape.BoundBox
            corners = product((box.XMin, box.XMax), (box.YMin, box.YMax), (box.ZMin, box.ZMax))
            distance = max((App.Vector(*corner) - point).Length for corner in corners)
            return self.set_reference(distance if distance > TOLERANCE else 1.0)
        if self.choosing_reference:
            return self.set_reference((point - self.last_point).Length)
        factor = self.factor_at(point)
        if factor is None:
            raise ValueError("Scegli una destinazione diversa dal punto base.")
        return self.finish(factor)

    def feed(self, text):
        text = text.strip()
        if not text:
            return False
        if self.last_point is None:
            return self.accept_point(coordinates(text, None, allow_z=True))
        if text.upper() in ("R", "RIFERIMENTO", "REFERENCE"):
            self.choosing_reference = True
            return False
        if self.choosing_reference:
            if text.startswith("@") or text.count(",") == 2:
                return self.accept_point(coordinates(text, self.last_point, allow_z=True))
            return self.set_reference(number(text.replace(",", ".")))
        return self.finish(number(text.replace(",", ".")))

    def finish(self, factor):
        if not math.isfinite(factor) or factor <= 0:
            raise ValueError("Il fattore di scala deve essere un numero finito maggiore di zero.")
        source = self.document.getObject(self.source_name)
        if source != self.source or App.ActiveDocument != self.document:
            raise ValueError("L'oggetto o il documento di partenza è cambiato. Ripeti SCALE.")
        if factor == 1:
            self.result, self.applied_factor = source, factor
            return True
        parent = source.getParent()
        # Part::Scale scales in the source parent's frame about that frame's
        # origin, then removes the source placement. Restore it and offset the
        # result by (1 - factor) * pivot for an arbitrary centre of scaling.
        pivot = parent_placement(source).inverse().multVec(self.last_point)
        shift = App.Placement(pivot * (1 - factor), App.Rotation())
        style = source.Tip if source.isDerivedFrom("PartDesign::Body") else source
        with transaction(self.document, "SCALE"):
            result = self.document.addObject("Part::Scale", "Scale")
            if parent is not None:
                parent.addObject(result)
            result.Base = source
            result.Uniform = True
            result.UniformScale = factor
            result.Placement = shift * source.Placement
            self.document.recompute()
            shape = result.Shape
            if "Invalid" in result.State or shape.isNull() or not shape.isValid():
                raise ValueError("FreeCAD non riesce a generare la geometria a questa scala.")
            result.Label = f"{source.Label} · SCALE"
            if hasattr(style, "ShapeMaterial"):
                result.ShapeMaterial = style.ShapeMaterial
            _copy_style(style, result)
            while style.isDerivedFrom("App::Link") and not style.ViewObject.OverrideMaterial:
                style = style.getLinkedObject()
            materials = getattr(style.ViewObject, "ShapeAppearance", ())
            if len(materials) > 1 and len(materials) == len(shape.Faces):
                result.ViewObject.ShapeAppearance = materials
            source.Visibility = False
            result.Visibility = True
        self.result, self.applied_factor = result, factor
        return True
