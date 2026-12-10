"""Rebuild closed ACIS bodies from a DXF entity without opening another document."""

import io
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import FreeCAD as App
import Part

from ._inventorloader import Acis, Acis2Step


def _positive_solid(shape):
    solids = shape.Solids
    if len(solids) != 1 or not solids[0].isValid():
        raise ValueError("Il guscio ACIS non forma un solido valido.")
    solid = solids[0]
    if solid.Volume < 0:
        solid.reverse()
    if not math.isfinite(solid.Volume) or solid.Volume <= 0:
        raise ValueError("Volume ACIS non valido.")
    return solid


def _shell_solid(lump, shell, folder):
    faces = shell.getFaces()
    if not faces:
        raise ValueError("Il guscio ACIS è privo di facce.")
    # A full periodic surface can close a shell without any trimming edges.
    if len(faces) == 1 and not faces[0].getLoops():
        surface = faces[0].getSurface()
        if isinstance(surface, Acis.SurfaceSphere):
            return _positive_solid(Part.makeSphere(abs(surface.radius), surface.center, surface.pole))
        if isinstance(surface, Acis.SurfaceTorus):
            return _positive_solid(Part.makeTorus(abs(surface.major), abs(surface.minor),
                                                  surface.center, surface.axis))
    path = Acis2Step.export_shell(str(folder / "shell"), lump, shell)
    shape = Part.read(path)
    shells = shape.Shells
    # The STEP writer checks that every ACIS face produced a STEP face. OCC may
    # split a trimmed face when reading it back (e.g. at a periodic seam).
    if len(shells) != 1 or not shells[0].isClosed() or len(shape.Faces) < len(faces):
        raise ValueError("La ricostruzione delle facce ACIS non ha prodotto un guscio chiuso completo.")
    return _positive_solid(Part.makeSolid(shells[0]))


def _lump_solid(lump, folder):
    shells = [_shell_solid(lump, shell, folder) for shell in lump.getShells()]
    if not shells:
        raise ValueError("Componente ACIS privo di gusci.")
    if len(shells) == 1:
        return shells[0]
    shells.sort(key=lambda shell: shell.Volume, reverse=True)
    # A lump describes its external boundary and enclosed cavities explicitly.
    # Preserve the original boundaries without boolean cutting or subtracting
    # independently approximated spline volumes to decide validity.
    boundaries = [shells[0].OuterShell]
    for void in shells[1:]:
        inside = void.OuterShell
        inside.reverse()
        boundaries.append(inside)
    return _positive_solid(Part.makeSolid(Part.makeCompound(boundaries)))


def read_acis_shape(payload):
    """Return one detached Part shape in drawing units for an embedded SAT or SAB."""
    binary = isinstance(payload, bytes)
    stream = io.BytesIO(payload) if binary else io.StringIO(payload.replace("\r\n", "\n"))
    reader = Acis.AcisReader(stream)
    try:
        if binary:
            reader.readBinary()
        else:
            reader.readText()
        # DXF model space and INSERT transforms use drawing units. The caller
        # applies the drawing's import scale equally to wire and solid geometry.
        reader.header.scale = 1.0
        bodies = []
        for record in reader.getRecords():
            if record is None:
                continue
            if record.name.startswith(("Begin-of-ACIS-History", "End-of-ACIS", "End-of-ASM")):
                break
            entity = Acis.createEntity(record)
            if entity is None and (record.name in ("body", "lump", "shell", "face", "loop", "edge",
                                                   "coedge", "transform", "point", "vertex")
                                   or record.name.endswith(("-surface", "-curve"))):
                raise ValueError(f"Record ACIS non supportato: {record.name} ({record.index}).")
            if record.name == "body":
                bodies.append(entity)
        shapes = []
        with TemporaryDirectory(prefix="freecad-acis-") as directory:
            for body in bodies:
                transform = body.getTransform()
                lumps = body.getLumps()
                if not lumps:
                    raise ValueError("Il corpo ACIS non contiene componenti solide.")
                for lump in lumps:
                    shape = _lump_solid(lump, Path(directory))
                    if transform:
                        shape = _positive_solid(shape.transformed(transform.matrix, checkScale=True))
                    shapes.append(shape)
        if not shapes:
            raise ValueError("L’entità ACIS non contiene solidi.")
        return shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)
    finally:
        Acis.setReader(None)
        Acis.releaseMemory()
        Acis2Step._finalizeExport()
