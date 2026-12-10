"""Export an editable model-space drawing (AutoCAD 2010 ASCII DXF, mm)."""

from collections import Counter
from itertools import count
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4

from .dxf_payload import _SAT_TABLE, read_model


def _acis_tags(kind, sat):
    yield 100, "AcDbModelerGeometry"
    yield 70, 1
    for line in sat.splitlines():
        # The SAT transform is symmetric, with one padding space for capital A.
        encoded = line.rstrip().encode("ascii").translate(_SAT_TABLE).replace(b"^", b"^ ")
        text = encoded.decode("ascii")
        # ShapeManager expects full group-3 chunks BEFORE the final group 1.
        start = 0
        while len(text) - start > 255:
            yield 3, text[start:start + 255]
            start += 255
        yield 1, text[start:]
    if kind == "3DSOLID":
        yield 100, "AcDb3dSolid"
        yield 350, "0"


def _template_records():
    # Empty R2010 metric drawing generated with ezdxf; includes block records,
    # layouts and dictionaries. No runtime DXF library is needed.
    lines = iter(Path(__file__).with_name("model_mm.dxf").read_text(encoding="utf-8").splitlines())
    record = []
    for code, value in zip(lines, lines):
        code = int(code)
        if code == 0 and record:
            yield record
            record = []
        record.append((code, value))
    if record:
        yield record


def _replace(tags, values):
    return [(code, values.get(code, value)) for code, value in tags]


def _extent(boxes):
    return [(min(getattr(b, axis + "Min") for b in boxes),
             max(getattr(b, axis + "Max") for b in boxes)) for axis in "XYZ"]


def _layer_record(record, layer, extra=None):
    values = {62: layer.color if layer.visible else -layer.color}
    if extra:
        values.update(extra)
    record = _replace(record, values)
    if layer.true_color is not None:
        position = next(i for i, (code, _) in enumerate(record) if code == 62)
        record.insert(position + 1, (420, layer.true_color))
    return record


def _drawing_records(entities, layers, items):
    handles = count(0x100)  # model_mm.dxf reserves handles below 0x100.
    by_layer = {layer.name.casefold(): layer for layer in layers}
    extra_layers = [layer for key, layer in by_layer.items() if key not in ("0", "defpoints")]
    boxes = [item.shape.BoundBox for item in items]
    visible = [box for box, item in zip(boxes, items)
               if item.visible and by_layer[item.layer.casefold()].visible]
    (x0, x1), (y0, y1), _ = _extent(visible or boxes)
    view = {12: (x0 + x1) / 2, 22: (y0 + y1) / 2,
            40: 1.15 * max(1, y1 - y0, (x1 - x0) / 1.34)}
    end_handle = 0x100 + len(extra_layers) + len(entities)
    for record in _template_records():
        fields = dict(record)
        kind = fields.get(0)
        if kind == "SECTION" and (2, "HEADER") in record:
            i = record.index((9, "$HANDSEED"))
            record[i + 1] = (5, f"{end_handle:X}")
            extent = _extent(boxes)
            for side, var in enumerate(("$EXTMIN", "$EXTMAX")):
                i = record.index((9, var)) + 1
                record[i:i + 3] = [(10 + 10 * j, pair[side]) for j, pair in enumerate(extent)]
            for var in ("$FINGERPRINTGUID", "$VERSIONGUID"):
                i = record.index((9, var))
                record[i + 1] = (2, "{" + str(uuid4()).upper() + "}")
        elif kind == "VPORT" and fields[2].lower() == "*active":
            record = _replace(record, view)
        elif kind == "TABLE" and fields[2] == "LAYER":
            record = _replace(record, {70: 2 + len(extra_layers)})
        elif kind == "LAYER":
            if fields[2] == "0":
                for layer in extra_layers:
                    yield _layer_record(record, layer, {5: f"{next(handles):X}", 2: layer.name})
            layer = by_layer.get(fields[2].casefold())
            if layer:
                record = _layer_record(record, layer)
        yield record
        if kind == "SECTION" and fields.get(2) == "ENTITIES":
            for item, name, geometry in entities:
                tags = [(0, name), (5, f"{next(handles):X}"), (330, "17"),
                        (100, "AcDbEntity"), (8, item.layer)]
                if not item.visible and by_layer[item.layer.casefold()].visible:
                    tags.append((60, 1))
                yield tags
                yield geometry


def _geometry(items, progress=None):
    from .export_acis import UnsupportedSolid, sat_for_region, sat_for_solid
    from .export_entities import dxf_entities, iter_shape_parts

    entities, pending = [], []
    for pos, item in enumerate(items, 1):
        if progress:
            progress(f"Geometria {pos}/{len(items)} · {item.obj.Label}")
        for part in iter_shape_parts(item.shape):
            kind = part.ShapeType
            try:
                if kind == "Solid":
                    try:
                        sat = sat_for_solid(part)
                    except UnsupportedSolid:
                        pending.append((len(entities), item, part))
                        entities.append(None)
                        continue
                    entities.append((item, "3DSOLID", _acis_tags("3DSOLID", sat)))
                elif kind == "Face" and part.findPlane() is not None:
                    entities.append((item, "REGION", _acis_tags("REGION", sat_for_region(part))))
                else:
                    for name, tags in dxf_entities(item._replace(shape=part)):
                        entities.append((item, name, tags))
            except (ValueError, RuntimeError) as error:
                raise ValueError(f"{item.obj.Label} · {error}") from error
    if pending:
        from .export_cad_bridge import convert_solids
        with TemporaryDirectory(prefix="cad-dxf-") as directory:
            batch = [(part, f"FC{idx}") for idx, item, part in pending]
            label = f"Conversione di {len(batch)} solidi con AutoCAD…"
            source = convert_solids(batch, Path(directory), (lambda: progress(label)) if progress else None)
            model = read_model(source)
            bodies = {}
            for entity in model.entities:
                if entity.kind == "3DSOLID":
                    if entity.layer in bodies:
                        raise ValueError("Il convertitore 3D ha duplicato un solido.")
                    bodies[entity.layer] = model.payload(entity)
            if set(bodies) != {layer for _, layer in batch}:
                raise ValueError("Il convertitore 3D ha restituito un insieme di solidi incompleto.")
            for idx, item, _ in pending:
                sat = bodies[f"FC{idx}"]
                if not isinstance(sat, str) or not sat.strip():
                    raise ValueError("Il convertitore 3D non ha prodotto un solido SAT per " + item.obj.Label)
                entities[idx] = (item, "3DSOLID", _acis_tags("3DSOLID", sat))
    return entities


def export_document(document, filename, selected=None, progress=None):
    from .export_entities import collect_layers, collect_objects

    if document is None:
        raise ValueError("Apri prima un disegno.")
    target = Path(filename).expanduser().resolve()
    if target.suffix.lower() != ".dxf":
        raise ValueError("Scegli un file con estensione .dxf.")
    document.recompute()
    items = list(collect_objects(document, selected))
    if not items:
        raise ValueError("Nessuna geometria da esportare.")
    layers = collect_layers(document, items)
    entities = _geometry(items, progress)
    if not entities:
        raise ValueError("Nessuna entità DXF da scrivere.")
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\r\n",
                                dir=target.parent, suffix=".dxf", delete=False) as output:
            temp = Path(output.name)
            for record in _drawing_records(entities, layers, items):
                for code, value in record:
                    text = str(value)
                    if "\n" in text or "\r" in text or "\0" in text:
                        raise ValueError("Il disegno contiene un valore DXF non valido.")
                    output.write(f"{code:3d}\n{text}\n")
        os.replace(temp, target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return Counter(name for _, name, _ in entities)


def export(objectslist, filename):
    """FreeCAD File > Export entry point; the caller supplies the selection."""
    if not objectslist:
        raise ValueError("Seleziona gli oggetti da esportare oppure usa EXPORTDXF per tutto il documento.")
    return export_document(objectslist[0].Document, filename, objectslist)
