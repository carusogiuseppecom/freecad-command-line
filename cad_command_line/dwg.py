from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from PySide import QtCore

from . import dwg_reader


class PrepareDrawing(QtCore.QThread):
    """Keep external conversion and scanning off the GUI thread."""

    progress = QtCore.Signal(str)

    def __init__(self, source, converter, folder, parent):
        super().__init__(parent)
        self.source = source
        self.converter = converter
        self.folder = folder
        self.cancelled = Event()
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = dwg_reader.prepare_drawing(self.source, self.folder, self.converter,
                                                     self.cancelled, self.progress.emit)
        except Exception as error:
            self.error = error


class DwgImport(QtCore.QObject):
    message = QtCore.Signal(str)
    opened = QtCore.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.worker = None
        self.temporary = None
        self.keep_grid = False
        QtCore.QCoreApplication.instance().aboutToQuit.connect(self.shutdown)

    @property
    def busy(self):
        return self.worker is not None

    def open(self, filename):
        if self.busy:
            return
        try:
            source, converter = dwg_reader.source_and_converter(filename)
            self.temporary = TemporaryDirectory(prefix="freecad-drawing-")
        except (OSError, ValueError, RuntimeError) as error:
            self.message.emit(f"Impossibile aprire il disegno. {error}")
            return

        from .grid import grid_control

        _, grid = grid_control.active_grid()
        self.keep_grid = bool(grid and grid.Visible)
        self.worker = PrepareDrawing(source, converter, Path(self.temporary.name), self)
        self.worker.progress.connect(self.message)
        self.worker.finished.connect(self.finished)
        self.message.emit(f"Apertura in corso · {source.name}")
        self.worker.start()

    def cancel(self):
        if self.worker:
            self.worker.cancelled.set()

    def shutdown(self):
        if self.worker:
            self.cancel()
            self.worker.wait()

    def finished(self):
        worker = self.worker
        try:
            if worker.cancelled.is_set() or isinstance(worker.error, InterruptedError):
                self.message.emit("Importazione annullata.")
                return
            if worker.error is not None:
                raise worker.error
            drawing, has_bodies = worker.result
            document, count = dwg_reader.finish_drawing(worker.source, drawing, has_bodies)
            if document is None:
                self.message.emit("Importazione annullata.")
                return
            message = f"{worker.source.name} aperto in FreeCAD."
            if count:
                message += f" Corpi 3D importati: {count}."
            elif not document.Objects:
                message += " Il disegno non contiene entità importabili."
            self.message.emit(message)
            self.opened.emit()
        except Exception as error:
            self.message.emit(f"Impossibile aprire il disegno. {error}")
        finally:
            worker.deleteLater()
            self.worker = None
            self.temporary.cleanup()
            self.temporary = None
