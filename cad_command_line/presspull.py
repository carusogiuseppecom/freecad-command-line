"""Press or pull a planar face along its oriented normal."""

import math
import re

import FreeCAD as App
import Part

from .drawing import TOLERANCE
from .editing import transaction


def _shape(source):
    shape = getattr(source, "Shape", None)
    if shape is None or shape.isNull():
        raise ValueError("L'oggetto non contiene una forma utilizzabile.")
    return shape


def _single_region(shape):
    while shape.ShapeType == "Compound":
        children = shape.childShapes()
        if len(children) != 1:
            return False
        shape = children[0]
    return shape.ShapeType == "Face" or (shape.ShapeType == "Shell" and len(shape.Faces) == 1)


def _face_info(shape, name):
    match = re.fullmatch(r"Face([1-9][0-9]*)", name)
    if match is None or int(match[1]) > len(shape.Faces):
        raise ValueError("La faccia selezionata non è disponibile. Selezionala di nuovo.")
    face = shape.getElement(name)
    if face.findPlane() is None:
        raise ValueError("PRESSPULL richiede una faccia piana. La faccia curva non ha una normale univoca.")
    owners = shape.ancestorsOfType(face, Part.Solid)
    if len(owners) > 1:
        raise ValueError("La faccia è condivisa da più solidi. Seleziona una faccia esterna.")
    owner = owners[0] if owners else None
    if owner is None and not _single_region(shape):
        raise ValueError("Scegli una faccia di un solido oppure una regione piana singola.")
    u0, u1, v0, v1 = face.ParameterRange
    normal = face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
    if not face.isValid() or normal.Length <= TOLERANCE:
        raise ValueError("La faccia selezionata non è valida.")
    normal = normal / normal.Length
    if owner is not None and owner.Volume < 0:
        normal = -normal
    return face, normal, owner


def _linked_face_name(link, subpath):
    # A link to an assembly uses per-child indices in picks and global indices
    # in its aggregate Shape. Coincident copies must never be guessed.
    hit = link.getSubObject(subpath)
    if hit is None or hit.ShapeType != "Face":
        raise ValueError("Il collegamento non espone la faccia selezionata.")
    faces = _shape(link).Faces
    indices = [i for i, face in enumerate(faces, 1) if face.isSame(hit)]
    if not indices:
        for i, face in enumerate(faces, 1):
            if (face.CenterOfMass - hit.CenterOfMass).Length > TOLERANCE:
                continue
            if math.isclose(face.Area, hit.Area, rel_tol=1e-10) and math.isclose(
                    face.common(hit).Area, hit.Area, rel_tol=1e-10):
                indices.append(i)
    if len(indices) != 1:
        raise ValueError("Impossibile distinguere la faccia nell'istanza del collegamento.")
    return f"Face{indices[0]}"


def face_target(selection, document):
    """Resolve an unresolved FreeCAD selection without following links to their definitions."""
    if len(selection) != 1:
        raise ValueError("Seleziona una sola faccia piana.")
    item = selection[0]
    root = item.Object
    names = item.SubElementNames
    if root.Document != document or len(names) > 1:
        raise ValueError("Seleziona una sola faccia nel documento attivo.")
    subpath = names[0] if names else ""
    chain = root.getSubObjectList(subpath) if subpath else [root]
    if not chain:
        raise ValueError("Il percorso della faccia non è disponibile.")
    source = next((obj for obj in chain if obj.isDerivedFrom("App::Link")), chain[-1])
    if source.Document != document or source.TypeId == "App::Part":
        raise ValueError("Seleziona la faccia di un oggetto all'interno del contenitore.")
    name = subpath.rsplit(".", 1)[-1]
    if not name and _single_region(_shape(source)):
        name = "Face1"
    if not re.fullmatch(r"Face[1-9][0-9]*", name):
        raise ValueError("Clicca una faccia piana del solido oppure seleziona una regione.")
    if source != chain[-1]:
        name = _linked_face_name(source, subpath.split(".", chain.index(source))[-1])
    _face_info(_shape(source), name)
    return source, name


def face_geometry(source, face_name):
    """Return the world-space face and a positive, unit-length extrusion direction."""
    face, normal, _ = _face_info(_shape(source), face_name)
    parent = source.getParentGeoFeatureGroup()
    if parent is not None:
        # Source.Shape includes its own placement, including the link instance's.
        transform = parent.getGlobalPlacement()
        face = face.copy()
        face.Placement = transform * face.Placement
        normal = transform.Rotation.multVec(normal)
    return face, normal


def _press_shape(shape, face, normal, owner, distance):
    prism = face.extrude(normal * distance)
    if owner is None:
        result = prism
    else:
        solid = owner.reversed() if owner.Volume < 0 else owner
        result = solid.fuse(prism) if distance > 0 else solid.cut(prism)
        if result.isNull() or not result.Solids:
            raise ValueError("Lo spostamento eliminerebbe il solido. Riduci la distanza.")
        result = result.removeSplitter()
        volume = abs(solid.Volume)
        change = (abs(result.Volume) - volume) * (1 if distance > 0 else -1)
        if change <= max(TOLERANCE**3, 8 * math.ulp(volume)):
            raise ValueError("Lo spostamento non cambia il materiale del solido.")
        if len(result.Solids) == 1:
            result = result.Solids[0]
        if shape.ShapeType != "Solid":
            result = shape.replaceShape([(owner, result)])
    if result.isNull() or not result.Solids or not result.isValid():
        raise ValueError("PRESSPULL non ha prodotto un solido valido. Controlla la distanza.")
    return result


def _same_target(expected, actual):
    before, direction = expected
    after, normal = actual
    if (normal - direction).Length > TOLERANCE:
        return False
    if before.isSame(after):
        return True
    if (before.CenterOfMass - after.CenterOfMass).Length > TOLERANCE:
        return False
    # A placed or linked face may be a fresh OCC copy even without an edit.
    # Compare its trimmed area too, so moved holes and swapped boundaries count.
    tolerance = max(TOLERANCE**2, 1e-10 * before.Area)
    return (abs(before.Area - after.Area) <= tolerance and
            abs(before.common(after).Area - before.Area) <= tolerance)


def _copy_style(source, result):
    view = source.ViewObject
    while source.isDerivedFrom("App::Link") and not view.OverrideMaterial:
        source = source.getLinkedObject()
        view = source.ViewObject
    materials = getattr(view, "ShapeAppearance", ())
    if materials:
        result.ViewObject.ShapeAppearance = materials[0]
    for prop in ("LineColor", "LineWidth"):
        if hasattr(view, prop):
            setattr(result.ViewObject, prop, getattr(view, prop))


def apply(document, source, face_name, distance, expected=None):
    """Commit a signed press/pull; all geometry is calculated before changing the document."""
    if source.Document != document or App.ActiveDocument != document:
        raise ValueError("Il documento attivo è cambiato. Ripeti PRESSPULL.")
    if not math.isfinite(distance) or abs(distance) <= TOLERANCE:
        raise ValueError("Inserisci una distanza finita e diversa da zero.")
    container = source.getParent()
    body = source if source.isDerivedFrom("PartDesign::Body") else container
    if body is not None and not body.isDerivedFrom("PartDesign::Body"):
        body = None
    if body is not None and source != body and body.Tip != source:
        raise ValueError("Nel Body seleziona la faccia del risultato corrente (Tip).")
    previous = body.Tip if body is not None else source
    # A static result keeps the source's origin and orientation for subsequent
    # Move/Rotate. A feature created inside a Body inherits its Tip's frame.
    placement = previous.Placement
    frame = body.Placement * placement if source == body else placement
    try:
        if expected is not None and not _same_target(expected, face_geometry(source, face_name)):
            raise ValueError("La faccia è cambiata dopo la selezione. Ripeti PRESSPULL.")
        shape = _shape(source)
        if not frame.isIdentity():
            shape = shape.copy()
            shape.Placement = frame.inverse() * shape.Placement
        face, normal, owner = _face_info(shape, face_name)
        result_shape = _press_shape(shape, face, normal, owner, distance)
    except Part.OCCError as error:
        raise ValueError("Impossibile modificare questa faccia. Controlla la distanza.") from error
    if body is not None and not body.AllowCompound and len(result_shape.Solids) != 1:
        raise ValueError("La distanza dividerebbe il Body in più solidi.")
    result_shape.Placement = placement * result_shape.Placement
    with transaction(document, "PRESSPULL"):
        if body is not None:
            result = body.newObject("PartDesign::Feature", "PressPull")
            result.Shape = result_shape
            body.Tip = result
        else:
            result = document.addObject("Part::Feature", "PressPull")
            if container is not None:
                container.addObject(result)
            result.Shape = result_shape
        _copy_style(previous, result)
        previous.Visibility = False
        result.Visibility = True
    return result
