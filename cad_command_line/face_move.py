"""Resolve face picks and apply direct edits in the selected instance's frame."""

import re
from functools import cached_property

import FreeCAD as App
import Part

from . import groups
from .drawing import TOLERANCE
from .editing import transaction
from .move_preview import parent_placement
from .presspull import _copy_style, _linked_face_name


def _resolve(root, path):
    name = path.rsplit(".", 1)[-1]
    if not re.fullmatch(r"Face[1-9]\d*", name):
        raise ValueError("Con il filtro Face, seleziona una faccia del solido.")
    chain = root.getSubObjectList(path)
    if not chain:
        raise ValueError("La faccia selezionata non è più disponibile.")
    for index, obj in enumerate(chain):
        if obj.isDerivedFrom("App::Link"):
            if obj != chain[-1]:
                name = _linked_face_name(obj, path.split(".", index)[-1])
            return obj, name
    source = chain[-1]
    if source.isDerivedFrom("PartDesign::Body"):
        tip = source.Tip
        if tip is None:
            raise ValueError("Il Body non contiene un risultato modificabile.")
        # Body.Shape carries the Tip in the Body frame. Resolve the face on
        # the Tip, including its own placement, before making a new feature.
        face = source.Shape.getElement(name)
        candidate = tip.Shape.getElement(name).copy(False)
        candidate.Placement = source.Placement * candidate.Placement
        area_tol = max(TOLERANCE**2, 1e-9 * face.Area)
        if ((candidate.CenterOfMass - face.CenterOfMass).Length > TOLERANCE
                or abs(candidate.Area - face.Area) > area_tol
                or abs(face.common(candidate).Area - face.Area) > area_tol):
            raise ValueError("Seleziona la faccia direttamente sul risultato corrente del Body.")
        source = tip
    return source, name


class FaceTarget:
    def __init__(self, source, names):
        self.source = source
        self.names = tuple(dict.fromkeys(names))
        self.original = source.Shape
        if not self.original.Solids:
            raise ValueError("MOVE con il filtro Face richiede una faccia di un solido.")
        self.body = source.getParentGeoFeatureGroup()
        if self.body is not None and not self.body.isDerivedFrom("PartDesign::Body"):
            self.body = None
        if self.body is not None and self.body.Tip != source:
            raise ValueError("Seleziona la faccia del risultato corrente (Tip) del Body.")
        parent = parent_placement(source)
        self.frame = parent * self.original.Placement
        faces = []
        for name in self.names:
            face = self.original.getElement(name)
            if not self.original.ancestorsOfType(face, Part.Solid):
                raise ValueError("La faccia selezionata non appartiene a un solido.")
            if not parent.isIdentity():
                face = face.copy(False)
                face.Placement = parent * face.Placement
            faces.append(face)
        self.world_faces = tuple(faces)
        self.center = sum((face.CenterOfMass * face.Area for face in faces), App.Vector()) / sum(
            face.Area for face in faces)

    @cached_property
    def local_shape(self):
        shape = self.original.copy(False)
        shape.Placement = App.Placement()
        return shape

    @cached_property
    def _opening_normal(self):
        from .face_geometry import _pocket

        faces = [self.local_shape.getElement(name) for name in self.names]
        owners = self.local_shape.ancestorsOfType(faces[0], Part.Solid)
        if len(owners) == 1:
            try:
                _, _, _, _, normal = _pocket(owners[0], faces)
                return self.frame.Rotation.multVec(normal)
            except (ValueError, Part.OCCError):
                pass  # A non-prismatic face has no opening plane to project onto.
        return None

    def snap_destination(self, base, reference):
        """Resolve a geometric reference in the actual degrees of freedom of the edit."""
        delta = reference - base
        if len(self.world_faces) == 1:
            plane = self.world_faces[0].findPlane()
            if plane is not None:
                distance = delta.dot(plane.Axis)
                if abs(distance) > TOLERANCE:
                    return base + plane.Axis * distance
        normal = self._opening_normal
        return reference - normal * delta.dot(normal) if normal is not None else reference

    def _modified(self, delta):
        from .face_geometry import move_faces

        try:
            return move_faces(self.local_shape, self.names, self.frame.Rotation.inverted().multVec(delta))
        except Part.OCCError as error:
            raise ValueError("La distanza scelta non produce un solido valido.") from error

    def preview(self, delta):
        shape = self._modified(delta)
        shape.Placement = self.frame * shape.Placement
        return shape

    def check_current(self, document):
        if document != App.ActiveDocument or self.source.Document != document or not self.source.Name:
            raise ValueError("La selezione è cambiata. Ripeti MOVE.")
        if self.body is not None and self.body.Tip != self.source:
            raise ValueError("Il risultato del Body è cambiato. Ripeti MOVE.")
        shape = self.source.Shape
        if not (parent_placement(self.source) * shape.Placement).isSame(self.frame, TOLERANCE):
            raise ValueError("La posizione del solido è cambiata. Ripeti MOVE.")
        if shape.isEqual(self.original):
            return
        # An App::Link can rebuild its instance shape on every property read.
        # Compare its BRep only on confirmation, never on a mouse move.
        if (self.source.isDerivedFrom("App::Link")
                and shape.exportBrepToString() == self.original.exportBrepToString()):
            return
        raise ValueError("La geometria è cambiata dopo la selezione. Ripeti MOVE.")


def face_targets(document, selection=None):
    if selection is None:
        import FreeCADGui as Gui
        selection = Gui.Selection.getSelectionEx(document.Name, 0)
    targets = {}
    for item in selection:
        if item.Object.Document != document or not item.SubElementNames:
            raise ValueError("Con il filtro Face, clicca una faccia nella vista 3D.")
        for path in item.SubElementNames:
            obj, name = _resolve(item.Object, path)
            targets.setdefault(obj, []).append(name)
    if len(targets) != 1:
        raise ValueError("Seleziona una o più facce dello stesso oggetto.")
    return FaceTarget(*next(iter(targets.items())))


def target_from_hit(document, hit):
    if not hit:
        raise ValueError("Clicca una faccia del solido.")
    root = hit.get("ParentObject") or document.getObject(hit.get("Object", ""))
    if root is None or root.Document != document:
        raise ValueError("La faccia selezionata non è più disponibile.")
    obj, name = _resolve(root, hit.get("SubName") or hit.get("Component", ""))
    return FaceTarget(obj, [name])


def apply_face_move(document, target, delta):
    target.check_current(document)
    source, body = target.source, target.body
    result_shape = target._modified(delta)
    # Boolean operations can return a located child. Bake that location into
    # its geometry so assigning Shape preserves the source's editable pivot.
    location = result_shape.Placement
    if not location.isIdentity():
        result_shape = result_shape.copy(False)
        result_shape.Placement = App.Placement()
        result_shape = result_shape.transformed(location.toMatrix(), copy=True)
    result_shape.Placement = target.original.Placement
    with transaction(document, "MOVE · Faccia"):
        if source.TypeId == "Part::Feature" and body is None:
            source.Shape = result_shape
            return source
        if body is not None:
            result = body.newObject("PartDesign::Feature", "FaceMove")
            result.Shape = result_shape
            body.Tip = result
        else:
            container = source.getParentGeoFeatureGroup()
            result = document.addObject("Part::Feature", "FaceMove")
            if container is not None:
                container.addObject(result)
            result.Shape = result_shape
            result.addProperty("App::PropertyLink", "Source", "MOVE", "Oggetto di origine della modifica diretta")
            result.Source = source
            from draftobjects.layer import get_layer
            layer = get_layer(source)
            if layer is not None:
                layer.Proxy.addObject(layer, result)
        result.Label = source.Label + " (MOVE faccia)"
        if source.ViewObject is not None:
            _copy_style(source, result)
        for group in groups.groups_for(source):
            group.Members = [result if obj == source else obj for obj in group.Members]
        source.Visibility = False
        result.Visibility = True
    return result
