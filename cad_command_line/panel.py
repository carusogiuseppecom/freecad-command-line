import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtWidgets
from pivy import coin

from .drawing import ALIASES, Drawing, number
from .dwg import DwgImport
from .measure import MEASURE_PROMPT, OPTIONS, PointMeasure, measure_shapes, quick_measure
from .regions import make_regions, shape_of
from .solids import extrude_regions, extrusion_profiles


SNAP_COMMANDS = [
    "Draft_Snap_Lock", "Draft_Snap_Grid", "Draft_Snap_Endpoint",
    "Draft_Snap_Midpoint", "Draft_Snap_Center", "Draft_Snap_Intersection",
    "Draft_Snap_Perpendicular",
]
_panel = None
BASE_PROMPT = "Comando · L, C, REC, REGION, EXTRUDE, MEA o DWG"
HEIGHT_PROMPT = "EXTRUDE · Altezza in mm (negativa per il verso opposto)"
SELECTION_PROMPTS = {
    "region": "REGION · Seleziona i contorni (Ctrl per aggiungere), poi premi Invio",
    "extrude": "EXTRUDE · Seleziona le regioni (Ctrl per aggiungere), poi premi Invio",
    "radius": "MEA R · Seleziona un cerchio o arco, poi premi Invio",
    "area": "MEA AR · Seleziona facce o contorni chiusi, poi premi Invio",
    "volume": "MEA V · Seleziona i solidi, poi premi Invio",
    "quick": "MEA Q · Passa su un bordo o una faccia. Clic per registrare, Esc per uscire",
}


def prepare_plane():
    import WorkingPlane

    WorkingPlane.get_working_plane().set_to_top()


def toggle_grid():
    Gui.Snapper.setTrackers(update_grid=False)
    grid = Gui.Snapper.grid
    if grid.Visible:
        grid.show_always = False
        grid.show_during_command = False
        grid.off()
    else:
        prepare_plane()
        grid.show_always = True
        grid.set()


class Action:
    def __init__(self, label, icon, callback, *, shortcut="", needs_document=False):
        self.label = label
        self.icon = icon
        self.callback = callback
        self.shortcut = shortcut
        self.needs_document = needs_document

    def GetResources(self):
        return {"MenuText": self.label, "ToolTip": self.label, "Pixmap": self.icon,
                "Accel": self.shortcut, "CmdType": "NoTransaction"}

    def IsActive(self):
        return not self.needs_document or Gui.activeDocument() is not None

    def Activated(self):
        self.callback()


def register_commands():
    import DraftTools  # Registers Draft's grid, snaps and trackers.
    from draftguitools import gui_snaps  # Registers checkable snap commands.

    Gui.addCommand("CadLine_Show", Action("Riga di comando", "Draft_Line", show_panel,
                                          shortcut="Ctrl+Shift+Space"))
    Gui.addCommand("CadLine_OpenDwg", Action("Apri DWG…", "Std_Open", lambda: show_panel().open_dwg()))
    Gui.addCommand("CadLine_Grid", Action("Mostra o nascondi la griglia XY", "Draft_Grid",
                                          toggle_grid, needs_document=True))


def show_panel():
    global _panel
    if _panel is None:
        window = Gui.getMainWindow()
        _panel = CommandPanel(window)
        window.addDockWidget(QtCore.Qt.DockWidgetArea.BottomDockWidgetArea, _panel)
    _panel.show()
    _panel.raise_()
    _panel.entry.setFocus()
    return _panel


def hide_panel():
    if _panel is not None:
        _panel.stop_input()
        _panel.hide()


class PointerInput:
    """FreeCAD viewport events, a transient preview and Draft's native snaps."""

    def __init__(self, panel, point_command, view):
        self.panel = panel
        self.command = point_command
        self.view = view
        self.callbacks = []
        self.scene = view.getSceneGraph()
        self.preview = coin.SoSeparator()
        style = coin.SoDrawStyle()
        style.linePattern.setValue(0xCCCC)
        style.lineWidth.setValue(1.5)
        color = coin.SoBaseColor()
        color.rgb.setValue(0.25, 0.70, 0.95)
        unpickable = coin.SoPickStyle()
        unpickable.style.setValue(coin.SoPickStyle.UNPICKABLE)
        self.vertices = coin.SoCoordinate3()
        self.polyline = coin.SoLineSet()
        self.polyline.numVertices.setValue(0)
        for node in (unpickable, style, color, self.vertices, self.polyline):
            self.preview.addChild(node)
        self.scene.addChild(self.preview)
        try:
            for event, callback in ((coin.SoMouseButtonEvent, self.click),
                                    (coin.SoLocation2Event, self.move),
                                    (coin.SoKeyboardEvent, self.key)):
                event_type = event.getClassTypeId()
                self.callbacks.append((event_type, view.addEventCallbackPivy(event_type, callback)))
        except Exception:
            self.close()
            raise

    def active(self):
        doc = Gui.activeDocument()
        return (self.panel.point_command is self.command and App.ActiveDocument == self.command.document
                and doc is not None and doc.activeView() == self.view)

    def point(self, event):
        screen = tuple(event.getPosition().getValue())
        snapper = Gui.Snapper
        if snapper.isEnabled("Lock"):
            point = snapper.snap(screen, lastpoint=self.command.last_point, noTracker=True)
        else:
            point = snapper.getApparentPoint(*screen)
        if point is not None and self.command.project_to_xy:
            return App.Vector(point.x, point.y, 0)
        return point

    def click(self, callback):
        event = callback.getEvent()
        if (event.getState() != coin.SoButtonEvent.DOWN
                or event.getButton() != coin.SoMouseButtonEvent.BUTTON1 or not self.active()):
            return
        point = self.point(event)
        if point is not None:
            callback.setHandled()
            QtCore.QTimer.singleShot(0, lambda: self.panel.accept_click(self, point))

    def move(self, callback):
        if self.active():
            point = self.point(callback.getEvent())
            if point is not None:
                self.show_preview(self.command.preview(point))

    def key(self, callback):
        event = callback.getEvent()
        if (event.getState() == coin.SoButtonEvent.DOWN
                and event.getKey() == coin.SoKeyboardEvent.ESCAPE and self.active()):
            callback.setHandled()
            QtCore.QTimer.singleShot(0, lambda: self.panel.cancel() if self.active() else None)

    def show_preview(self, points=()):
        if points:
            self.vertices.point.setValues(0, len(points), [(p.x, p.y, p.z) for p in points])
        self.polyline.numVertices.setValue(len(points))

    def close(self):
        for event_type, handle in self.callbacks:
            try:
                self.view.removeEventCallbackPivy(event_type, handle)
            except (ReferenceError, RuntimeError):
                pass  # The associated view may already have closed.
        self.callbacks.clear()
        self.scene.removeChild(self.preview)
        Gui.Snapper.off()


class SelectionInput:
    """Use FreeCAD's normal selection while accepting Enter and Escape in the view."""

    def __init__(self, panel, mode, document, view):
        self.panel = panel
        self.mode = mode
        self.document = document
        self.view = view
        self.callbacks = []
        try:
            self.listen(coin.SoKeyboardEvent, self.key)
            if mode == "quick":
                self.listen(coin.SoLocation2Event, self.move)
                self.listen(coin.SoMouseButtonEvent, self.click)
        except Exception:
            self.close()
            raise

    def listen(self, event_type, callback):
        type_id = event_type.getClassTypeId()
        self.callbacks.append((type_id, self.view.addEventCallbackPivy(type_id, callback)))

    def active(self):
        doc = Gui.activeDocument()
        return (self.panel.selection is self and App.ActiveDocument == self.document
                and doc is not None and doc.activeView() == self.view)

    def key(self, callback):
        event = callback.getEvent()
        if event.getState() != coin.SoButtonEvent.DOWN or not self.active():
            return
        key = event.getKey()
        if key == coin.SoKeyboardEvent.RETURN:
            action = self.panel.confirm_selection
        elif key == coin.SoKeyboardEvent.ESCAPE:
            action = self.panel.cancel
        else:
            return
        callback.setHandled()
        QtCore.QTimer.singleShot(0, lambda: action() if self.active() else None)

    def value_at(self, event):
        hits = self.view.getObjectsInfo(tuple(event.getPosition().getValue())) or ()
        for hit in hits:
            component = hit.get("Component", "")
            if not component.startswith(("Edge", "Face")):
                continue
            obj = self.document.getObject(hit.get("Object", ""))
            if obj is not None:
                try:
                    value = quick_measure(Part.getShape(obj, component, needSubElement=True))
                except (Part.OCCError, RuntimeError):
                    continue
                if value:
                    return value
        return ""

    def move(self, callback):
        if self.active():
            value = self.value_at(callback.getEvent())
            self.panel.entry.setPlaceholderText(value or SELECTION_PROMPTS["quick"])

    def click(self, callback):
        event = callback.getEvent()
        if (event.getState() == coin.SoButtonEvent.DOWN
                and event.getButton() == coin.SoMouseButtonEvent.BUTTON1 and self.active()):
            value = self.value_at(event)
            if value:
                callback.setHandled()
                self.panel.report(value)

    def close(self):
        for event_type, handle in self.callbacks:
            try:
                self.view.removeEventCallbackPivy(event_type, handle)
            except (ReferenceError, RuntimeError):
                pass  # The associated view may already have closed.
        self.callbacks.clear()


class CommandPanel(QtWidgets.QDockWidget):
    def __init__(self, parent):
        super().__init__("Riga di comando", parent)
        self.setObjectName("CadLineCommandPanel")
        self.point_command = None
        self.pointer = None
        self.selection = None
        self.extrusion = None
        self.measure_menu = False
        self.last_command = None
        self.dwg = DwgImport(self)
        self.dwg.message.connect(self.report)
        self.dwg.opened.connect(self.focus_on_drawing)

        contents = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(contents)
        layout.setContentsMargins(8, 4, 8, 6)
        layout.setSpacing(4)
        self.history = QtWidgets.QPlainTextEdit(readOnly=True, maximumBlockCount=80)
        self.history.setAccessibleName("Cronologia comandi")
        self.history.setFixedHeight(self.history.fontMetrics().lineSpacing() * 3 + 12)
        self.entry = QtWidgets.QLineEdit()
        self.entry.setAccessibleName("Riga di comando")
        self.entry.returnPressed.connect(self.submit)
        self.entry.installEventFilter(self)
        layout.addWidget(self.history)
        layout.addWidget(self.entry)
        self.setWidget(contents)
        self.update_prompt()

    def report(self, text):
        self.history.appendPlainText(text)

    def update_prompt(self):
        text = BASE_PROMPT
        if self.point_command:
            text = self.point_command.prompt
        elif self.selection:
            text = SELECTION_PROMPTS[self.selection.mode]
        elif self.extrusion:
            text = HEIGHT_PROMPT
        elif self.measure_menu:
            text = MEASURE_PROMPT
        self.entry.setPlaceholderText(text)

    def submit(self):
        text = self.entry.text().strip()
        self.entry.clear()
        if text:
            self.report(f"> {text}")
        try:
            if self.point_command:
                if App.ActiveDocument != self.point_command.document:
                    self.stop_input()
                    raise ValueError("Il documento attivo è cambiato. Ripeti il comando.")
                self.advance(self.point_command.feed(text))
                return
            if self.selection:
                if text:
                    raise ValueError("Completa la selezione con Invio oppure esci con Esc.")
                self.confirm_selection()
                return
            if self.extrusion:
                self.finish_extrusion(text)
                return
            if self.measure_menu:
                self.start_measure(text or "D")
                return
            command, _, argument = text.partition(" ")
            command = command.upper() or self.last_command
            if command in ALIASES or command in ALIASES.values():
                if argument:
                    raise ValueError("Premi Invio dopo il nome del comando, poi immetti i punti.")
                self.start_drawing(ALIASES.get(command, command))
            elif command in ("DWG", "OPENDWG"):
                self.open_dwg(argument.strip().strip('"'))
            elif command in ("REG", "REGION"):
                if argument:
                    raise ValueError("Premi Invio dopo REGION, poi seleziona i contorni.")
                self.start_selection("region")
                self.last_command = "REGION"
            elif command in ("EXT", "EXTRUDE"):
                if argument:
                    raise ValueError("Premi Invio dopo EXTRUDE, poi inserisci l'altezza quando richiesta.")
                self.start_extrusion()
            elif command in ("MEA", "MEASUREGEOM"):
                self.require_document()
                self.last_command = "MEA"
                if argument.strip():
                    self.start_measure(argument)
                else:
                    self.measure_menu = True
                    self.update_prompt()
                    self.report(MEASURE_PROMPT)
            elif command:
                raise ValueError(f"Comando sconosciuto: {command}. {BASE_PROMPT}")
        except (ValueError, RuntimeError) as error:
            self.report(str(error))

    def start_drawing(self, command):
        if self.dwg.busy:
            raise ValueError("Attendi il completamento dell'apertura DWG.")
        if App.ActiveDocument is None:
            App.newDocument()
            Gui.activeDocument().activeView().viewTop()
        self.start_points(Drawing(command, App.ActiveDocument))
        self.last_command = command

    def start_points(self, point_command):
        prepare_plane()
        self.point_command = point_command
        try:
            self.pointer = PointerInput(self, point_command, Gui.activeDocument().activeView())
        except Exception:
            self.stop_input()
            raise
        self.update_prompt()
        self.report(point_command.prompt)

    def require_document(self):
        if self.dwg.busy:
            raise ValueError("Attendi il completamento dell'apertura DWG.")
        if App.ActiveDocument is None or Gui.activeDocument() is None:
            raise ValueError("Apri o crea prima un disegno.")

    def start_measure(self, option):
        self.require_document()
        mode = OPTIONS.get(" ".join(option.upper().split()))
        if mode is None:
            raise ValueError(MEASURE_PROMPT)
        self.measure_menu = False
        if mode in ("distance", "angle", "polygon"):
            self.start_points(PointMeasure(mode, App.ActiveDocument))
        else:
            self.start_selection(mode)

    def start_selection(self, mode):
        self.require_document()
        self.selection = SelectionInput(self, mode, App.ActiveDocument, Gui.activeDocument().activeView())
        self.update_prompt()
        self.report(SELECTION_PROMPTS[mode])

    def start_extrusion(self):
        self.require_document()
        document = App.ActiveDocument
        sources = [item.Object for item in Gui.Selection.getSelectionEx(document.Name)]
        if sources:
            self.ask_extrusion_height(document, sources)
        else:
            self.start_selection("extrude")
        self.last_command = "EXTRUDE"

    def ask_extrusion_height(self, document, sources):
        extrusion_profiles(document, sources)
        self.stop_input()
        self.extrusion = document, [source.Name for source in sources]
        self.update_prompt()
        self.report(HEIGHT_PROMPT)
        self.entry.setFocus()

    def finish_extrusion(self, text):
        document, names = self.extrusion
        if App.ActiveDocument != document:
            self.stop_input()
            raise ValueError("Il documento attivo è cambiato. Ripeti EXTRUDE.")
        if not text:
            self.report(HEIGHT_PROMPT)
            return
        sources = [document.getObject(name) for name in names]
        if any(source is None for source in sources):
            self.stop_input()
            raise ValueError("Una regione della selezione è stata rimossa. Ripeti EXTRUDE.")
        height = number(text.replace(",", "."))
        solids = extrude_regions(document, sources, height)
        self.select_result(solids)
        self.report(f"EXTRUDE · Solidi creati: {len(solids)} · Altezza {height:.7g} mm")
        self.stop_input()

    @staticmethod
    def select_result(objects):
        Gui.Selection.clearSelection()
        for obj in objects:
            Gui.Selection.addSelection(obj)

    def confirm_selection(self):
        command = self.selection
        if command is None:
            return
        if App.ActiveDocument != command.document:
            self.stop_input()
            self.report("Il documento attivo è cambiato. Ripeti il comando.")
            return
        if command.mode == "quick":
            self.stop_input()
            return
        selection = Gui.Selection.getSelectionEx(command.document.Name)
        if not selection:
            self.report(SELECTION_PROMPTS[command.mode])
            return
        try:
            if command.mode == "region":
                regions = make_regions(command.document, [item.Object for item in selection])
                self.select_result(regions)
                self.report(f"REGION · Regioni create: {len(regions)}")
            elif command.mode == "extrude":
                self.ask_extrusion_height(command.document, [item.Object for item in selection])
                return
            else:
                shapes = []
                for item in selection:
                    shape = shape_of(item.Object)
                    if command.mode == "radius" and item.SubObjects:
                        shapes.extend(item.SubObjects)
                    elif command.mode == "area" and shape.Solids and item.SubObjects:
                        shapes.extend(item.SubObjects)
                    else:
                        shapes.append(shape)
                self.report(measure_shapes(command.mode, shapes))
        except (ValueError, RuntimeError, Part.OCCError) as error:
            self.report(str(error))
            return
        self.stop_input()
        self.entry.setFocus()

    def advance(self, completed):
        if completed:
            if self.point_command.result:
                self.report(self.point_command.result)
            self.stop_input()
        else:
            self.pointer.show_preview()
            self.update_prompt()
            self.report(self.point_command.prompt)

    def accept_click(self, pointer, point):
        if self.pointer is not pointer or not pointer.active():
            return
        suffix = f",{point.z:.6g}" if point.z else ""
        self.report(f"> {point.x:.6g},{point.y:.6g}{suffix}")
        try:
            self.advance(self.point_command.accept_point(point))
        except (ValueError, RuntimeError) as error:
            self.report(str(error))
        self.entry.setFocus()

    def stop_input(self):
        pointer, self.pointer = self.pointer, None
        selection, self.selection = self.selection, None
        self.point_command = None
        self.extrusion = None
        self.measure_menu = False
        if pointer:
            pointer.close()
        if selection:
            selection.close()
        self.update_prompt()

    def cancel(self):
        if self.point_command or self.selection or self.extrusion or self.measure_menu:
            self.stop_input()
            self.report("Comando interrotto.")
        elif self.dwg.busy:
            self.dwg.cancel()
        self.entry.clear()

    def eventFilter(self, watched, event):
        if (watched is self.entry and event.type() == QtCore.QEvent.Type.KeyPress
                and event.key() == QtCore.Qt.Key.Key_Escape):
            self.cancel()
            return True
        return super().eventFilter(watched, event)

    def closeEvent(self, event):
        self.stop_input()
        super().closeEvent(event)

    def open_dwg(self, path=""):
        if self.dwg.busy:
            self.report("Un'apertura DWG è già in corso.")
            return
        self.stop_input()
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Apri DWG", "", "Disegni DWG (*.dwg)")
        if path:
            self.dwg.open(path)

    def focus_on_drawing(self):
        Gui.activeDocument().activeView().viewTop()
        Gui.activeDocument().activeView().fitAll()
        self.entry.setFocus()
