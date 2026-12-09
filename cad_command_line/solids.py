import math
import re

import FreeCAD as App
import Part

from .drawing import TOLERANCE
from .regions import shape_of


def _region_faces(shape):
    if shape.ShapeType == "Face":
        return [shape]
    if shape.ShapeType == "Compound":
        return [face for child in shape.childShapes() for face in _region_faces(child)]
    raise ValueError("Seleziona regioni piane, anche riunite con UNION.")


def extrusion_geometry(document, sources):
    if App.ActiveDocument != document or any(source.Document != document for source in sources):
        raise ValueError("Il documento attivo è cambiato. Ripeti EXTRUDE.")
    if not sources:
        raise ValueError("Seleziona almeno una regione piana da estrudere.")

    profiles = []
    for source in sources:
        shape = getattr(source, "Shape", None)
        if shape is None or shape.isNull():
            raise ValueError(f"{source.Label} non contiene una regione da estrudere.")
        parent = source.getParentGeoFeatureGroup()
        if parent is not None:
            shape = shape.copy()
            shape.Placement = parent.getGlobalPlacement() * shape.Placement
        faces = _region_faces(shape)
        if not faces or shape.findPlane() is None or not shape.isValid():
            raise ValueError(f"{source.Label} non è una regione piana. Crea prima la faccia con REGION.")
        normal = faces[0].normalAt(0, 0)
        # A horizontal profile always extrudes towards +Z for a positive height.
        flip = normal.z < 0 and math.hypot(normal.x, normal.y) <= TOLERANCE
        profiles.append((source, faces, -normal if flip else normal, flip))
    return profiles


def extrusion_profiles(document, sources):
    return [(source, flip) for source, _, _, flip in extrusion_geometry(document, sources)]


def extrude_regions(document, sources, height):
    if not math.isfinite(height) or abs(height) <= TOLERANCE:
        raise ValueError("Inserisci un'altezza diversa da zero.")
    profiles = extrusion_profiles(document, sources)

    document.openTransaction("EXTRUDE")
    try:
        solids = []
        for source, flip in profiles:
            solid = document.addObject("Part::Extrusion", "Extrude")
            container = source.getParentGeoFeatureGroup()
            if container is not None:
                # Part::Extrusion evaluates the base in its parent's frame.
                # A Part feature lives beside a Body, so carry the Body's pose.
                if container.isDerivedFrom("PartDesign::Body"):
                    solid.Placement = container.Placement
                    container = container.getParentGeoFeatureGroup()
                if container is not None and container.isDerivedFrom("App::Part"):
                    container.addObject(solid)
            solid.Base = source
            solid.DirMode = "Normal"
            solid.LengthFwd = abs(height)
            solid.Reversed = (height < 0) != flip
            solid.Solid = True
            solids.append(solid)

        document.recompute()
        if any(solid.Shape.isNull() or not solid.Shape.isValid() or not solid.Shape.Solids for solid in solids):
            raise ValueError("FreeCAD non ha prodotto un solido valido. Controlla la regione e l'altezza.")
        for source, _ in profiles:
            source.Visibility = False
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return solids


def solid_shape(source):
    shape = shape_of(source)
    if not shape.Solids or not shape.isValid():
        raise ValueError(f"{source.Label} non è un solido valido.")
    return shape


def subtract_solids(document, base, tools):
    tools = tuple(dict.fromkeys(tools))
    if not tools or base in tools:
        raise ValueError("Seleziona uno o più solidi da sottrarre, distinti dal solido di partenza.")
    base_shape = solid_shape(base)
    tool_shapes = [solid_shape(tool) for tool in tools]
    container = base.getParentGeoFeatureGroup()
    same_container = all(tool.getParentGeoFeatureGroup() == container for tool in tools)

    document.openTransaction("SUBTRACT")
    try:
        if same_container and (container is None or container.TypeId == "App::Part"):
            cutter = tools[0]
            if len(tools) > 1:
                cutter = document.addObject("Part::MultiFuse", "SubtractTools")
                if container is not None:
                    container.addObject(cutter)
                cutter.Shapes = list(tools)
                cutter.Refine = True
            result = document.addObject("Part::Cut", "Subtract")
            if container is not None:
                container.addObject(result)
            result.Base = base
            result.Tool = cutter
            result.Refine = True
        else:
            # Part::Cut evaluates operands in the same local coordinate system.
            result = document.addObject("Part::Feature", "Subtract")
            result.Shape = base_shape.cut(tuple(tool_shapes)).removeSplitter()
            cutter = None

        document.recompute()
        shape = result.Shape
        if shape.isNull() or not shape.Solids or not shape.isValid():
            raise ValueError("SUBTRACT non ha prodotto un solido valido. Controlla che resti del materiale.")
        if math.isclose(shape.Volume, base_shape.Volume, rel_tol=1e-12, abs_tol=TOLERANCE ** 3):
            raise ValueError("I solidi selezionati non rimuovono materiale dal solido di partenza.")
        for source in (base, *tools):
            source.Visibility = False
        if cutter is not None:
            cutter.Visibility = False
        result.Visibility = True
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise
    return result


def fillet_selection(selection):
    if len(selection) != 1 or not selection[0].SubElementNames:
        raise ValueError("Seleziona uno o più spigoli dello stesso solido.")
    source = selection[0].Object
    shape = solid_shape(source)
    indices = set()
    for name in selection[0].SubElementNames:
        edge = re.fullmatch(r"Edge([1-9][0-9]*)", name)
        if edge is None or int(edge[1]) > len(shape.Edges):
            raise ValueError("Seleziona solo gli spigoli del solido.")
        indices.add(int(edge[1]))
    return source, sorted(indices)


def fillet_edges(document, source, indices, radius):
    if not math.isfinite(radius) or radius <= TOLERANCE:
        raise ValueError("Il raggio deve essere maggiore di zero.")
    shape = solid_shape(source)
    if not indices or any(index < 1 or index > len(shape.Edges) for index in indices):
        raise ValueError("Gli spigoli selezionati sono cambiati. Premi Esc e riselezionali.")
    container = source.getParentGeoFeatureGroup()

    document.openTransaction("FILLET")
    try:
        if container is None or container.TypeId == "App::Part":
            result = document.addObject("Part::Fillet", "Fillet")
            if container is not None:
                container.addObject(result)
            result.Base = source
            result.Edges = [(index, radius, radius) for index in indices]
        else:
            result = document.addObject("Part::Feature", "Fillet")
            result.Shape = shape.makeFillet(radius, [shape.Edges[index - 1] for index in indices])
        document.recompute()
        if result.Shape.isNull() or not result.Shape.Solids or not result.Shape.isValid():
            raise ValueError("Raccordo impossibile. Prova un raggio più piccolo o meno spigoli.")
        source.Visibility = False
        result.Visibility = True
        document.commitTransaction()
    except Part.OCCError:
        document.abortTransaction()
        raise ValueError("Raccordo impossibile. Prova un raggio più piccolo o meno spigoli.") from None
    except Exception:
        document.abortTransaction()
        raise
    return result
