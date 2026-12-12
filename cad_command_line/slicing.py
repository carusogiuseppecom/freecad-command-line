"""Split one solid with a planar region or an infinite world plane."""

import math

import FreeCAD as App
import Part
from BOPTools import SplitAPI

from .drawing import BOX_AXES, TOLERANCE, coordinates, number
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


def plane_name(text):
    name = "".join(sorted(text.strip().upper()))
    return name if name in BOX_AXES else None


def _solid_operand(document, obj):
    kind, solid = _operand(document, obj)
    if kind != "solid":
        raise ValueError("Seleziona un solido da dividere con il piano.")
    return solid


def _placed(shape, transform):
    if transform.isIdentity():
        return shape
    shape = shape.copy()
    shape.Placement = transform * shape.Placement
    return shape


class SlicePlanePoints:
    command = "SLICE"
    project_to_xy = False

    def __init__(self, document, source, plane):
        solid = _solid_operand(document, source)
        self.document = document
        self.source_name = source.Name
        self.plane = plane
        box = _placed(solid, parent_placement(source)).BoundBox
        self.last_point = box.Center
        padding = max(box.DiagonalLength * 0.1, 10 * TOLERANCE)
        self.lower = (box.XMin - padding, box.YMin - padding, box.ZMin - padding)
        self.upper = (box.XMax + padding, box.YMax + padding, box.ZMax + padding)
        self.pieces = []
        self.result = None

    @property
    def normal_index(self):
        return BOX_AXES[self.plane][2]

    @property
    def normal(self):
        return App.Vector(*(int(i == self.normal_index) for i in range(3)))

    @property
    def prompt(self):
        axis = "XYZ"[self.normal_index]
        return f"SLICE · Piano {self.plane} · Clicca un punto o digita la quota {axis} · Piani XY/XZ/YZ"

    def feed(self, text):
        if not text:
            return False
        plane = plane_name(text)
        if plane is not None:
            self.plane = plane
            return False
        if text.count(",") == 2:
            return self.accept_point(coordinates(text, None, allow_z=True))
        return self._cut(number(text.replace(",", ".")))

    def accept_point(self, point):
        return self._cut(point[self.normal_index])

    def _cut(self, coordinate):
        source = self.document.getObject(self.source_name)
        self.pieces = split_plane(self.document, source, self.normal, coordinate)
        self.result = f"SLICE · Solidi ottenuti: {len(self.pieces)}"
        return True

    def preview(self, point):
        a, b, normal = BOX_AXES[self.plane]
        position = list(self.last_point)
        if point is not None:
            position[normal] = point[normal]
        corners = []
        for u, v in ((self.lower[a], self.lower[b]), (self.upper[a], self.lower[b]),
                     (self.upper[a], self.upper[b]), (self.lower[a], self.upper[b])):
            position[a], position[b] = u, v
            corners.append(App.Vector(*position))
        return (*corners, corners[0])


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
    """Split with the actual boundary of a planar region, including its holes."""
    solid_kind, solid = _operand(document, source)
    region_kind, face = _operand(document, region)
    if solid_kind != "solid" or region_kind != "region":
        raise ValueError("Seleziona il solido da dividere e la regione piana di taglio.")
    return _split_solid(document, source, solid, _placed(face, parent_placement(region)), region=region)


def split_plane(document, source, normal, coordinate):
    """Use the unbounded OCC face. Only the viewport preview is finite."""
    solid = _solid_operand(document, source)
    if not math.isfinite(coordinate):
        raise ValueError("Inserisci una quota finita per il piano di taglio.")
    face = Part.Plane(normal * coordinate, normal).toShape()
    return _split_solid(document, source, solid, face)


def _split_solid(document, source, solid, face, *, region=None):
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
    face = _placed(face, frame.inverse())
    try:
        # Standard uses OpenCASCADE General Fuse and returns only pieces of
        # the base object. The cutter retains its actual outer and inner wires.
        pieces = SplitAPI.slice(solid, [face], "Standard").Solids
        if len(pieces) < 2:
            if region is None:
                raise ValueError("Il piano non separa il solido. Scegli un’altra quota di taglio.")
            raise ValueError("La regione non separa il solido. Deve attraversare tutta la sezione da tagliare.")
        volumes = [piece.Volume for piece in pieces]
        if (any(v <= TOLERANCE**3 or not math.isfinite(v) for v in volumes)
                or not all(piece.isClosed() and piece.isValid() for piece in pieces)
                or not math.isclose(math.fsum(volumes), solid.Volume, rel_tol=1e-8, abs_tol=TOLERANCE**3)):
            raise ValueError("Il taglio non ha prodotto solidi validi con il volume originale.")
        face_materials = _materials_for_faces(style_source, solid, pieces)
    except Part.OCCError as error:
        cutter = "questo piano" if region is None else "questa regione"
        raise ValueError(f"FreeCAD non riesce a dividere il solido con {cutter}.") from error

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
        if region is not None:
            region.Visibility = False
    return results
