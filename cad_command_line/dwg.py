from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import FreeCAD as App
from PySide import QtCore


BUNDLED_CONVERTER = Path(__file__).resolve().parents[1] / "vendor" / "libredwg" / "dwg2dxf.exe"


def find_converter():
    import importDWG

    configured = importDWG.get_libredwg_converter("dwg2dxf")
    if configured:
        return Path(configured)
    if BUNDLED_CONVERTER.is_file():
        return BUNDLED_CONVERTER
    raise ValueError("Convertitore assente. Ripristina la cartella vendor/libredwg dell'add-on "
                     "o configura dwg2dxf nelle preferenze DWG di FreeCAD.")


class DwgImport(QtCore.QObject):
    message = QtCore.Signal(str)
    opened = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.source = None
        self.temporary = None
        self.cancelled = False
        self.keep_grid = False
        self.process = QtCore.QProcess(self)
        self.process.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.MergedChannels)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)

    @property
    def busy(self):
        return self.temporary is not None

    def open(self, filename):
        if self.busy:
            return
        try:
            source = Path(filename).expanduser().resolve(strict=True)
            if source.suffix.lower() != ".dwg" or not source.is_file():
                raise ValueError("Seleziona un file con estensione .dwg.")
            converter = find_converter()
            self.temporary = TemporaryDirectory(prefix="freecad-dwg-")
            folder = Path(self.temporary.name)
            working_copy = folder / "input.dwg"
            shutil.copyfile(source, working_copy)
        except (OSError, ValueError, RuntimeError) as error:
            self.cleanup()
            self.message.emit(f"Impossibile aprire il DWG. {error}")
            return

        self.source = source
        self.cancelled = False
        from .grid import grid_control

        _, grid = grid_control.active_grid()
        self.keep_grid = bool(grid and grid.Visible)
        self.process.setWorkingDirectory(str(folder))
        self.message.emit(f"Conversione DWG in corso · {source.name}")
        self.process.start(str(converter), [working_copy.name, "-o", "output.dxf"])

    def cancel(self):
        if self.process.state() != QtCore.QProcess.ProcessState.NotRunning:
            self.cancelled = True
            self.process.kill()

    def process_error(self, error):
        if error == QtCore.QProcess.ProcessError.FailedToStart and self.busy:
            self.message.emit(f"Impossibile avviare LibreDWG. {self.process.errorString()}")
            self.cleanup()

    def finished(self, exit_code, exit_status):
        if not self.busy:
            return
        diagnostics = bytes(self.process.readAllStandardOutput()).decode(errors="replace").strip()
        output = Path(self.temporary.name) / "output.dxf"
        try:
            if self.cancelled:
                self.message.emit("Conversione annullata.")
                return
            if (exit_status != QtCore.QProcess.ExitStatus.NormalExit or exit_code != 0
                    or not output.is_file() or output.stat().st_size == 0):
                if diagnostics:
                    App.Console.PrintWarning(diagnostics + "\n")
                raise RuntimeError(f"LibreDWG non ha prodotto un DXF utilizzabile (codice {exit_code}).")

            import importDXF

            document = importDXF.open(str(output))
            if document is None:
                raise RuntimeError("FreeCAD non ha aperto il DXF. Controlla la Vista rapporto se non hai annullato l'importazione.")
            document.Label = self.source.stem
            if not document.Objects:
                self.message.emit(f"{self.source.name} aperto. Il DXF non contiene entità importabili.")
            else:
                self.message.emit(f"{self.source.name} aperto in FreeCAD.")
            self.opened.emit()
        except (OSError, RuntimeError, ValueError) as error:
            self.message.emit(f"Impossibile aprire il DWG. {error}")
        finally:
            self.cleanup()

    def cleanup(self):
        temporary, self.temporary = self.temporary, None
        self.source = None
        if temporary is not None:
            temporary.cleanup()
