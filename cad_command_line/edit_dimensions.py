"""Editable millimetre dimensions of one existing drawing object."""

import math
import re

import FreeCAD as App
import Part

from .drawing import TOLERANCE


_PART_FIELDS = {
    "Part::Cylinder": ("Radius", "Height"),
    "Part::Cone": ("Radius1", "Radius2", "Height"),
    "Part::Sphere": ("Radius",),
    "Part::Box": ("Length", "Width", "Height"),
    "Part::Plane": ("Length", "Width"),
    "Part::Torus": ("Radius1", "Radius2"),
    "Part::Circle": ("Radius",),
}
_DRAFT_FIELDS = {"Circle": ("Radius",), "Rectangle": ("Length", "Height")}


def _driven_properties(obj):
    return {re.split(r"[.\[]", path, maxsplit=1)[0] for path, _ in obj.ExpressionEngine}


def _writable(obj, names, derived=()):
    driven = _driven_properties(obj)
    return (driven.isdisjoint((*names, *derived))
            and all("ReadOnly" not in obj.getEditorMode(name) for name in names))


def _part_type(obj):
    kind = obj.TypeId
    for prefix in ("PartDesign::Additive", "PartDesign::Subtractive"):
        if kind.startswith(prefix):
            return "Part::" + kind[len(prefix):]
    return kind


def _line_endpoints(obj):
    if obj.TypeId == "Part::Line":
        return tuple(App.Vector(*(getattr(obj, axis + i).Value for axis in "XYZ")) for i in ("1", "2"))
    return obj.Points


def _local_shape(obj):
    shape = obj.Shape.copy()
    shape.Placement = App.Placement()
    return shape


def _static_cylinder(shape):
    """Recognize only a closed, full cylinder with two circular end caps."""
    if shape.ShapeType != "Solid" or len(shape.Faces) != 3:
        return None
    caps = []
    barrel = None
    for face in shape.Faces:
        surface = face.Surface
        if isinstance(surface, Part.Cylinder):
            barrel = face
        elif isinstance(surface, Part.Plane) and len(face.Wires) == 1 and len(face.Edges) == 1:
            edge = face.Edges[0]
            if not edge.isClosed() or not isinstance(edge.Curve, Part.Circle):
                return None
            caps.append(face)
    if barrel is None or len(caps) != 2 or not shape.isValid():
        return None
    axis = barrel.Surface.Axis
    radius = barrel.Surface.Radius
    caps.sort(key=lambda f: f.CenterOfMass.dot(axis))
    base, top = (cap.CenterOfMass for cap in caps)
    delta = top - base
    height = delta.dot(axis)
    if height <= TOLERANCE or (delta - axis * height).Length > TOLERANCE:
        return None
    if any(abs(cap.Surface.Axis.dot(axis)) < 1 - 1e-10
           or abs(cap.Edges[0].Curve.Radius - radius) > TOLERANCE for cap in caps):
        return None
    if not math.isclose(abs(shape.Volume), math.pi * radius ** 2 * height, rel_tol=1e-8):
        return None
    # Keep the seam at the same azimuth even for an imported, rotated cylinder.
    u, _, v, _ = barrel.ParameterRange
    radial = barrel.valueAt(u, v) - base
    radial -= axis * radial.dot(axis)
    frame = App.Placement(base, App.Rotation(radial, axis.cross(radial), axis, "ZXY"))
    return radius, height, frame, (barrel, caps[1], caps[0])


def _static_fields(shape):
    if shape.ShapeType in ("Edge", "Wire") and len(shape.Edges) == 1:
        edge = shape.Edges[0]
        if isinstance(edge.Curve, Part.Line) and edge.Length > TOLERANCE:
            return {"Length": edge.Length}
    cylinder = _static_cylinder(shape)
    if cylinder:
        return {"Radius": cylinder[0], "Height": cylinder[1]}
    return {}


def _dimension_properties(obj):
    draft_type = getattr(getattr(obj, "Proxy", None), "Type", None)
    if obj.TypeId == "Part::Line":
        return (), ("X2", "Y2", "Z2"), ()
    if draft_type == "Wire" and not obj.Base and not obj.Tool and not obj.Closed and len(obj.Points) == 2:
        return (), ("Points",), ("Start", "End", "Length")
    return _PART_FIELDS.get(_part_type(obj), ()) or _DRAFT_FIELDS.get(draft_type, ()), (), ()


def dimension_notice(obj):
    names, line_properties, derived = _dimension_properties(obj)
    if not (names or line_properties):
        return ""
    driven = _driven_properties(obj)
    formulas = [key for key in (*names, *line_properties, *derived) if key in driven]
    locked = [key for key in (*names, *line_properties) if key not in driven and "ReadOnly" in obj.getEditorMode(key)]
    messages = []
    if formulas:
        messages.append(f"Un’espressione controlla {', '.join(formulas)}. Modifica la formula nella scheda Dati "
                        "oppure rimuovila per inserire la quota direttamente.")
    if locked:
        messages.append(f"Proprietà in sola lettura ({', '.join(locked)}). Modifica la funzione che le determina.")
    return " ".join(messages)


def fields_for(obj):
    """Return editable dimensions in mm; an empty dict requests the native editor."""
    names, line_properties, derived = _dimension_properties(obj)
    if names:
        return {key: getattr(obj, key).Value for key in names if _writable(obj, (key,))}
    if line_properties and _writable(obj, line_properties, derived):
        start, end = _line_endpoints(obj)
        length = (end - start).Length
        if length > TOLERANCE:
            return {"Length": length}
    if obj.TypeId == "Part::Feature" and not obj.Shape.isNull() and _writable(obj, ("Shape",)):
        return _static_fields(obj.Shape)
    return {}


def _resize_static(obj, values):
    shape = _local_shape(obj)
    if "Length" in values:
        edge = shape.Edges[0]
        start, end = [v.Point for v in edge.Vertexes]
        end = start + (end - start) * (values["Length"] / edge.Length)
        segment = Part.makeLine(start, end)
        if edge.Orientation == "Reversed":
            segment.reverse()
        result = Part.Wire(segment) if shape.ShapeType == "Wire" else segment
    else:
        _, _, frame, original_faces = _static_cylinder(shape)
        cylinder = Part.makeCylinder(values["Radius"], values["Height"])
        cylinder.transformShape(frame.toMatrix(), True)
        # Preserve face indices (and their appearances and references) when the
        # input file stores the two caps and the lateral face in another order.
        mapped = [cylinder.Faces[next(i for i, face in enumerate(original_faces) if face.isSame(old))]
                  for old in shape.Faces]
        result = Part.makeSolid(Part.makeShell(mapped))
        if shape.Volume < 0:
            result.reverse()
    result.Placement = obj.Placement
    obj.Shape = result


def apply_dimensions(obj, changes):
    """Apply validated edits in the caller's transaction; retain the object and its placement."""
    editable = fields_for(obj)
    kind = _part_type(obj)
    for key, value in changes.items():
        if key not in editable:
            raise ValueError(dimension_notice(obj) or "La quota non è più modificabile. Ripeti EDIT.")
        can_be_zero = kind == "Part::Cone" and key in ("Radius1", "Radius2")
        if not math.isfinite(value) or (value < 0 if can_be_zero else value <= TOLERANCE):
            raise ValueError("Inserisci una misura positiva e finita (zero è ammesso per la punta di un cono).")
    values = {**editable, **changes}
    if kind in ("Part::Cone", "Part::Torus"):
        r1 = values.get("Radius1", obj.Radius1.Value)
        r2 = values.get("Radius2", obj.Radius2.Value)
        if kind == "Part::Cone" and abs(r1 - r2) <= TOLERANCE:
            raise ValueError("I raggi di base e superiore del cono devono essere diversi.")
        if kind == "Part::Torus" and r1 - r2 <= TOLERANCE:
            raise ValueError("Il raggio del tubo deve essere minore del raggio centrale.")
    if not changes:
        return
    try:
        if obj.TypeId == "Part::Feature":
            _resize_static(obj, values)
        elif obj.TypeId == "Part::Line" or getattr(getattr(obj, "Proxy", None), "Type", None) == "Wire":
            start, end = _line_endpoints(obj)
            end = start + (end - start) * (values["Length"] / (end - start).Length)
            if obj.TypeId == "Part::Line":
                obj.X2, obj.Y2, obj.Z2 = end
            else:
                obj.Points = [start, end]
        else:
            for key, value in changes.items():
                setattr(obj, key, value)
        obj.Document.recompute()
        if not obj.isValid() or obj.Shape.isNull() or not obj.Shape.isValid():
            raise ValueError("Queste misure non producono una geometria valida.")
    except (Part.OCCError, RuntimeError) as error:
        raise ValueError("FreeCAD non riesce ad applicare queste misure.") from error
