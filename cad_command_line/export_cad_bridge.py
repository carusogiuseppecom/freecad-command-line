"""Use the STEP translator and Core Console of a local AutoCAD installation."""

from collections import Counter
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from .dxf_payload import read_model


_SCRIPT = """(setvar "CMDECHO" 0)
(defun fcl-tag (blk lay / en data)
  (entmake (list '(0 . "LAYER") '(100 . "AcDbSymbolTableRecord")
    '(100 . "AcDbLayerTableRecord") (cons 2 lay) '(70 . 0) '(62 . 7) '(6 . "Continuous")))
  (setq en (tblobjname "BLOCK" blk))
  (while (and en (setq en (entnext en))
              (/= "ENDBLK" (cdr (assoc 0 (setq data (entget en))))))
    (if (= "3DSOLID" (cdr (assoc 0 data)))
      (entmod (subst (cons 8 lay) (assoc 8 data) data))))
  (princ))
(defun fcl-flatten (/ depth ss i)
  (setq depth 0)
  (while (and (< depth 8) (setq ss (ssget "_X" '((0 . "INSERT") (410 . "Model")))))
    (setq i 0 depth (1+ depth))
    (repeat (sslength ss)
      (command "_.EXPLODE" (ssname ss i))
      (setq i (1+ i))))
  (princ))
"""


def _write_step(items, filename):
    import FreeCAD as App
    import Import

    active = App.activeDocument()
    document = App.newDocument("DxfSolidExport", hidden=True, temp=True)
    try:
        objects = []
        for index, (shape, _) in enumerate(items):
            part = document.addObject("Part::Feature", "FCDX%06d" % index)
            part.Label = part.Name
            # STEP export can omit the top-level placement of a single part.
            # Bake it into the exact curves and surfaces of the temporary copy.
            # Separate topology keeps coincident instances as distinct STEP products.
            shape = shape.copy(False)
            placement = shape.Placement
            if not placement.isIdentity():
                shape.Placement = App.Placement()
                shape = shape.transformed(placement.toMatrix(), copy=True)
            part.Shape = shape
            objects.append(part)
        document.recompute()
        Import.export(objects, str(filename))
        return [part.Label for part in objects]
    finally:
        App.closeDocument(document.Name)
        if active is not None and App.activeDocument() is not active:
            App.setActiveDocument(active.Name)


def _run(args, directory, output, program, heartbeat):
    log_path = directory / (output.stem + "-" + output.suffix[1:] + ".log")
    with log_path.open("wb") as log:
        deadline = monotonic() + 600
        with subprocess.Popen(args, cwd=directory, stdin=subprocess.DEVNULL,
                              stdout=log, stderr=subprocess.STDOUT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as result:
            try:
                while result.poll() is None:
                    if heartbeat:
                        heartbeat()
                    if monotonic() >= deadline:
                        raise RuntimeError(f"{program} non ha completato la conversione entro 10 minuti.")
                    try:
                        result.wait(timeout=0.15)
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if result.poll() is None:
                    result.kill()
    if result.returncode or not output.is_file() or not output.stat().st_size:
        with log_path.open("rb") as stream:
            stream.seek(max(0, log_path.stat().st_size - 2048))
            tail = stream.read()
        detail = tail.decode("utf-16-le" if b"\x00" in tail else "utf-8", errors="replace")
        raise RuntimeError(f"{program} non ha generato il file {output.name}. {detail.strip()[-450:]}")


def convert_solids(items, directory, heartbeat=None):
    """Return a temporary R2010 DXF with one model-space 3DSOLID per input.

    Each item is a world-space solid and a unique ASCII staging layer supplied by
    the caller. The caller owns the temporary directory and the returned DXF.
    """
    from .dwg_reader import _autocad_console

    items = list(items)
    layers = [layer for _, layer in items]
    if not items or any(not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,80}", layer) for layer in layers):
        raise ValueError("Identificatore temporaneo del solido DXF non valido.")
    if len(set(layer.upper() for layer in layers)) != len(layers):
        raise ValueError("Identificatori temporanei dei solidi DXF duplicati.")

    console = _autocad_console()
    if not console or not console.with_name("AcTranslators.exe").is_file():
        raise ValueError("Per esportare questi solidi serve un’installazione locale di AutoCAD "
                         "con il traduttore STEP e Core Console.")
    folder = Path(directory).resolve() / "autocad"
    folder.mkdir()
    step = folder / "geometry.stp"
    dwg = folder / "geometry.dwg"
    dxf = folder / "geometry.dxf"
    blocks = _write_step(items, step)
    _run([console.with_name("AcTranslators.exe"), "-i", step, "-o", dwg], folder, dwg, "AutoCAD", heartbeat)

    # STEP products become DWG blocks. Tag the bodies before EXPLODE applies
    # all instance transforms, so solids can be matched without relying on order.
    script = folder / "export.scr"
    commands = [f'(fcl-tag "{block}" "{layer}")' for block, layer in zip(blocks, layers)]
    commands += ["(fcl-flatten)", "_.DXFOUT", dxf.name, "_Version", "2010", "16", "_.QUIT", "_Yes", ""]
    script.write_text(_SCRIPT + "\n".join(commands), encoding="ascii")
    with TemporaryDirectory(prefix="ac-") as profile:
        _run([console, "/i", dwg, "/s", script, "/l", "en-US", "/isolate",
              "FreeCADCommandLine-" + Path(profile).name, profile], folder, dxf, "AutoCAD Core Console", heartbeat)

    model = read_model(dxf)
    actual = Counter(entity.layer for entity in model.entities if entity.kind == "3DSOLID")
    if (model.units != 4 or actual != Counter(layers) or len(model.entities) != len(items)
            or any(not model.payload(entity) for entity in model.entities)):
        raise ValueError("AutoCAD non ha restituito un solido 3D in millimetri per ogni oggetto richiesto.")
    return dxf
