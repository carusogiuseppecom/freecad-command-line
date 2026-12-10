"""Model-space objects and analytic, editable DXF entities (coordinates in mm)."""

import math
from typing import NamedTuple

import FreeCAD as App
import Part

from .groups import is_group
from .reference_edge import world_shape


class ExportItem(NamedTuple):
    obj: object
    shape: object
    layer: str
    visible: bool


class ExportLayer(NamedTuple):
    name: str
    visible: bool
    color: int
    true_color: int = None


def _draft_type(obj):
    return getattr(getattr(obj, "Proxy", None), "Type", "")


def _container(obj):
    return (obj.isDerivedFrom("App::Part") or obj.isDerivedFrom("App::DocumentObjectGroup")
            or _draft_type(obj) == "Layer")


def _model_shape(obj):
    return (not _container(obj) and hasattr(obj, "Shape")
            and not any(owner.TypeId == "App::Origin" for owner in obj.InList))


def _layer_name(name):
    # Symbol table names are case insensitive. Reject unrepresentable names
    # rather than silently merging independently editable FreeCAD layers.
    if not name or len(name) > 255 or any(ord(c) < 32 or c in '<>/\\":;?*|=,`' for c in name):
        raise ValueError(f"Nome di layer non valido per DXF: {name!r}. Rinomina il layer in FreeCAD.")
    return name


def _layers(document):
    return [obj for obj in document.Objects if _draft_type(obj) == "Layer"]


def collect_layers(document, items):
    """Include empty layers and preserve switched-off layers independently of entities."""
    layers = {}
    for layer in _layers(document):
        name = _layer_name(layer.Label)
        if name.casefold() in layers:
            raise ValueError(f"Il DXF richiede nomi di layer distinti: {name}.")
        color = getattr(getattr(layer, "ViewObject", None), "LineColor", None)
        rgb = tuple(max(0, min(255, round(channel * 255))) for channel in color[:3]) if color else None
        true_color = (rgb[0] << 16 | rgb[1] << 8 | rgb[2]) if rgb else None
        # A plain black/white ACI 7 switches with the CAD viewport background.
        if rgb in ((0, 0, 0), (255, 255, 255)):
            true_color = None
        layers[name.casefold()] = ExportLayer(name, layer.Visibility, 7, true_color)
    for name in ("0", *(item.layer for item in items)):
        layers.setdefault(name.casefold(), ExportLayer(_layer_name(name), True, 7))
    return list(layers.values())


def _definitions(document):
    """FreeCAD's DXF importer stores unused and shared block definitions outside model space."""
    pending = [group for name in ("_BlockDefinitions", "_UnreferencedBlocks")
               if (group := document.getObject(name)) is not None
               and group.isDerivedFrom("App::DocumentObjectGroup")]
    definitions = set()
    while pending:
        obj = pending.pop()
        if obj in definitions:
            continue
        definitions.add(obj)
        # An instance points to a source. The containing definition owns the
        # instance, not that source (which may also be used in model space).
        if not obj.isDerivedFrom("App::Link"):
            pending.extend(getattr(obj, "Group", ()) or getattr(obj, "Links", ()))
    return definitions


def _hidden_ancestor(obj):
    parent = obj.getParentGeoFeatureGroup()
    while parent is not None:
        if not parent.Visibility:
            return True
        parent = parent.getParentGeoFeatureGroup()
    return False


def _is_history(obj, layer):
    return not obj.Visibility and any(
        _model_shape(owner) and (not owner.isDerivedFrom("App::Link") or layer is None)
        for owner in obj.InList
    )


def collect_objects(document, selected=None):
    """Return one world-space shape per model object, or per explicit selection.

    An off Draft layer usually turns off all its FreeCAD members. Its DXF
    entities must remain individually visible so turning the layer on restores
    them. A hidden object on an on-layer retains its individual visibility.
    """
    if selected is not None:
        selected = list(selected)
    explicit = set(selected or ())
    layers = {member: layer for layer in _layers(document) for member in layer.Group}
    definitions = _definitions(document)
    # Body.Shape is already the result at Tip. Exporting its internal Sketches,
    # Pads and Fillets a second time would reintroduce earlier modelling steps.
    body_features = {child for body in document.Objects if body.isDerivedFrom("PartDesign::Body")
                     for child in body.Group}
    pending = list(reversed(document.Objects if selected is None else selected))
    seen, items = set(), []
    while pending:
        obj = pending.pop()
        if obj in seen or obj.Document != document:
            continue
        seen.add(obj)
        if obj not in explicit and (obj in definitions or obj in body_features):
            continue
        if is_group(obj) or _container(obj):
            if selected is not None:
                children = obj.Members if is_group(obj) else obj.Group
                pending.extend(reversed(children))
            continue
        if not _model_shape(obj):
            if (hasattr(obj, "Mesh") or hasattr(obj, "Points") or _draft_type(obj) in ("Dimension", "Text")):
                raise ValueError(f"{obj.Label}: tipo di oggetto non supportato dall'esportazione DXF.")
            continue
        layer = layers.get(obj)
        if obj not in explicit and _is_history(obj, layer):
            continue
        shape = world_shape(obj)
        if shape.isNull():
            if obj not in explicit and obj.isDerivedFrom("PartDesign::Body") and not obj.Tip:
                continue
            raise ValueError(f"{obj.Label}: geometria vuota. Ricalcola il modello prima di esportare.")
        name = layer.Label if layer is not None else getattr(obj, "OriginalLayer", "") or "0"
        visible = (obj.Visibility or (layer is not None and not layer.Visibility)) and not _hidden_ancestor(obj)
        items.append(ExportItem(obj, shape, _layer_name(name), visible))
    return items


def iter_shape_parts(shape):
    """Split aggregates without double-counting solid faces, wire edges or vertices."""
    if shape.ShapeType in ("Compound", "CompSolid"):
        for child in shape.childShapes():
            yield from iter_shape_parts(child)
    else:
        yield shape


def _xyz(code, vector):
    return [(code, vector.x), (code + 10, vector.y), (code + 20, vector.z)]


def _ocs(normal):
    """DXF arbitrary-axis algorithm (including the near-vertical case)."""
    axis = App.Vector(0, 1, 0) if abs(normal.x) < 1 / 64 and abs(normal.y) < 1 / 64 else App.Vector(0, 0, 1)
    x = axis.cross(normal)
    x.normalize()
    return x, normal.cross(x), normal


def _circle_edge(edge, curve):
    axes = _ocs(curve.Axis)
    center = App.Vector(*(curve.Location.dot(axis) for axis in axes))
    tags = [(100, "AcDbCircle"), *_xyz(10, center), (40, curve.Radius), *_xyz(210, curve.Axis)]
    if edge.isClosed():
        return "CIRCLE", tags
    def angle(parameter):
        delta = edge.valueAt(parameter) - curve.Location
        return math.degrees(math.atan2(delta.dot(axes[1]), delta.dot(axes[0]))) % 360
    return "ARC", tags + [(100, "AcDbArc"), (50, angle(edge.FirstParameter)),
                          (51, angle(edge.LastParameter))]


def _spline_edge(edge):
    # OCC can convert a trimmed conic or Bezier to a rational B-spline exactly.
    nurbs = edge.toNurbs().Edges[0]
    curve = nurbs.Curve
    curve.segment(nurbs.FirstParameter, nurbs.LastParameter)
    poles, knots = curve.getPoles(), curve.KnotSequence
    if len(knots) != len(poles) + curve.Degree + 1:
        raise ValueError("Il numero di nodi della spline non è valido per DXF.")
    rational = curve.isRational()
    flags = int(edge.isClosed()) | (4 if rational else 0)
    tags = [(100, "AcDbSpline"), (70, flags), (71, curve.Degree), (72, len(knots)),
            (73, len(poles)), (74, 0)]
    tags.extend((40, knot) for knot in knots)
    if rational:
        tags.extend((41, weight) for weight in curve.getWeights())
    for pole in poles:
        tags.extend(_xyz(10, pole))
    return "SPLINE", tags


def _edge_entity(edge):
    curve = edge.Curve
    if isinstance(curve, Part.Line):
        return "LINE", [(100, "AcDbLine"), *_xyz(10, edge.valueAt(edge.FirstParameter)),
                        *_xyz(11, edge.valueAt(edge.LastParameter))]
    if isinstance(curve, Part.Circle):
        return _circle_edge(edge, curve)
    if isinstance(curve, Part.Ellipse):
        return "ELLIPSE", [(100, "AcDbEllipse"), *_xyz(10, curve.Location),
                           *_xyz(11, curve.XAxis * curve.MajorRadius), *_xyz(210, curve.Axis),
                           (40, curve.MinorRadius / curve.MajorRadius),
                           (41, edge.FirstParameter), (42, edge.LastParameter)]
    return _spline_edge(edge)


def _wire_polyline(wire):
    edges = wire.OrderedEdges
    if len(edges) < 2 or any(not isinstance(edge.Curve, (Part.Line, Part.Circle))
                            or edge.isClosed() for edge in edges):
        return None
    plane = wire.findPlane()
    if plane is None:
        return None
    axes = _ocs(plane.Axis)
    points = [vertex.Point for vertex in wire.OrderedVertexes]
    tags = [(100, "AcDbPolyline"), (90, len(points)), (70, int(wire.isClosed())),
            (38, points[0].dot(axes[2]))]
    for index, point in enumerate(points):
        tags.extend(((10, point.dot(axes[0])), (20, point.dot(axes[1]))))
        if index < len(edges) and isinstance(edges[index].Curve, Part.Circle):
            edge = edges[index]
            angle = edge.LastParameter - edge.FirstParameter
            sign = 1 if edge.Curve.Axis.dot(axes[2]) > 0 else -1
            if edge.Orientation == "Reversed":
                sign *= -1
            tags.append((42, sign * math.tan(angle / 4)))
    return "LWPOLYLINE", tags + _xyz(210, axes[2])


def dxf_entities(item):
    """Yield (entity type, geometry tags). The writer supplies model-space attributes."""
    for shape in iter_shape_parts(item.shape):
        if shape.ShapeType == "Wire":
            polyline = _wire_polyline(shape)
            if polyline is not None:
                yield polyline
            else:
                yield from (_edge_entity(edge) for edge in shape.OrderedEdges)
        elif shape.ShapeType == "Edge":
            yield _edge_entity(shape)
        elif shape.ShapeType == "Vertex":
            yield "POINT", [(100, "AcDbPoint"), *_xyz(10, shape.Point)]
        else:
            raise ValueError(f"{item.obj.Label}: il tipo {shape.ShapeType} richiede geometria ACIS.")
