"""Explode selected objects by one topological level into independent Part features."""

import FreeCAD as App

from .editing import transaction
from .move_preview import parent_placement
from .presspull import _copy_style


def _parts(shape):
    kind = shape.ShapeType
    if kind in ("Compound", "CompSolid"):
        return shape.childShapes()
    if kind in ("Solid", "Shell"):
        return shape.Faces
    if kind == "Face":
        return shape.Edges
    if kind == "Wire":
        edges = shape.Edges
        return edges if len(edges) > 1 else []
    return []


def _children(obj):
    if obj.isDerivedFrom("App::Link"):
        return ()  # A link instance and its definition can both be selected.
    if "Group" in obj.PropertiesList:
        return obj.Group
    if obj.isDerivedFrom("Part::Compound"):
        return obj.Links
    if obj.isDerivedFrom("App::LinkGroup"):
        return obj.ElementList
    return ()


def _check_selection(objects):
    selected = set(objects)
    if len(selected) < 2:
        return
    visited = set()
    stack = [child for obj in objects for child in _children(obj)]
    while stack:
        obj = stack.pop()
        if obj in selected:
            raise ValueError(f"Seleziona il contenitore oppure il figlio {obj.Label} per EXPLODE.")
        if obj not in visited:
            visited.add(obj)
            stack.extend(_children(obj))


def _container(obj):
    # FreeCAD's getParent() favors the enclosing App::Part over a nested
    # plain group. Preserve that more specific organization when available.
    for parent in obj.InList:
        if parent.TypeId == "App::DocumentObjectGroup" and obj in parent.Group:
            return parent
    return obj.getParent()


def _appearance(source, shape):
    if source.isDerivedFrom("PartDesign::Body"):
        source = source.Tip
    style = source
    while style.isDerivedFrom("App::Link") and style.ViewObject is not None and not style.ViewObject.OverrideMaterial:
        style = style.getLinkedObject()
    if style.isDerivedFrom("PartDesign::Body") and style.Tip is not None:
        style = style.Tip
    colors = getattr(style.ViewObject, "ShapeAppearance", ())
    # Hashes ignore orientation, so the two uses of a shared face match.
    by_face = {}
    if len(colors) > 1 and len(colors) == len(shape.Faces):
        for face, color in zip(shape.Faces, colors):
            by_face.setdefault(face.hashCode(), []).append((face, color))
    return style, by_face


def _member_styles(style, pieces):
    # App::Part and plain groups render their individual members' view
    # providers. Only associate a style if the actual child topology matches.
    if "Group" not in style.PropertiesList or style.isDerivedFrom("PartDesign::Body"):
        return {}
    members = style.Group
    if len(members) != len(pieces):
        return {}
    styles = {}
    for index, (member, piece) in enumerate(zip(members, pieces)):
        shape = getattr(member, "Shape", None)
        if shape is not None and not shape.isNull() and shape.isPartner(piece):
            styles[index] = _appearance(member, piece)
    return styles


def _set_style(result, source, by_face, piece):
    if hasattr(source, "ShapeMaterial"):
        result.ShapeMaterial = source.ShapeMaterial
    if source.ViewObject is None or result.ViewObject is None:
        return
    _copy_style(source, result)
    if by_face and piece.Faces:
        colors = []
        for face in piece.Faces:
            color = next((value for original, value in by_face.get(face.hashCode(), ())
                          if original.isSame(face)), None)
            if color is None:
                return
            colors.append(color)
        result.ViewObject.ShapeAppearance = colors


def explode_objects(document, objects):
    """Keep inputs and their history; produce one selectable object per piece."""
    objects = list(dict.fromkeys(objects))
    if App.ActiveDocument != document or any(o is None or o.Document != document for o in objects):
        raise ValueError("Seleziona gli oggetti nel documento attivo.")
    if not objects:
        raise ValueError("Seleziona uno o più oggetti da esplodere.")
    _check_selection(objects)
    plans = []
    for source in objects:
        shape = getattr(source, "Shape", None)
        if shape is None or shape.isNull():
            raise ValueError(f"{source.Label} non contiene geometria da esplodere.")
        pieces = _parts(shape)
        if not pieces:
            raise ValueError(f"{source.Label} è elementare o vuoto. Seleziona un solido, un composto, una faccia o un contorno.")
        owner = source
        body = source.getParentGeoFeatureGroup()
        if body is not None and body.isDerivedFrom("PartDesign::Body"):
            if body.Tip != source:
                raise ValueError(f"Per {body.Label} seleziona il risultato corrente (Tip).")
            owner = body
        # A Body has one Tip. Its exploded faces belong beside it so they can be
        # moved independently without rewriting the Part Design history.
        transform = parent_placement(owner).inverse() * parent_placement(source)
        style, colors = _appearance(source, shape)
        plans.append((source, owner, _container(owner), transform, pieces, style, colors))

    results = []
    labels = {"Solid": "Solido", "Shell": "Guscio", "Face": "Faccia", "Edge": "Spigolo",
              "Wire": "Contorno", "Vertex": "Vertice", "Compound": "Composto", "CompSolid": "Composito"}
    with transaction(document, "EXPLODE"):
        for source, owner, container, transform, pieces, style, colors in plans:
            member_styles = _member_styles(style, pieces) if source.Shape.ShapeType == "Compound" else {}
            for index, piece in enumerate(pieces):
                result = document.addObject("Part::Feature", "Explode")
                if container is not None:
                    container.addObject(result)
                result.Label = f"{source.Label} · {labels[piece.ShapeType]} {index + 1}"
                copy = piece.copy()
                if not transform.isIdentity():
                    copy.Placement = transform * copy.Placement
                result.Shape = copy
                part_style, part_colors = member_styles.get(index, (style, colors))
                _set_style(result, part_style, part_colors, piece)
                result.Visibility = True
                results.append(result)
        for _, owner, *_ in plans:
            owner.Visibility = False
    return results
