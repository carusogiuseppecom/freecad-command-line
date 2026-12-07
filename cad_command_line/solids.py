import math

import FreeCAD as App
import Part

from .drawing import TOLERANCE
from .regions import shape_of


def extrusion_profiles(document, sources):
    if App.ActiveDocument != document or any(source.Document != document for source in sources):
        raise ValueError("Il documento attivo è cambiato. Ripeti EXTRUDE.")
    if not sources:
        raise ValueError("Seleziona almeno una regione piana da estrudere.")

    profiles = []
    for source in sources:
        shape = shape_of(source)
        if (shape.ShapeType != "Face" or not isinstance(shape.Surface, Part.Plane)
                or not shape.isValid()):
            raise ValueError(f"{source.Label} non è una regione piana. Crea prima la faccia con REGION.")
        normal = shape.normalAt(0, 0)
        # A horizontal profile always extrudes towards +Z for a positive height.
        flip = normal.z < 0 and math.hypot(normal.x, normal.y) <= TOLERANCE
        profiles.append((source, flip))
    return profiles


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
            if container is not None and container.TypeId == "App::Part":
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
