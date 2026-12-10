"""Read the ACIS entities, block references and modeling payloads of a DXF."""

import codecs
from dataclasses import dataclass, field
import mmap
from pathlib import Path
import struct
from tempfile import NamedTemporaryFile


ACIS_TYPES = frozenset((
    "3DSOLID", "BODY", "REGION", "SURFACE", "EXTRUDEDSURFACE",
    "LOFTEDSURFACE", "PLANESURFACE", "REVOLVEDSURFACE", "SWEPTSURFACE",
))
_CAPTURE = ACIS_TYPES | {"SECTION", "INSERT", "BLOCK", "ENDBLK", "ENDSEC", "ACDSRECORD", "EOF"}
_BINARY_SIGNATURE = b"AutoCAD Binary DXF\r\n\x1a\x00"


@dataclass
class Entity:
    kind: str
    tags: list

    def get(self, code, default=None):
        return next((value for tag, value in self.tags if tag == code), default)

    @property
    def handle(self):
        return self.get(5, "").strip().upper()

    @property
    def layer(self):
        return self.get(8, "0")


@dataclass
class Block:
    base: tuple
    entities: list = field(default_factory=list)


@dataclass
class DxfModel:
    entities: list = field(default_factory=list)
    blocks: dict = field(default_factory=dict)
    payloads: dict = field(default_factory=dict)
    units: int | None = None
    measurement: int | None = None

    def payload(self, entity):
        try:
            return self.payloads[entity.handle]
        except KeyError:
            raise ValueError(
                f"{entity.kind} {entity.handle or '?'} · dati ACIS mancanti nel DXF. "
                "Riapri il DWG originale o riesportalo in DXF conservando i solidi 3D."
            ) from None


def _ascii_tags(stream):
    for raw_code in stream:
        if not raw_code.strip():
            continue
        code = int(raw_code.removeprefix(codecs.BOM_UTF8))
        line = stream.readline()
        if not line:
            raise ValueError("DXF troncato durante la lettura di un valore.")
        yield code, line.rstrip(b"\r\n")
        if code == 0 and line.strip() == b"EOF":
            break


def _numeric_codes():
    types = {}
    for fmt, ranges in [
        ("<d", [(10, 59), (110, 149), (210, 239), (460, 469), (1010, 1059)]),
        ("<h", [(60, 79), (170, 179), (270, 289), (370, 389), (400, 409), (1060, 1070)]),
        ("<i", [(90, 99), (420, 429), (440, 459), (1071, 1071)]),
        ("<q", [(160, 169)]),
        ("<B", [(290, 299)]),
    ]:
        for start, end in ranges:
            types.update(dict.fromkeys(range(start, end + 1), struct.Struct(fmt)))
    return types


_NUMERIC = _numeric_codes()
_SAT_TABLE = bytes(32 if ch == 32 else (159 - ch if 64 <= ch <= 95 else ch ^ 95)
                   for ch in range(256))


def _binary_tags(data):
    offset = len(_BINARY_SIGNATURE)
    # Every drawing starts with group 0, SECTION. R12 and older use one-byte codes.
    legacy = data[offset:offset + 2] == b"\0S"
    while offset < len(data):
        if legacy:
            code = data[offset]
            offset += 1
            if code == 255:
                code = struct.unpack_from("<H", data, offset)[0]
                offset += 2
        else:
            code = struct.unpack_from("<H", data, offset)[0]
            offset += 2
        number = _NUMERIC.get(code)
        if number:
            value = str(number.unpack_from(data, offset)[0]).encode("ascii")
            offset += number.size
        elif 310 <= code < 320 or code == 1004:
            length = data[offset]
            offset += 1
            value = data[offset:offset + length]
            if len(value) != length:
                raise ValueError("Blocco di dati troncato nel DXF binario.")
            offset += length
        else:
            end = data.find(b"\0", offset)
            if end < 0:
                raise ValueError("Stringa troncata nel DXF binario.")
            value = data[offset:end]
            offset = end + 1
        yield code, value
        if code == 0 and value == b"EOF":
            return


def _records(tags, load_payloads, binary, track_payloads):
    kind, values = None, []
    asm_data = sat_started = sat_present = False
    for code, value in tags:
        if code == 0:
            if kind is not None:
                yield kind, values
            kind = value.strip().decode("ascii").upper()
            if kind not in _CAPTURE or (kind == "ACDSRECORD" and not (load_payloads or track_payloads)):
                kind = None
            values = []
            asm_data = sat_started = sat_present = False
        elif track_payloads and not load_payloads and kind == "ACDSRECORD" and code == 310:
            if asm_data:
                # Count the chunks of the current SAB without retaining the
                # potentially multi-megabyte modeling stream or its ASCII hex.
                length = len(value) if binary else len(bytes.fromhex(value.decode("ascii")))
                if values and values[-1][0] == 310:
                    length += values.pop()[1]
                values.append((310, length))
        elif track_payloads and not load_payloads and kind in ACIS_TYPES and code in (1, 3):
            sat_started = sat_started or code == 1
            if sat_started and value and not sat_present:
                values.append((1, b"1"))
                sat_present = True
        elif kind is not None and (kind == "SECTION" or load_payloads or code not in (1, 3, 310)):
            values.append((code, value))
            if kind == "ACDSRECORD" and code == 2:
                asm_data = value.strip() == b"ASM_Data"
    if kind is not None:
        yield kind, values


def _header(tags):
    return {
        value: tags[index + 1][1]
        for index, (code, value) in enumerate(tags[:-1])
        if code == 9
    }


def _encoding(header):
    if header.get(b"$ACADVER", b"").strip() >= b"AC1021":
        return "utf-8"
    page = header.get(b"$DWGCODEPAGE", b"ANSI_1252").strip().decode("ascii")
    suffix = page.rsplit("_", 1)[-1]
    try:
        return codecs.lookup("cp" + suffix).name
    except LookupError:
        return "cp1252"


def _sab_record(tags, binary, load_payloads):
    handle, section, size = None, None, None
    data = bytearray()
    length = 0
    for code, value in tags:
        if code == 2:
            section = value.strip()
        elif section == b"AcDbDs::ID" and code == 320:
            handle = value.strip().decode("ascii").upper()
        elif section == b"ASM_Data":
            if code == 310:
                if load_payloads:
                    data.extend(value if binary else bytes.fromhex(value.decode("ascii")))
                else:
                    length += value
            elif code == 94:
                size = int(value)
    if not load_payloads:
        return handle, bool(length and handle and (size is None or size == length))
    if data and (not handle or size is not None and size != len(data)):
        raise ValueError(f"Record ASM_Data incompleto per l'oggetto {handle or '?'} del DXF.")
    return handle, bytes(data)


def _decode_sat(tags):
    chunks = [(code, value) for code, value in tags if code in (1, 3)]
    if not chunks:
        return ""
    # AutoCAD writes full groups 3 followed by a final group 1. Some
    # third-party writers start a line with group 1 and append groups 3.
    # Decide once per entity, before interpreting escaped or counted strings.
    continued = [i for i, (code, _) in enumerate(chunks) if code == 3]
    native = bool(continued) and chunks[-1][0] == 1 and all(len(chunks[i][1]) == 255 for i in continued)
    if native:
        starts = [i for i in continued if i == 0 or chunks[i - 1][0] == 1]
        if all(i and len(chunks[i - 1][1]) == 255 for i in starts):
            # Exact multiples of 255 can fit either layout. A complete SAT
            # entity record normally ends in '#' (encoded as '|').
            ends = [i for i in continued if chunks[i + 1][0] == 1]
            before = all(chunks[i - 1][1].rstrip().endswith(b"|") for i in starts)
            after = all(chunks[i][1].rstrip().endswith(b"|") for i in ends)
            if before == after:
                raise ValueError("Ordine dei frammenti SAT ambiguo nel DXF.")
            native = before
    lines = []
    if native:
        line = bytearray()
        for code, value in chunks:
            line.extend(value)
            if code == 1:
                lines.append(line)
                line = bytearray()
    else:
        for code, value in chunks:
            if code == 1:
                lines.append(bytearray(value))
            elif lines:
                lines[-1].extend(value)
            else:
                raise ValueError("Continuazione SAT priva della riga iniziale.")
    # ACIS text written before R2013: printable characters use two ranges,
    # spaces are literals, and encoded capital A has an extra padding byte.
    return "\n".join(line.replace(b"^ ", b"^").translate(_SAT_TABLE).decode("latin1") for line in lines)


def _read_model(source_tags, binary, load_payloads, paper_space, payload_handles):
    model = DxfModel()
    section, block, encoding = "", None, "cp1252"
    layout_owners = {}
    for kind, raw in _records(source_tags, load_payloads, binary, payload_handles is not None):
        if kind == "SECTION":
            section = next((v.strip().decode("ascii") for c, v in raw if c == 2), "")
            if section == "HEADER":
                header = _header(raw)
                encoding = _encoding(header)
                if b"$INSUNITS" in header:
                    model.units = int(header[b"$INSUNITS"])
                if b"$MEASUREMENT" in header:
                    model.measurement = int(header[b"$MEASUREMENT"])
            continue
        if kind == "ENDSEC":
            section, block = "", None
            continue
        if kind == "ACDSRECORD" and section == "ACDSDATA":
            handle, payload = _sab_record(raw, binary, load_payloads)
            if payload:
                if payload_handles is not None:
                    payload_handles.add(handle)
                if load_payloads:
                    if handle in model.payloads:
                        raise ValueError(f"Dati ACIS duplicati per l'oggetto {handle}.")
                    model.payloads[handle] = payload
            continue
        if section not in ("BLOCKS", "ENTITIES"):
            continue
        tags = [(c, v.decode(encoding, "replace")) for c, v in raw if c not in (1, 3, 310)]
        entity = Entity(kind, tags)
        if kind == "BLOCK":
            name = entity.get(2, "").upper()
            block = Block(tuple(float(entity.get(code, 0)) for code in (10, 20, 30)))
            model.blocks[name] = block
            owner = entity.get(330, "").strip().upper()
            if owner and (name == "*MODEL_SPACE" or name.startswith("*PAPER_SPACE")):
                layout_owners[owner] = name
            if name == "*MODEL_SPACE" or (paper_space and name.startswith("*PAPER_SPACE")):
                # Only the active layouts are normally stored in ENTITIES.
                # Some writers put entities in the layout block definition.
                block.entities = model.entities
        elif kind == "ENDBLK":
            block = None
        elif kind in ACIS_TYPES or kind == "INSERT":
            if section == "BLOCKS" and block is not None:
                block.entities.append(entity)
            elif section == "ENTITIES":
                layout = entity.get(410, "").strip().upper()
                owner = entity.get(330, "").strip().upper()
                # The canonical owner works even when the displayed layout name is localized.
                is_paper = (layout_owners[owner].startswith("*PAPER_SPACE") if owner in layout_owners
                            else bool(int(entity.get(67, 0))) or layout not in ("", "MODEL"))
                if not paper_space and is_paper:
                    continue
                model.entities.append(entity)
            if load_payloads and kind in ACIS_TYPES:
                sat = _decode_sat(raw)
                if sat:
                    model.payloads[entity.handle] = sat
            if payload_handles is not None and kind in ACIS_TYPES and any(c == 1 and v for c, v in raw):
                payload_handles.add(entity.handle)
    return model


def read_model(path, *, load_payloads=True, paper_space=False, payload_handles=None):
    """Read model-space records; optionally collect handles with attached modeling data."""
    with open(path, "rb") as stream:
        if stream.read(len(_BINARY_SIGNATURE)) != _BINARY_SIGNATURE:
            stream.seek(0)
            return _read_model(_ascii_tags(stream), False, load_payloads, paper_space, payload_handles)
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            try:
                return _read_model(_binary_tags(data), True, load_payloads, paper_space, payload_handles)
            except (IndexError, struct.error) as error:
                raise ValueError("File DXF binario troncato.") from error


def iter_solid_payloads(path):
    """Iterate model and definition payloads once per handle, in source coordinates."""
    model = read_model(path)
    seen = set()
    for entities in [model.entities, *(block.entities for block in model.blocks.values())]:
        for entity in entities:
            if entity.kind in ACIS_TYPES and entity.handle not in seen:
                seen.add(entity.handle)
                yield entity.handle, entity.layer, model.payload(entity)


def normalize_binary_dxf(path, temp_folder):
    """Feed FreeCAD's ASCII DXF importer equivalent groups from a binary DXF."""
    path = Path(path)
    with path.open("rb") as stream:
        if stream.read(len(_BINARY_SIGNATURE)) != _BINARY_SIGNATURE:
            return path
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            with NamedTemporaryFile(dir=temp_folder, suffix=".dxf", delete=False) as output:
                for code, value in _binary_tags(data):
                    if 310 <= code < 320 or code == 1004:
                        value = value.hex().upper().encode("ascii")
                    elif b"\n" in value or b"\r" in value:
                        raise ValueError(f"DXF binario: testo multilinea non rappresentabile nel gruppo {code}.")
                    output.write(f"{code:3d}\n".encode("ascii"))
                    output.write(value + b"\n")
                return Path(output.name)
