"""Round-trip placed assembly components through the add-on's file commands."""

import math
import time
from pathlib import Path

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

from cad_command_line import dwg_reader, export_cad_bridge
from cad_command_line.dxf_payload import read_model
from cad_command_line.export_entities import collect_objects
from cad_command_line.panel import show_panel


def run(document, check, scratch):
    panel = show_panel()
    folder = Path(scratch)
    links = [obj for obj in document.Objects if obj.TypeId == "App::Link"]
    expected = [s for obj in links for s in obj.Shape.Solids]
    assert len(links) == 13
    assembly_dxf = folder / "assembly.dxf"
    pin_dxf = folder / "pin.dxf"
    fixture = folder / "pin.dwg"
    prefs = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
    prefs.SetBool("dxfShowDialog", False)

    def submit(command):
        panel.entry.setText(command)
        panel.submit()
        return panel.history.toPlainText().splitlines()[-1]

    def export(path, items, solids):
        App.setActiveDocument(document.Name)
        Gui.Selection.clearSelection()
        for obj in items:
            Gui.Selection.addSelection(obj)
        status = submit(f'EXPORTDXF "{path}"')
        assert path.is_file(), status
        model = read_model(path)
        entities = [e.kind for e in model.entities]
        assert model.units == 4 and len(entities) == len(solids) and set(entities) == {"3DSOLID"}, entities
        return f"{len(entities)} x 3DSOLID, mm"

    def reopen(path, solids):
        assert path.exists(), "Input file was not created by the preceding case"
        App.setActiveDocument(document.Name)
        Gui.Selection.clearSelection()
        submit(f'{path.suffix[1:].upper()} "{path}"')
        deadline = time.monotonic() + 180
        while panel.dwg.busy:
            if time.monotonic() > deadline:
                panel.dwg.shutdown()
                raise TimeoutError("Import")
            QtCore.QCoreApplication.processEvents()
            time.sleep(0.02)
        imported = App.ActiveDocument
        assert imported is not None and imported != document, panel.history.toPlainText().splitlines()[-1]
        try:
            actual = [solid for obj in imported.Objects if obj.isDerivedFrom("Part::Feature") and obj.Visibility
                      for solid in obj.Shape.Solids]
            assert len(actual) == len(solids), (len(actual), len(solids))
            worst = 0.0
            errors = []
            for target in solids:
                index = min(range(len(actual)), key=lambda i: (actual[i].CenterOfMass - target.CenterOfMass).Length)
                found = actual.pop(index)
                offset = (found.CenterOfMass - target.CenterOfMass).Length
                if not found.isValid() or offset >= 0.005 or not math.isclose(found.Volume, target.Volume, rel_tol=1e-5):
                    errors.append(f"centre error {offset:.7g} mm, volume {found.Volume:.9g} vs {target.Volume:.9g} mm³")
                worst = max(worst, offset)
            assert not errors, errors
            return f"{len(solids)} valid solids, maximum centre error {worst:.7g} mm"
        finally:
            App.closeDocument(imported.Name)
            App.setActiveDocument(document.Name)

    def selection_coverage():
        names = {obj.Name for obj in links}
        for selected in (None, [document.Assembly], [document.Assembly, document.BasePin]):
            objects = collect_objects(document, selected)
            assert len(objects) == len(names) and {i.obj.Name for i in objects} == names
        return "13 unique positioned instances in all three selection scopes"

    check("DXF scope and duplicate instances", selection_coverage)
    check("EXPORTDXF full assembly", lambda: export(assembly_dxf, [], expected))
    check("DXF full assembly", lambda: reopen(assembly_dxf, expected))
    pin = document.BasePin
    check("EXPORTDXF selected link", lambda: export(pin_dxf, [pin], pin.Shape.Solids))
    check("DXF selected link", lambda: reopen(pin_dxf, pin.Shape.Solids))

    def make_dwg():
        # Generate the DWG fixture from the real, positioned pin with the
        # local STEP translator. Reopening it exercises the actual DWG reader.
        console = dwg_reader._autocad_console()
        if console is None or not console.with_name("AcTranslators.exe").is_file():
            raise RuntimeError("AutoCAD STEP translator unavailable to generate the test DWG")
        step = folder / "pin.stp"
        export_cad_bridge._write_step([(pin.Shape, "Pin")], step)
        translator = console.with_name("AcTranslators.exe")
        export_cad_bridge._run([translator, "-i", step, "-o", fixture], folder, fixture, "AutoCAD", None)
        return f"{fixture.stat().st_size} bytes"

    check("DWG fixture from positioned pin", make_dwg)
    check("DWG selected link", lambda: reopen(fixture, pin.Shape.Solids))
