"""Split one solid into independent pieces with a bounded planar face."""

import math

import FreeCAD as App
import Part
from BOPTools import SplitAPI

from .drawing import TOLERANCE
from .editing import transaction
from .move_preview import parent_placement
from .presspull import _copy_style


def _operand(document, obj):
    if obj is None or obj.Document != document or App.ActiveDocument != document:
        raise ValueError("Seleziona gli oggetti nel documento attivo.")
    shape = getattr(obj, "Shape", None)
    if shape is None or shape.isNull():
        raise ValueError("L'oggetto non contiene una forma utilizzabile.")
    # Discard wrappers, never loose edges or other geometry alongside the operand.
    while shape.ShapeType in ("Compound", "CompSolid"):
        children = shape.childShapes()
        if len(children) != 1:
            break
        shape = children[0]
    if shape.ShapeType == "Solid" and shape.isValid() and shape.isClosed() and abs(shape.Volume) > TOLERANCE**3:
        return "solid", shape.reversed() if shape.Volume < 0 else shape
    if shape.ShapeType == "Shell" and len(shape.Faces) == 1:
        shape = shape.Faces[0]
    if shape.ShapeType == "Face" and shape.Area > TOLERANCE**2 and shape.isValid():
        if shape.findPlane() is None:
            raise ValueError("La regione di taglio deve essere piana.")
        return "region", shape
    raise ValueError("SLICE richiede un solido singolo e una regione con una faccia piana.")


def classify(document, obj):
    return _operand(document, obj)[0]


def _placed(shape, transform):
    if transform.isIdentity():
        return shape
    shape = shape.copy()
    shape.Placement = transform * shape.Placement
    return shape


def _materials_for_faces(source, solid, pieces):
    # Leave ordinary uniform objects on the inexpensive, single-material path.
    while source.isDerivedFrom("App::Link") and not source.ViewObject.OverrideMaterial:
        source = source.getLinkedObject()
    materials = getattr(source.ViewObject, "ShapeAppearance", ())
    if len(materials) <= 1 or len(materials) != len(solid.Faces):
        return None
    faces = solid.Faces
    by_id = {face.hashCode(): i for i, face in enumerate(faces)}
    boxes = [face.BoundBox for face in faces]

    def material_for(face):
        index = by_id.get(face.hashCode())
        if index is not None and face.isSame(faces[index]):
            return materials[index]
        box = face.BoundBox
        area = face.Area
        for i, original in enumerate(faces):
            if boxes[i].intersect(box) and math.isclose(original.common(face).Area, area, rel_tol=1e-8):
                return materials[i]
        return materials[0]  # Newly exposed cut face.

    return [[material_for(face) for face in piece.Faces] for piece in pieces]


def split_solid(document, source, region):
    """Keep both original objects and create one selectable feature for each volume."""
    solid_kind, solid = _operand(document, source)
    region_kind, face = _operand(document, region)
    if solid_kind != "solid" or region_kind != "region":
        raise ValueError("Seleziona il solido da dividere e la regione piana di taglio.")

    # A Body has a single Tip. Place independent outputs next to the Body,
    # keeping its complete history and its local coordinate frame intact.
    owner = source
    body = source.getParentGeoFeatureGroup()
    if body is not None and body.isDerivedFrom("PartDesign::Body"):
        if body.Tip != source:
            raise ValueError("Nel Body seleziona il risultato corrente (Tip) da dividere.")
        owner = body
    container = owner.getParent()
    style_source = source.Tip if source.isDerivedFrom("PartDesign::Body") else source
    frame = parent_placement(source) * source.Placement
    output_placement = parent_placement(owner).inverse() * frame
    solid = _placed(solid, source.Placement.inverse())
    face = _placed(face, frame.inverse() * parent_placement(region))
    try:
        # Standard uses OpenCASCADE General Fuse and returns only pieces of
        # the base object. The cutter retains its actual outer and inner wires.
        pieces = SplitAPI.slice(solid, [face], "Standard").Solids
        if len(pieces) < 2:
            raise ValueError("La regione non separa il solido. Deve attraversare tutta la sezione da tagliare.")
        volumes = [piece.Volume for piece in pieces]
        if (any(v <= TOLERANCE**3 or not math.isfinite(v) for v in volumes)
                or not all(piece.isClosed() and piece.isValid() for piece in pieces)
                or not math.isclose(math.fsum(volumes), solid.Volume, rel_tol=1e-8, abs_tol=TOLERANCE**3)):
            raise ValueError("Il taglio non ha prodotto solidi validi con il volume originale.")
        face_materials = _materials_for_faces(style_source, solid, pieces)
    except Part.OCCError as error:
        raise ValueError("FreeCAD non riesce a dividere il solido con questa regione.") from error

    results = []
    with transaction(document, "SLICE"):
        for index, piece in enumerate(pieces):
            result = document.addObject("Part::Feature", "Slice")
            if container is not None:
                container.addObject(result)
            result.Label = f"{source.Label} · SLICE {index + 1}"
            piece.Placement = output_placement * piece.Placement
            result.Shape = piece
            if hasattr(style_source, "ShapeMaterial"):
                result.ShapeMaterial = style_source.ShapeMaterial
            _copy_style(style_source, result)
            if face_materials is not None:
                result.ViewObject.ShapeAppearance = face_materials[index]
            result.Visibility = True
            results.append(result)
        owner.Visibility = False
        region.Visibility = False
    return results
