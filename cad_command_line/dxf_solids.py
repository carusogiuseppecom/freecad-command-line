"""Rebuild model-space solids at their DXF insertion locations."""

import math
from types import SimpleNamespace

import FreeCAD as App

from .dxf_payload import read_model
from .dxf_probe import placed_handles


def _drawing_scale(model, factor):
    import importDXF

    # Use the same unit table as FreeCAD's 2D importer. Its current C++ reader
    # distinguishes an explicit unitless drawing from a missing INSUNITS header.
    header = []
    if model.units is not None:
        header.extend(([9, "$INSUNITS"], [70, model.units]))
    legacy = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft").GetBool(
        "dxfUseLegacyImporter", False
    )
    if model.measurement is not None and (model.units is None or legacy):
        header.extend(([9, "$MEASUREMENT"], [70, model.measurement]))
    return factor * importDXF.getScaleFromDXF(SimpleNamespace(data=header))


def _vector(entity, code, default):
    return App.Vector(*(float(entity.get(code + axis * 10, value))
                        for axis, value in enumerate(default)))


def _instance_matrices(entity, base):
    """Apply INSERT's OCS, rotation, scale and base point, including MINSERT arrays."""
    normal = _vector(entity, 210, (0, 0, 1))
    if not normal.Length:
        raise ValueError(f"Normale nulla nel riferimento di blocco {entity.handle}.")
    normal.normalize()
    # DXF arbitrary-axis algorithm for an object coordinate system.
    reference = (App.Vector(0, 1, 0) if abs(normal.x) < 1 / 64 and abs(normal.y) < 1 / 64
                 else App.Vector(0, 0, 1))
    xaxis = reference.cross(normal)
    xaxis.normalize()
    yaxis = normal.cross(xaxis)
    ocs = App.Matrix(xaxis, yaxis, normal)
    origin = ocs.multVec(_vector(entity, 10, (0, 0, 0)))

    angle = math.radians(float(entity.get(50, 0)))
    xrot = xaxis * math.cos(angle) + yaxis * math.sin(angle)
    yrot = yaxis * math.cos(angle) - xaxis * math.sin(angle)
    xcol = xrot * float(entity.get(41, 1))
    ycol = yrot * float(entity.get(42, 1))
    zcol = normal * float(entity.get(43, 1))
    origin = origin - App.Matrix(xcol, ycol, zcol).multVec(App.Vector(*base))
    cols, rows = int(entity.get(70, 1)), int(entity.get(71, 1))
    if min(cols, rows) < 1 or min(xcol.Length, ycol.Length, zcol.Length) == 0:
        raise ValueError(f"Numero di elementi o scala non validi nel blocco {entity.handle}.")
    col_step = xrot * float(entity.get(44, 0))
    row_step = yrot * float(entity.get(45, 0))
    for row in range(rows):
        for col in range(cols):
            position = origin + col_step * col + row_step * row
            yield App.Matrix(xcol, ycol, zcol, position)


def _model_shapes(model, matrix):
    from .acis_shape import read_acis_shape

    cache = {}
    progress = None

    def visit(entities, parent, inherited_layer, path):
        for entity in entities:
            layer = inherited_layer if entity.layer == "0" else entity.layer
            if entity.kind == "INSERT":
                name = entity.get(2, "").upper()
                block = model.blocks.get(name)
                if block is None or not block.entities:
                    continue
                if name in path:
                    raise ValueError(f"Riferimento circolare al blocco {name}.")
                for matrix in _instance_matrices(entity, block.base):
                    yield from visit(block.entities, parent.multiply(matrix), layer, (*path, name))
                continue
            label = f"{entity.kind} {entity.handle}"
            if entity.kind != "3DSOLID":
                raise ValueError(f"{label} · l’importazione di questo tipo di entità ACIS non è supportata.")
            if entity.handle not in cache:
                payload = model.payload(entity)
                try:
                    cache[entity.handle] = read_acis_shape(payload)
                except Exception as error:
                    raise ValueError(f"{label} · {error}") from error
                if progress is not None:
                    progress.next()
            shape = cache[entity.handle]
            if not parent.isUnity():
                shape = shape.transformed(parent, checkScale=True)
            if not shape.Solids or not shape.isValid() or shape.Volume <= 0:
                raise ValueError(f"{label} · la forma trasformata non è un solido valido.")
            yield shape, label, layer

    if App.GuiUp:
        total = len(set(placed_handles(model)))
        if total:
            progress = App.Base.ProgressIndicator()
            progress.start("Ricostruzione delle entità 3D del disegno", total)
    try:
        return list(visit(model.entities, matrix, "0", ()))
    finally:
        if progress is not None:
            progress.stop()


def read_dxf_solids(path, scale=1.0, *, paper_space=False):
    """Read all placed solids before creating document objects. Coordinates are in mm."""
    model = read_model(path, paper_space=paper_space)
    matrix = App.Matrix()
    matrix.scale(_drawing_scale(model, scale))
    return _model_shapes(model, matrix)
