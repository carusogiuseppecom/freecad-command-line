"""Copy selected trimmed faces while retaining their world-space placement."""

import math
import re

import FreeCAD as App

from .drawing import coordinates
from .editing import transaction
from .move_preview import parent_placement
from .presspull import _copy_style
from .selection_filter import world_element


def _selection_faces(document, selection):
    seen = set()
    faces = []
    sources = []
    names = []
    for selected in selection:
        root = selected.Object
        if root.Document != document:
            raise ValueError("Seleziona le facce nel documento attivo.")
        for path in selected.SubElementNames or ("",):
            chain = root.getSubObjectList(path) if path else [root]
            if not chain:
                raise ValueError("La selezione non è più disponibile.")
            link_index = next((i for i, obj in enumerate(chain) if obj.isDerivedFrom("App::Link")), None)
            source = chain[-1] if link_index is None else chain[link_index]
            face = world_element(root, path)
            if face is None or face.ShapeType != "Face" or not face.isValid():
                raise ValueError("Seleziona facce o singole regioni. Su un solido indica la faccia da copiare.")
            element = path.rsplit(".", 1)[-1] or "Face1"
            tail = () if link_index is None else tuple(obj.Name for obj in chain[link_index + 1:])
            key = (source.Name, tail, element)
            if key not in seen:
                seen.add(key)
                sources.append(source)
                faces.append(face.copy())
                names.append(element)
    if not faces:
        raise ValueError("Seleziona una o più facce da copiare.")
    return tuple(sources), tuple(faces), tuple(names)


def _copy_face_style(source, element, result):
    style = source.Tip if source.isDerivedFrom("PartDesign::Body") else source
    while style is not None and style.isDerivedFrom("App::Link") and not style.ViewObject.OverrideMaterial:
        style = style.getLinkedObject()
    if style is None:
        return
    _copy_style(style, result)
    materials = getattr(style.ViewObject, "ShapeAppearance", ())
    # A direct face selection can carry an individual finish on a multi-color part.
    match = re.fullmatch(r"Face([1-9][0-9]*)", element)
    if match and len(materials) > 1 and int(match[1]) <= len(materials):
        result.ViewObject.ShapeAppearance = materials[int(match[1]) - 1]


class CopyFacePoints:
    command = "COPYFACE"
    project_to_xy = False

    def __init__(self, document, selection):
        self.document = document
        self.sources, self.faces, self._elements = _selection_faces(document, selection)
        self._source_names = tuple(source.Name for source in self.sources)
        self.last_point = None
        self.created_objects = []
        self.result = None

    @property
    def prompt(self):
        if self.last_point is None:
            count = "1 faccia" if len(self.faces) == 1 else f"{len(self.faces)} facce"
            return (f"COPYFACE · {count} · Invio per copiare sul posto, "
                    "punto base oppure @dx,dy,dz per traslare")
        return "COPYFACE · Punto di destinazione oppure @dx,dy,dz"

    def delta_at(self, point):
        if self.last_point is None or point is None:
            return App.Vector()
        return point - self.last_point

    def preview(self, point):
        return [self.last_point, point] if self.last_point is not None and point is not None else []

    def feed(self, text):
        text = text.strip()
        if not text:
            if self.last_point is not None:
                raise ValueError("Scegli il punto di destinazione.")
            return self._finish(App.Vector())
        if self.last_point is None and text.startswith("@"):
            return self._finish(coordinates(text, App.Vector(), allow_z=True))
        return self.accept_point(coordinates(text, self.last_point, allow_z=True))

    def accept_point(self, point):
        point = App.Vector(point)
        if not all(math.isfinite(value) for value in point):
            raise ValueError("Scegli un punto con coordinate finite.")
        if self.last_point is None:
            self.last_point = point
            return False
        return self._finish(self.delta_at(point))

    def _finish(self, delta):
        if not all(math.isfinite(value) for value in delta):
            raise ValueError("Lo spostamento deve avere componenti finite.")
        if any(self.document.getObject(name) != source for name, source in zip(self._source_names, self.sources)):
            raise ValueError("La selezione originale è cambiata. Ripeti COPYFACE.")
        created = []
        shift = App.Placement(delta, App.Rotation())
        with transaction(self.document, self.command):
            for source, face, element in zip(self.sources, self.faces, self._elements):
                result = self.document.addObject("Part::Feature", "CopiedFace")
                parent = source.getParent()
                if parent is not None and parent.isDerivedFrom("PartDesign::Body"):
                    parent = parent.getParent()
                if parent is not None:
                    parent.addObject(result)
                geometry = face.copy()
                geometry.Placement = parent_placement(result).inverse() * shift * face.Placement
                result.Shape = geometry
                result.Label = f"{source.Label} · {element}"
                _copy_face_style(source, element, result)
                created.append(result)
        self.created_objects = created
        self.result = ("COPYFACE · Una faccia copiata" if len(created) == 1 else
                       f"COPYFACE · {len(created)} facce copiate")
        return True
