from itertools import combinations

import FreeCAD as App
import Part

from .drawing import TOLERANCE


def shape_of(obj):
    shape = getattr(obj, "Shape", None)
    if shape is None or shape.isNull():
        raise ValueError(f"{obj.Label} non contiene geometria utilizzabile.")
    if hasattr(obj, "Placement") and hasattr(obj, "getGlobalPlacement"):
        parent_transform = obj.getGlobalPlacement() * obj.Placement.inverse()
        if not parent_transform.isIdentity():
            shape = shape.copy()
            shape.Placement = parent_transform * shape.Placement
    return shape


def planar_faces(shapes):
    edges = []
    for shape in shapes:
        if shape.Solids or shape.Shells or not shape.Edges:
            raise ValueError("Seleziona contorni o facce piane.")
        edges.extend(shape.Edges)
    if not edges:
        raise ValueError("Seleziona almeno un contorno.")

    try:
        faces = []
        for chain in Part.sortEdges(edges):
            wire = Part.Wire(chain)
            if not wire.isClosed() or len(wire.Edges) != len(chain):
                raise ValueError("Almeno un contorno è aperto. Controlla che le estremità coincidano.")
            face = Part.Face(wire)
            if not isinstance(face.Surface, Part.Plane) or not face.isValid() or face.Area <= TOLERANCE**2:
                raise ValueError("Il contorno deve essere piano, con area positiva e senza auto-intersezioni.")
            faces.append(face)
        for first, second in combinations(faces, 2):
            if (first.BoundBox.intersect(second.BoundBox)
                    and first.OuterWire.distToShape(second.OuterWire)[0] <= TOLERANCE):
                raise ValueError("I contorni selezionati si toccano o si intersecano.")
    except Part.OCCError as error:
        raise ValueError("Impossibile costruire una faccia piana dai contorni selezionati.") from error
    if not faces or sum(len(face.Edges) for face in faces) != len(edges):
        raise ValueError("Alcuni segmenti non appartengono a un contorno chiuso.")
    return faces


def make_regions(document, sources):
    if App.ActiveDocument != document or any(source.Document != document for source in sources):
        raise ValueError("Il documento attivo è cambiato. Ripeti il comando.")
    faces = planar_faces([shape_of(source) for source in sources])
    document.openTransaction("REGION")
    try:
        regions = []
        for face in faces:
            region = document.addObject("Part::Feature", "Region")
            region.Shape = face
            regions.append(region)
        for source in sources:
            source.Visibility = False
        document.recompute()
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return regions
