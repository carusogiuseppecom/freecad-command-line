"""Resolve face picks and apply direct edits in the selected instance's frame."""

import math
import re
from functools import cached_property

import FreeCAD as App
import Part

from . import groups
from .drawing import TOLERANCE
from .edge_geometry import EdgeDeformation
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


class FaceSelection:
    def __init__(self, source, names):
        self.source = source
        self.names = tuple(dict.fromkeys(names))
        self.original = source.Shape
        self.body = source.getParentGeoFeatureGroup()
        if self.body is not None and not self.body.isDerivedFrom("PartDesign::Body"):
            self.body = None
        if self.body is not None and self.body.Tip != source:
            raise ValueError("Seleziona la faccia del risultato corrente (Tip) del Body.")
        self.parent = parent_placement(source)
        self.frame = self.parent * self.original.Placement

    @cached_property
    def local_shape(self):
        shape = self.original.copy(False)
        shape.Placement = App.Placement()
        return shape

    def check_current(self, document):
        if document != App.ActiveDocument or self.source.Document != document or not self.source.Name:
            raise ValueError("La selezione è cambiata. Ripeti il comando.")
        if self.body is not None and self.body.Tip != self.source:
            raise ValueError("Il risultato del Body è cambiato. Ripeti il comando.")
        shape = self.source.Shape
        if not (parent_placement(self.source) * shape.Placement).isSame(self.frame, TOLERANCE):
            raise ValueError("La posizione dell’oggetto è cambiata. Ripeti il comando.")
        if shape.isEqual(self.original):
            return
        # An App::Link can rebuild its instance shape on every property read.
        # Compare its BRep only on confirmation, never on a mouse move.
        if (self.source.isDerivedFrom("App::Link")
                and shape.exportBrepToString() == self.original.exportBrepToString()):
            return
        raise ValueError("La geometria è cambiata dopo la selezione. Ripeti il comando.")


class FaceTarget(FaceSelection):
    label = "facce"
    result_message = "MOVE · Modifica delle facce completata"
    transaction_name = "MOVE · Faccia"

    def __init__(self, source, names):
        super().__init__(source, names)
        if not self.original.Solids:
            raise ValueError("MOVE con il filtro Face richiede una faccia di un solido.")
        faces = []
        for name in self.names:
            face = self.original.getElement(name)
            if not self.original.ancestorsOfType(face, Part.Solid):
                raise ValueError("La faccia selezionata non appartiene a un solido.")
            if not self.parent.isIdentity():
                face = face.copy(False)
                face.Placement = self.parent * face.Placement
            faces.append(face)
        self.world_faces = tuple(faces)
        self.center = sum((face.CenterOfMass * face.Area for face in faces), App.Vector()) / sum(
            face.Area for face in faces)

    @cached_property
    def _opening_normal(self):
        from .face_geometry import _pocket

        faces = [self.local_shape.getElement(name) for name in self.names]
        owners = self.local_shape.ancestorsOfType(faces[0], Part.Solid)
        if len(owners) == 1:
            try:
                _, _, _, _, normal, _ = _pocket(owners[0], faces)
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

def _selected_faces(document, selection):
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
    return targets


def face_targets(document, selection=None):
    targets = _selected_faces(document, selection)
    if len(targets) != 1:
        raise ValueError("Seleziona una o più facce dello stesso oggetto.")
    return FaceTarget(*next(iter(targets.items())))


def _matching_edge(shape, hit):
    if hit is None or hit.ShapeType != "Edge":
        raise ValueError("Lo spigolo selezionato non è disponibile sul solido.")
    matches = [edge for edge in shape.Edges if edge.isSame(hit)]
    if not matches:
        matches = [edge for edge in shape.Edges if (edge.CenterOfMass - hit.CenterOfMass).Length <= TOLERANCE
                   and math.isclose(edge.Length, hit.Length, rel_tol=1e-9)
                   and math.isclose(edge.common(hit).Length, hit.Length, rel_tol=1e-9)]
    if len(matches) != 1:
        raise ValueError("Impossibile distinguere lo spigolo selezionato nel solido.")
    return matches[0]


class EdgeMoveTarget(FaceTarget):
    label = "spigolo"
    result_message = "MOVE · Spostamento dello spigolo completato"
    transaction_name = "MOVE · Spigolo"

    def __init__(self, source, shape, edge):
        owners = shape.ancestorsOfType(edge, Part.Solid)
        if edge.Degenerated or edge.Length <= TOLERANCE or len(owners) != 1:
            raise ValueError("Seleziona uno spigolo appartenente a un solo solido.")
        adjacent = owners[0].ancestorsOfType(edge, Part.Face)
        if len(adjacent) != 2:
            raise ValueError("Seleziona uno spigolo tra due facce distinte.")
        names = [f"Face{i}" for i, face in enumerate(shape.Faces, 1)
                 if any(face.isSame(support) for support in adjacent)]
        super().__init__(source, names)
        index = next(i for i, candidate in enumerate(shape.Edges, 1) if candidate.isSame(edge))
        local_edge = self.local_shape.getElement(f"Edge{index}")
        self.deformation = EdgeDeformation(self.local_shape, local_edge)
        self.edge = local_edge.copy(False)
        self.edge.Placement = self.frame * self.edge.Placement
        self.center = self.edge.valueAt(self.edge.getParameterByLength(self.edge.Length / 2))
        self.direction = self.edge.tangentAt(self.edge.FirstParameter)
        rotation = self.frame.Rotation.inverted()
        world_axes = (App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1))
        self.axes = tuple(axis for axis, vector in enumerate(world_axes)
                          if self.deformation.allows(rotation.multVec(vector)))

    def _modified(self, delta):
        try:
            return self.deformation.move(self.frame.Rotation.inverted().multVec(delta))
        except Part.OCCError as error:
            raise ValueError("La distanza scelta non produce un solido valido.") from error


def edge_target(document, selection=None):
    if selection is None:
        import FreeCADGui as Gui
        selection = Gui.Selection.getSelectionEx(document.Name, 0)
    if len(selection) != 1 or len(selection[0].SubElementNames) != 1:
        raise ValueError("Seleziona un solo spigolo di un solido.")
    item = selection[0]
    root, path = item.Object, item.SubElementNames[0]
    name = path.rsplit(".", 1)[-1]
    if root.Document != document or not re.fullmatch(r"Edge[1-9]\d*", name):
        raise ValueError("Seleziona uno spigolo del solido nel documento attivo.")
    chain = root.getSubObjectList(path)
    if not chain:
        raise ValueError("Lo spigolo selezionato non è più disponibile.")
    index, source = next(((i, obj) for i, obj in enumerate(chain) if obj.isDerivedFrom("App::Link")),
                         (len(chain) - 1, chain[-1]))
    shape = getattr(source, "Shape", None)
    if shape is None or shape.isNull():
        raise ValueError("Lo spigolo selezionato non appartiene a un solido modificabile.")
    if source != chain[-1]:
        edge = _matching_edge(shape, source.getSubObject(path.split(".", index)[-1]))
    else:
        edge = shape.getElement(name)
        if source.isDerivedFrom("PartDesign::Body"):
            tip = source.Tip
            if tip is None:
                raise ValueError("Il Body non contiene un risultato modificabile.")
            hit = edge.copy(False)
            hit.Placement = source.Placement.inverse() * edge.Placement
            source, shape = tip, tip.Shape
            edge = _matching_edge(shape, hit)
    return EdgeMoveTarget(source, shape, edge)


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
    result_shape = target._modified(delta)
    label = "MOVE faccia" if target.label == "facce" else "MOVE spigolo"
    with transaction(document, target.transaction_name):
        return _apply_result(document, target, result_shape, "FaceMove", label)


def delete_selected_faces(document, selection=None):
    from .face_geometry import delete_faces

    selected = _selected_faces(document, selection)
    if not selected:
        raise ValueError("Seleziona le facce da eliminare.")
    results = []
    for source, names in selected.items():
        target = FaceSelection(source, names)
        target.check_current(document)
        results.append((target, delete_faces(target.local_shape, target.names)))
    with transaction(document, "Elimina facce"):
        return [_apply_result(document, target, shape, "DeleteFaces", "Elimina facce") for target, shape in results]


def _apply_result(document, target, result_shape, name, label):
    source, body = target.source, target.body
    # Boolean operations can return a located child. Bake that location into
    # its geometry so assigning Shape preserves the source's editable pivot.
    location = result_shape.Placement
    if not location.isIdentity():
        result_shape = result_shape.copy(False)
        result_shape.Placement = App.Placement()
        result_shape = result_shape.transformed(location.toMatrix(), copy=True)
    result_shape.Placement = target.original.Placement
    if source.TypeId == "Part::Feature" and body is None:
        source.Shape = result_shape
        return source
    if body is not None:
        result = body.newObject("PartDesign::Feature", name)
        result.Shape = result_shape
        body.Tip = result
    else:
        container = source.getParentGeoFeatureGroup()
        result = document.addObject("Part::Feature", name)
        if container is not None:
            container.addObject(result)
        result.Shape = result_shape
        result.addProperty("App::PropertyLink", "Source", "MOVE", "Oggetto di origine della modifica diretta")
        result.Source = source
        from draftobjects.layer import get_layer
        layer = get_layer(source)
        if layer is not None:
            layer.Proxy.addObject(layer, result)
    result.Label = f"{source.Label} ({label})"
    if source.ViewObject is not None:
        _copy_style(source, result)
    for group in groups.groups_for(source):
        group.Members = [result if obj == source else obj for obj in group.Members]
    source.Visibility = False
    result.Visibility = True
    return result
