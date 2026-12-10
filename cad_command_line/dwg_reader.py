"""FreeCAD File > Open/Import handlers, shared with the command-line workbench."""

from pathlib import Path
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

import FreeCAD as App

from .dxf_probe import probe_acis
from .dxf_payload import normalize_binary_dxf


BUNDLED_CONVERTER = Path(__file__).resolve().parents[1] / "vendor" / "libredwg" / "dwg2dxf.exe"


def source_and_converter(filename):
    source = Path(filename).expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() not in (".dwg", ".dxf"):
        raise ValueError("Seleziona un file DWG o DXF.")
    if source.suffix.lower() == ".dxf":
        return source, None

    import importDWG

    converter = importDWG.get_libredwg_converter("dwg2dxf") or BUNDLED_CONVERTER
    if not Path(converter).is_file():
        raise ValueError("Ripristina vendor/libredwg nell’add-on o configura dwg2dxf nelle preferenze DWG.")
    return source, converter


def _run_converter(args, folder, output, cancelled, *, native=False):
    log = folder / (output.stem + ".log")
    last_growth, last_size = monotonic(), 0
    with log.open("wb") as stream, subprocess.Popen(
        args, cwd=folder, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        while process.poll() is None:
            if cancelled is not None and cancelled.is_set():
                process.kill()
                raise InterruptedError("Importazione annullata.")
            if native:
                size = output.stat().st_size if output.exists() else 0
                if size > last_size:
                    last_growth, last_size = monotonic(), size
                elif monotonic() - last_growth >= 600:
                    process.kill()
                    raise RuntimeError("AutoCAD Core Console non scrive dati da 10 minuti. "
                                       "Verifica che l’installazione locale possa aprire il DWG.")
            try:
                process.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                continue
    if process.returncode or not output.is_file() or not output.stat().st_size:
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 2048))
            tail = stream.read()
        encoding = "utf-16-le" if native and b"\x00" in tail else "utf-8"
        reason = tail.decode(encoding, errors="replace").strip()[-500:]
        raise RuntimeError(f"Conversione DWG fallita (codice {process.returncode}). {reason}")
    return output


def _convert_dwg(source, folder, converter, cancelled):
    # LibreDWG can have trouble with spaces or non-ASCII names. Only pass local names.
    shutil.copyfile(source, folder / "input.dwg")
    output = folder / "output.dxf"
    return _run_converter([str(converter), "input.dwg", "-o", output.name], folder, output, cancelled)


def _autocad_console():
    if os.name == "nt" and os.environ.get("ProgramFiles"):
        vendor = Path(os.environ["ProgramFiles"]) / "Autodesk"
        for exe in sorted(vendor.glob("AutoCAD 20[0-9][0-9]/accoreconsole.exe"), reverse=True):
            if exe.is_file():
                return exe
    return None


def _recover_dwg(folder, console, cancelled):
    # DXFOUT can save the working DWG on exit. Give it only the temporary copy.
    script = folder / "export.scr"
    script.write_text("SECURELOAD\n2\nLEGACYCODESEARCH\n0\n_.OPEN\ninput.dwg\n"
                      "_.DXFOUT\nrecovered.dxf\n16\n_.QUIT\n_Yes\n", encoding="ascii")
    # Keep the isolated AutoCAD profile path short; its own subfolders can
    # otherwise exceed the Windows path limit when AutoCAD initializes them.
    with TemporaryDirectory(prefix="ac-") as directory:
        profile = Path(directory)
        args = [str(console), "/s", str(script), "/l", "en-US", "/isolate",
                "FreeCADCommandLine-" + profile.name, str(profile)]
        return _run_converter(args, folder, folder / "recovered.dxf", cancelled, native=True)


def prepare_drawing(source, folder, converter, cancelled=None, progress=None):
    """Do the external conversion without touching the FreeCAD GUI or document."""
    drawing = _convert_dwg(source, folder, converter, cancelled) if converter else source
    drawing = normalize_binary_dxf(drawing, folder)
    probe = probe_acis(drawing, paper_space=True)
    if converter and probe.missing:
        # Layout-only entities need not be imported. FreeCAD asks the user
        # about paper space later; a damaged unused layout may be ignored.
        model = probe_acis(drawing)
        if model.missing:
            reason = f"LibreDWG ha omesso i dati ACIS di {len(model.missing)} entità 3D del modello."
            console = _autocad_console()
            if console is None:
                raise ValueError(f"{reason} Esporta il DWG originale come DXF 2013 o successivo "
                                 "da un CAD che conservi i solidi 3D, quindi apri quel DXF.")
            if progress:
                progress(f"{reason} Nuova conversione con AutoCAD Core Console locale.")
            drawing = _recover_dwg(folder, console, cancelled)
            recovered = probe_acis(drawing)
            if recovered.missing or not model.handles.issubset(recovered.handles):
                raise ValueError(f"{reason} Anche il secondo DXF è incompleto.")
            return drawing, True
    return drawing, bool(probe.handles)


def read_bodies(drawing):
    from .dxf_solids import read_dxf_solids

    prefs = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
    return list(read_dxf_solids(drawing, scale=prefs.GetFloat("dxfScaling", 1.0),
                                paper_space=prefs.GetBool("dxflayout", False)))


def _add_bodies(document, bodies):
    from draftutils import utils

    for shape, label, layer_name in bodies:
        obj = document.addObject("Part::Feature", "DwgGeometry")
        obj.Label = label
        obj.Shape = shape
        if layer_name:
            obj.addProperty("App::PropertyString", "OriginalLayer", "DXF")
            obj.OriginalLayer = layer_name
            for layer in document.getObjectsByLabel(layer_name):
                if utils.get_type(layer) == "Layer":
                    layer.Proxy.addObject(layer, obj)
                    break


def _load_dxf(drawing, document):
    import importDXF

    # In FreeCAD 26.3 insert() discards the result even when the dialog is cancelled.
    # Its common implementation returns the document (or None) and import statistics.
    result = importDXF._import_dxf_file(str(drawing), document.Name)
    if len(result) != 4:
        raise RuntimeError("Il lettore DXF di FreeCAD non è disponibile. Controlla la vista rapporto.")
    return result


def _report(source, stats, elapsed, bodies):
    if stats:
        import importDXF

        if bodies:
            stats = dict(stats)
            unsupported = dict(stats.get("unsupportedFeatures", {}))
            unsupported.pop("Entity type '3DSOLID'", None)
            stats["unsupportedFeatures"] = unsupported
            stats["totalEntitiesCreated"] = stats.get("totalEntitiesCreated", 0) + len(bodies)
        importDXF.DxfImportReporter(str(source), stats, elapsed).report_to_console()
    if bodies:
        App.Console.PrintMessage(f"{source.name} · corpi 3D importati: {len(bodies)}\n")


def _insert_objects(staged, destination):
    """Keep FreeCAD's internal DXF post-processing transactions out of the destination."""
    from draftutils import utils

    objects = list(staged.Objects)
    container = next((o for o in destination.Objects if utils.get_type(o) == "LayerContainer"), None)
    incoming = next((o for o in objects if utils.get_type(o) == "LayerContainer"), None)
    merge_layers = container is not None and incoming is not None
    before = {obj.Name for obj in destination.Objects}
    if merge_layers:
        objects.remove(incoming)
        old_layers = list(container.Group)
    App.setActiveDocument(destination.Name)
    own_transaction = not destination.HasPendingTransaction and not destination.getBookedTransactionID()
    if own_transaction:
        destination.openTransaction("Importa DWG/DXF")
    try:
        if objects:
            copied = destination.copyObject(objects)
            if merge_layers:
                by_name = {old.Name: new for old, new in zip(objects, copied)}
                container.Group = old_layers + [by_name[layer.Name] for layer in incoming.Group]
        destination.recompute()
        if own_transaction:
            destination.commitTransaction()
    except Exception:
        if own_transaction:
            destination.abortTransaction()
        if merge_layers:
            container.Group = old_layers
        for name in reversed([o.Name for o in destination.Objects if o.Name not in before]):
            destination.removeObject(name)
        raise


def finish_drawing(source, drawing, has_bodies, docname=None):
    """Apply the confirmed DXF options to both the native entities and the ACIS bodies."""
    previous = App.ActiveDocument.Name if App.ActiveDocument else None
    destination = App.listDocuments().get(docname)
    document = App.newDocument("DwgImport" if destination else docname or source.stem)
    completed = False
    try:
        imported, stats, started, ended = _load_dxf(drawing, document)
        if imported is None:
            return None, 0
        bodies = read_bodies(drawing) if has_bodies else []
        if bodies:
            _add_bodies(document, bodies)
            document.recompute()
        if destination is not None:
            _insert_objects(document, destination)
        else:
            document.Label = source.stem
        completed = True
    finally:
        if destination is not None or not completed:
            App.closeDocument(document.Name)
        if not completed:
            if previous in App.listDocuments():
                App.setActiveDocument(previous)

    if destination is not None:
        App.setActiveDocument(destination.Name)
        document = destination
    elif App.GuiUp:
        import FreeCADGui as Gui

        view = Gui.getDocument(document.Name).activeView()
        if bodies:
            view.viewAxonometric()
        else:
            view.viewTop()
        view.fitAll()
    _report(source, stats, ended - started, bodies)
    return document, len(bodies)


def _read(filename, docname=None):
    source, converter = source_and_converter(filename)
    with TemporaryDirectory(prefix="freecad-drawing-") as directory:
        folder = Path(directory)
        drawing, has_bodies = prepare_drawing(source, folder, converter,
                                             progress=lambda text: App.Console.PrintMessage(text + "\n"))
        document, _ = finish_drawing(source, drawing, has_bodies, docname)
    return document


def open(filename):
    return _read(filename)


def insert(filename, docname):
    return _read(filename, docname)
