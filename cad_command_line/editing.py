"""Selection and point workflows for planar editing and solid modeling."""

from contextlib import contextmanager

import FreeCAD as App
import Part

from . import fillet_radius
from .drawing import TOLERANCE, coordinates, number
from .regions import shape_of
from .solids import subtract_solids


COMMANDS = {
    "UNI": "UNION", "UNION": "UNION",
    "TR": "TRIM", "TRIM": "TRIM",
    "M": "MOVE", "MOVE": "MOVE",
    "MI": "MIRROR", "MIRROR": "MIRROR", "MIRROR3D": "MIRROR3D",
    "F": "FILLET", "FILLET": "FILLET", "FILLET2D": "FILLET2D",
    "FILLETEDGE": "FILLETEDGE", "FILLET3D": "FILLETEDGE",
}
SELECTION_PROMPTS = {
    "UNION": "UNION · Seleziona solidi o regioni complanari con Ctrl, poi Invio",
    "TRIM": "TRIM · Seleziona uno o più contorni di taglio, poi Invio",
    "trim_target": "TRIM · Clicca sul tratto di bordo da eliminare, poi Invio",
    "MOVE": "MOVE · Clicca per afferrare un oggetto, oppure seleziona con Alt+clic o Ctrl+clic e premi Invio",
    "MIRROR": "MIRROR · Seleziona gli oggetti da specchiare e premi Invio",
    "MIRROR3D": "MIRROR3D · Seleziona gli oggetti da specchiare e premi Invio",
    "FILLET": "FILLET · Seleziona due bordi 2D o gli spigoli di un solido con Ctrl, poi Invio",
    "FILLET2D": "FILLET2D · Seleziona due bordi del profilo con Ctrl, poi Invio",
    "FILLETEDGE": "FILLETEDGE · Seleziona gli spigoli di un solido con Ctrl, poi Invio",
}


@contextmanager
def transaction(document, name, *, recompute=True):
    if App.ActiveDocument != document:
        raise ValueError("Il documento attivo è cambiato. Ripeti il comando.")
    document.openTransaction(name)
    try:
        yield
        if recompute:
            document.recompute()
        document.commitTransaction()
    except Exception:
        document.abortTransaction()
        raise


def static_result(document, name, shape, sources):
    if shape.isNull() or not shape.isValid():
        raise ValueError(f"{name} non ha prodotto una forma valida.")
    result = document.addObject("Part::Feature", name)
    result.Shape = shape
    for source in sources:
        source.Visibility = False
    return result


def boolean_shape(source):
    shape = shape_of(source)
    if shape.Solids and shape.isValid():
        return shape
    if not shape.Faces:
        chains = Part.sortEdges(shape.Edges)
        wires = [Part.Wire(chain) for chain in chains]
        if not wires or not all(wire.isClosed() for wire in wires):
            raise ValueError("Seleziona solidi, regioni piane o contorni chiusi.")
        shape = Part.makeFace(wires, "Part::FaceMakerBullseye")
    if not shape.Faces or shape.findPlane() is None or not shape.isValid():
        raise ValueError("Seleziona una regione piana valida.")
    return shape


def boolean_operands(sources):
    shapes = [boolean_shape(obj) for obj in sources]
    solid = bool(shapes[0].Solids)
    if any(bool(shape.Solids) != solid for shape in shapes[1:]):
        raise ValueError("Seleziona solo solidi oppure solo regioni.")
    if not solid and any(not shape.isCoplanar(shapes[0], TOLERANCE) for shape in shapes[1:]):
        raise ValueError("Le regioni devono essere complanari.")
    return shapes


def union(document, sources):
    if len(sources) < 2:
        raise ValueError("Seleziona almeno due oggetti da unire.")
    shapes = boolean_operands(sources)
    container = sources[0].getParentGeoFeatureGroup()
    native = (container is None or container.TypeId == "App::Part") and all(
        obj.getParentGeoFeatureGroup() == container and (obj.Shape.Solids or obj.Shape.Faces)
        for obj in sources
    )
    with transaction(document, "UNION"):
        if native:
            result = document.addObject("Part::MultiFuse", "Union")
            if container is not None:
                container.addObject(result)
            result.Shapes = sources
            result.Refine = True
            document.recompute()
            if result.Shape.isNull() or not result.Shape.isValid():
                raise ValueError("UNION non ha prodotto una forma valida.")
            for source in sources:
                source.Visibility = False
        else:
            shape = shapes[0].fuse(tuple(shapes[1:])).removeSplitter()
            result = static_result(document, "Union", shape, sources)
    return result


def subtract(document, base, tools):
    if not tools or base in tools:
        raise ValueError("Seleziona gli oggetti da sottrarre, distinti dall'oggetto di partenza.")
    shapes = boolean_operands([base, *tools])
    if shapes[0].Solids:
        return subtract_solids(document, base, tools)
    cut = shapes[0].cut(tuple(shapes[1:])).removeSplitter()
    if not cut.Faces or cut.Area < TOLERANCE**2:
        raise ValueError("La sottrazione eliminerebbe l'intera regione.")
    if shapes[0].Area - cut.Area <= TOLERANCE**2:
        raise ValueError("Le regioni selezionate non rimuovono materiale.")
    with transaction(document, "SUBTRACT"):
        return static_result(document, "Subtract", cut, [base, *tools])


def get_objects(document, names):
    objects = [document.getObject(name) for name in names]
    if any(obj is None for obj in objects):
        raise ValueError("Un oggetto selezionato è stato rimosso. Premi Esc e ripeti il comando.")
    return objects


def _placement_drivers(obj):
    properties = ("Placement", "LinkPlacement") if obj.isDerivedFrom("App::Link") else ("Placement",)
    paths = [path.lstrip(".") for path, _ in obj.ExpressionEngine
             if path.lstrip(".").split(".", 1)[0] in properties]
    attachment = "MapMode" in obj.PropertiesList and obj.MapMode != "Deactivated"
    return paths, attachment


def _placement_warning(obj, prop, *, read_only=False):
    # FreeCAD 26.3 stores the moving component at Reference1[0]/Reference2[0].
    # Match the instance, not its shared source. Use only actual assembly joints.
    attached = []
    for joint in obj.InList:
        if (getattr(joint, "Suppressed", False)
                or not any(parent.TypeId == "Assembly::JointGroup" for parent in joint.InList)):
            continue
        if getattr(joint, "ObjectToGround", None) == obj:
            return (f"{obj.Label} è fissato da «{joint.Label}». "
                    "Per muoverlo liberamente, disattiva o rimuovi il fissaggio nell’ambiente Assembly.")
        if not read_only:
            references = [getattr(joint, key, None) for key in ("Reference1", "Reference2")]
            if (any(ref and ref[0] == obj for ref in references)
                    or obj in getattr(joint, "ObjectsToRigidGroup", ())):
                attached.append(str(joint.Label))
    expressions, attachment = _placement_drivers(obj)
    if expressions:
        return (f"La posizione di {obj.Label} dipende da un’espressione su {', '.join(expressions)}. "
                "Per muoverlo liberamente, modifica o rimuovi l’espressione nella scheda Dati.")
    if attachment:
        return (f"La posizione di {obj.Label} è controllata dall’aggancio al supporto ({obj.MapMode}). "
                "Modifica Attachment Offset oppure disattiva Map Mode per muoverlo liberamente.")
    if read_only:
        return f"La proprietà {prop} di {obj.Label} è in sola lettura."
    if attached:
        names = ", ".join(f"«{name}»" for name in attached)
        return (f"Movimento annullato per {obj.Label}. Giunti attivi collegati al componente ({names}). "
                "Per muoverlo liberamente, sospendi o rimuovi i giunti che impediscono il movimento.")
    return f"Il modello ripristina la posizione di {obj.Label}. Controlla la proprietà {prop} nella scheda Dati."


def writable_placement(obj):
    prop = "LinkPlacement" if obj.isDerivedFrom("App::Link") else "Placement"
    if prop not in obj.PropertiesList:
        raise ValueError(f"{obj.Label} non espone una posizione modificabile.")
    for name in dict.fromkeys((prop, "Placement")):
        if name in obj.PropertiesList and "ReadOnly" in obj.getEditorMode(name):
            raise ValueError(_placement_warning(obj, name, read_only=True))
    return prop


def verify_placement(obj, prop, expected):
    actual = getattr(obj, prop)
    if ((actual.Base - expected.Base).Length > TOLERANCE
            or not actual.Rotation.isSame(expected.Rotation, 1e-8)):
        raise ValueError(_placement_warning(obj, prop))


def move(document, sources, delta):
    from .move_preview import parent_placement

    if delta.Length < TOLERANCE:
        raise ValueError("Scegli una destinazione diversa dal punto base.")
    independent = []
    controlled = []
    for obj in sources:
        parent = obj.getParentGeoFeatureGroup()
        in_assembly = False
        while parent is not None and parent not in sources:
            if parent.isDerivedFrom("Assembly::AssemblyObject"):
                in_assembly = True
            parent = parent.getParentGeoFeatureGroup()
        if parent is not None:
            continue
        prop = writable_placement(obj)
        previous = App.Placement(obj.Placement)
        local_delta = parent_placement(obj).Rotation.inverted().multVec(delta)
        updated = App.Placement(previous)
        updated.Base = previous.Base + local_delta
        expressions, attachment = _placement_drivers(obj)
        guarded = (in_assembly and prop == "LinkPlacement") or expressions or attachment
        target = controlled if guarded else independent
        target.append((obj, previous, updated))
    translations = controlled + independent
    if not translations:
        raise ValueError("Seleziona almeno un oggetto da spostare.")

    # Draft recomputes Start/End from Placement. Recording those derived
    # writes in the same undo step can restore one endpoint in the wrong frame.
    with transaction(document, "MOVE", recompute=False):
        # Solve while the transaction is open: constraints may also move
        # unselected links. Aborting must restore the whole mechanism.
        for obj, _, updated in controlled:
            obj.Placement = updated
        if controlled:
            document.recompute()
            for obj, _, updated in controlled:
                verify_placement(obj, "Placement", updated)
        for obj, _, updated in independent:
            obj.Placement = updated
    if not independent:
        return
    try:
        document.recompute()
    except Exception:
        if document.UndoMode and document.UndoNames[:1] == ["MOVE"]:
            document.undo()
        else:
            for obj, previous, _ in translations:
                obj.Placement = previous
        document.recompute()
        raise


def mirror(document, sources, origin, normal):
    if normal.Length < TOLERANCE:
        raise ValueError("I punti devono definire un piano speculare.")
    mirrored = []
    visibility = [source.Visibility for source in sources]
    with transaction(document, "MIRROR"):
        for source in sources:
            shape = shape_of(source)
            container = source.getParentGeoFeatureGroup()
            if container is None or container.TypeId == "App::Part":
                result = document.addObject("Part::Mirroring", "Mirror")
                inverse = App.Placement()
                if container is not None:
                    container.addObject(result)
                    inverse = container.getGlobalPlacement().inverse()
                result.Source = source
                result.Base = inverse.multVec(origin)
                result.Normal = inverse.Rotation.multVec(normal)
            else:
                result = static_result(document, "Mirror", shape.mirror(origin, normal), [])
            mirrored.append(result)
        document.recompute()
        if any(obj.Shape.isNull() or not obj.Shape.isValid() for obj in mirrored):
            raise ValueError("La specchiatura non ha prodotto una geometria valida.")
        for source, visible in zip(sources, visibility):
            source.Visibility = visible
    return mirrored


def selected_edges(selection):
    """Keep document references, global edge indices and the cursor hit if available."""
    picked = []
    for item in selection:
        obj = item.Object
        shape = shape_of(obj)
        if shape.Solids:
            raise ValueError("Seleziona i bordi di un profilo piano.")
        names = item.SubElementNames or (["Edge1"] if len(shape.Edges) == 1 else [])
        if not names:
            raise ValueError("Clicca sul singolo bordo nella vista 3D.")
        points = item.PickedPoints
        for i, name in enumerate(names):
            if not name.startswith("Edge") or not name[4:].isdigit():
                raise ValueError("Seleziona solo bordi.")
            index = int(name[4:]) - 1
            if not 0 <= index < len(shape.Edges):
                raise ValueError("Bordo non disponibile.")
            point = points[i] if i < len(points) else None
            picked.append((obj.Name, index, point))
    return picked


def joined_shape(edges, fill=False):
    wires = [Part.Wire(chain) for chain in Part.sortEdges(edges)]
    if fill:
        if any(not wire.isClosed() for wire in wires):
            raise ValueError("Il contorno della regione deve restare chiuso.")
        return Part.makeFace(wires, "Part::FaceMakerBullseye")
    return wires[0] if len(wires) == 1 else Part.makeCompound(wires)


def edge_at(shape, index):
    edges = shape.Edges
    if not 0 <= index < len(edges):
        raise ValueError("Il bordo selezionato è cambiato. Premi Esc e riselezionalo.")
    return edges[index]


def fillet_planar(document, references, radius):
    from draftgeoutils.fillets import fillet
    from draftgeoutils.intersections import findIntersection

    if radius <= TOLERANCE:
        raise ValueError("Il raggio deve essere maggiore di zero.")
    sources = get_objects(document, list(dict.fromkeys(ref[0] for ref in references)))
    shapes = {obj.Name: shape_of(obj) for obj in sources}
    edges = [edge_at(shapes[name], index) for name, index, _ in references]
    if edges[0].isSame(edges[1]):
        raise ValueError("Seleziona due bordi distinti.")
    adjacent = any(a.Point.distanceToPoint(b.Point) < TOLERANCE
                   for a in edges[0].Vertexes for b in edges[1].Vertexes)
    if not adjacent:
        if not all(isinstance(edge.Curve, Part.Line) for edge in edges):
            raise ValueError("Per raccordare archi e segmenti scegli bordi consecutivi.")
        intersections = findIntersection(*edges, True, True)
        if len(intersections) != 1:
            raise ValueError("Le rette devono incontrarsi sullo stesso piano.")
        corner = intersections[0]
        extended = []
        for edge, (_, _, hit) in zip(edges, references):
            ends = [vertex.Point for vertex in edge.Vertexes]
            if hit is not None and (hit - corner).Length > TOLERANCE:
                end = max(ends, key=lambda p: (p - corner).dot(hit - corner))
            else:
                end = max(ends, key=lambda p: (p - corner).Length)
            extended.append(Part.makeLine(corner, end))
        edges = extended
    rounded = fillet(edges, radius)
    if len(rounded) != 3:
        raise ValueError("Raccordo impossibile. Prova un raggio più piccolo.")
    replaced = {(name, index) for name, index, _ in references}
    remaining = [edge for name, shape in shapes.items() for i, edge in enumerate(shape.Edges)
                 if (name, i) not in replaced]
    fill = len(shapes) == 1 and bool(next(iter(shapes.values())).Faces)
    result = joined_shape([*remaining, *rounded], fill)
    with transaction(document, "FILLET 2D"):
        return static_result(document, "Fillet2D", result, sources)


def trim(document, cutter_names, target_ref, pick):
    name, edge_index, _ = target_ref
    source, *cutters = get_objects(document, [name, *cutter_names])
    if source in cutters:
        raise ValueError("Il bordo da accorciare deve appartenere a un oggetto distinto dai contorni di taglio.")
    shape = shape_of(source)
    edge = edge_at(shape, edge_index)
    cuts = []
    for obj in cutters:
        for boundary in shape_of(obj).Edges:
            for v in edge.section(boundary).Vertexes:
                if all((v.Point - prev).Length > TOLERANCE for prev in cuts):
                    cuts.append(v.Point)
    if any((pick - point).Length <= TOLERANCE for point in cuts):
        raise ValueError("Scegli un punto interno al tratto da eliminare.")
    first, last = edge.ParameterRange
    params = sorted(edge.Curve.parameter(point) for point in cuts)
    # A periodic curve may return a parameter on the other side of its seam.
    if edge.Curve.isPeriodic():
        period = edge.Curve.period()
        params = sorted(first + (param - first) % period for param in params)
    if edge.isClosed() and len(params) < 2:
        raise ValueError("Una curva chiusa richiede due intersezioni distinte.")
    inside = [p for p in params if first + 1e-10 < p < last - 1e-10]
    if not inside:
        raise ValueError("Il bordo non interseca i contorni di taglio nel suo interno.")
    # Split in the edge's own coordinates. FreeCAD returns the split wire
    # there, while the cursor and cutter intersections are in world space.
    local_edge = edge.copy(False)
    local_edge.Placement = App.Placement()
    split_wire = local_edge.split(inside)
    split_wire.Placement = edge.Placement * split_wire.Placement
    pieces = split_wire.Edges
    hit = Part.Vertex(pick)
    remove = {min(range(len(pieces)), key=lambda i: hit.distToShape(pieces[i])[0])}
    seam_cut = any(abs(p - first) <= 1e-10 or abs(p - last) <= 1e-10 for p in params)
    if edge.isClosed() and not seam_cut and remove.intersection({0, len(pieces) - 1}):
        remove.update((0, len(pieces) - 1))
    kept = [segment for i, segment in enumerate(pieces) if i not in remove]
    kept += [other for i, other in enumerate(shape.Edges) if i != edge_index]
    if not kept:
        raise ValueError("Nessun tratto residuo.")
    with transaction(document, "TRIM"):
        return static_result(document, "Trim", joined_shape(kept), [source])


class MovePoints:
    command = "MOVE"
    project_to_xy = False

    def __init__(self, document, names=(), base=None, axis=None, *, target=None):
        self.document = document
        self.target = target
        self.names = [target.source.Name] if target is not None else names
        self.last_point = base
        self.axis = axis
        self.direction = axis
        self.result = ""

    @property
    def prompt(self):
        label = f"MOVE {self.target.label}" if self.target is not None else "MOVE"
        if self.axis is not None:
            axis = ("X", "Y", "Z")[max(range(3), key=lambda i: abs(self.axis[i]))]
            return f"{label} · Asse {axis} · Indica il verso, digita la distanza in mm e premi Invio, oppure clicca"
        if self.target is not None:
            if self.last_point is None:
                return "MOVE facce · Scegli una freccia X/Y/Z oppure un punto base"
            return "MOVE facce · Scegli una freccia X/Y/Z o indica la destinazione"
        if self.last_point is None:
            return "MOVE · Scegli il punto base sull’oggetto"
        return "MOVE · Clicca la destinazione o indica il verso e digita i mm · P perpendicolare, F8 Orto"

    def aim(self, point):
        if self.last_point is not None:
            delta = self.displacement(point)
            if delta.Length > TOLERANCE:
                self.direction = delta / delta.Length

    def displacement(self, point):
        delta = point - self.last_point
        return self.axis * delta.dot(self.axis) if self.axis is not None else delta

    def feed(self, text):
        if not text:
            return False
        if self.last_point is not None and not any(c in text for c in "@<"):
            # In free MOVE x,y is an absolute coordinate. On a handle only a distance is needed.
            if self.axis is not None or "," not in text:
                distance = number(text.replace(",", "."))
                if self.direction is None:
                    raise ValueError("Indica il verso con il mouse prima di inserire la distanza.")
                return self.accept_point(self.last_point + self.direction * distance)
        return self.accept_point(coordinates(text, self.last_point, allow_z=True))

    def accept_point(self, point):
        if self.last_point is None:
            self.last_point = point
            return False
        delta = self.displacement(point)
        if self.target is None:
            move(self.document, get_objects(self.document, self.names), delta)
            self.result = f"MOVE · Spostamento di {delta.Length:g} mm"
        else:
            from .face_move import apply_face_move

            apply_face_move(self.document, self.target, delta)
            self.result = self.target.result_message
        import FreeCADGui as Gui
        Gui.Selection.clearSelection()
        return True

    def preview(self, point):
        return (self.last_point, point) if self.last_point is not None else ()


class EdgeMovePoints(MovePoints):
    @property
    def prompt(self):
        if self.axis is not None:
            return super().prompt
        return "MOVE spigolo · Clicca la destinazione o indica il verso e digita i mm · F8 perpendicolare allo spigolo"

    def displacement(self, point):
        from .input_tools import ortho_mode

        delta = super().displacement(point)
        if self.axis is None and ortho_mode.enabled:
            direction = self.target.direction
            delta -= direction * delta.dot(direction)
        return delta


class EditPoints:
    """Use the panel's snapped pointer and coordinate input after selection."""

    def __init__(self, panel, document, command, names=(), references=()):
        self.panel = panel
        self.document = document
        self.command = command
        self.names = names
        self.references = references
        self.project_to_xy = command == "MIRROR"
        self.points = []
        self.result = ""

    @property
    def last_point(self):
        return self.points[-1] if self.points else None

    @property
    def prompt(self):
        if self.command == "FILLET2D":
            return fillet_radius.prompt(self.command)
        prompts = {
            "MIRROR": ("Primo punto dell'asse XY", "Secondo punto dell'asse"),
            "MIRROR3D": ("Piano XY, YZ, ZX o primo di tre punti", "Secondo punto del piano",
                         "Terzo punto del piano"),
            "TRIM": ("Punto interno al tratto da eliminare",),
        }
        return f"{self.command} · {prompts[self.command][len(self.points)]}"

    def feed(self, text):
        if self.command == "FILLET2D":
            radius = fillet_radius.read(text)
            obj = fillet_planar(self.document, self.references, radius)
            fillet_radius.remember(radius)
            return self.finish([obj], f"Raccordo di {radius:g} mm creato")
        if not text:
            return False
        if self.command == "MIRROR3D" and not self.points:
            normals = {"XY": (0, 0, 1), "YZ": (1, 0, 0), "ZX": (0, 1, 0), "XZ": (0, 1, 0)}
            if text.upper() in normals:
                return self.finish_mirror(App.Vector(), App.Vector(*normals[text.upper()]))
        return self.accept_point(coordinates(text, self.last_point, allow_z=not self.project_to_xy))

    def finish(self, objects, message):
        self.panel.select_result(objects)
        self.result = f"{self.command} · {message}"
        return True

    def finish_mirror(self, origin, normal):
        sources = get_objects(self.document, self.names)
        objects = mirror(self.document, sources, origin, normal)
        return self.finish(objects, f"Copie speculari create: {len(objects)}")

    def accept_point(self, point):
        if self.command == "FILLET2D":
            raise ValueError("Digita il raggio in millimetri nella riga di comando.")
        if self.command == "TRIM":
            obj = trim(self.document, self.names, self.references[0], point)
            return self.finish([obj], "Tratto eliminato")
        if not self.points:
            self.points.append(point)
            return False
        first = self.points[0]
        delta = point - first
        if delta.Length < TOLERANCE:
            raise ValueError("I punti devono essere distinti.")
        if self.command == "MIRROR":
            return self.finish_mirror(first, App.Vector(-delta.y, delta.x, 0))
        if len(self.points) == 1:
            self.points.append(point)
            return False
        return self.finish_mirror(first, (self.points[1] - first).cross(delta))

    def preview(self, point):
        return (*self.points, point) if self.points else ()


def start(panel, name, argument=""):
    import FreeCADGui as Gui

    if argument.strip():
        raise ValueError("Premi Invio dopo il nome del comando, poi segui le richieste.")
    panel.require_document()
    mode = COMMANDS[name]
    panel.last_command = mode
    document = App.ActiveDocument
    selection = Gui.Selection.getSelectionEx(document.Name)
    if mode.startswith("FILLET") and selection:
        # A previous operation often leaves its whole result selected.
        if not any(item.SubElementNames for item in selection) and len(selection) == 1:
            if len(shape_of(selection[0].Object).Edges) != 1:
                Gui.Selection.clearSelection()
                selection = []
    panel.start_selection(mode)
    if not selection:
        return
    if mode == "UNION" and len(selection) < 2:
        return
    if mode.startswith("FILLET") and not shape_of(selection[0].Object).Solids:
        if len(selected_edges(selection)) < 2:
            return
    confirm(panel, panel.selection, selection)


def confirm(panel, stage, selection):
    import FreeCADGui as Gui

    mode = stage.mode
    document = stage.document
    objects = list(dict.fromkeys(item.Object for item in selection))
    names = [obj.Name for obj in objects]
    if mode == "UNION":
        obj = union(document, objects)
        panel.select_result([obj])
        panel.stop_input()
        panel.report("UNION · Unione completata.")
        panel.entry.setFocus()
        return
    if mode == "TRIM":
        for obj in objects:
            if not shape_of(obj).Edges:
                raise ValueError("Seleziona un contorno di taglio.")
        panel.stop_input()
        Gui.Selection.clearSelection()
        panel.start_selection("trim_target", names)
        return
    if mode == "trim_target":
        edges = selected_edges(selection)
        if len(edges) != 1:
            raise ValueError("Clicca su un solo bordo da accorciare.")
        name, index, pick = edges[0]
        sources = stage.base_name
        if name in sources:
            raise ValueError("Seleziona un oggetto distinto dai contorni di taglio.")
        command = EditPoints(panel, document, "TRIM", sources, edges)
        target = shape_of(objects[0]).Edges[index]
        if pick is not None and target.distToShape(Part.Vertex(pick))[0] <= TOLERANCE:
            command.accept_point(pick)
            panel.stop_input()
            panel.report(command.result)
            panel.entry.setFocus()
            return
    elif mode == "MOVE":
        filter_mode = panel.selection_filter.currentData()
        if filter_mode == "Face":
            from .face_move import face_targets

            command = MovePoints(document, target=face_targets(document))
        elif filter_mode == "Edge":
            from .face_move import edge_target

            target = edge_target(document)
            command = EdgeMovePoints(document, base=target.center, target=target)
        else:
            from .selection_filter import selected_objects

            moving = selected_objects(document, whole_bodies=True)
            command = MovePoints(document, [obj.Name for obj in moving])
    elif mode.startswith("FILLET"):
        if mode == "FILLETEDGE" or (mode == "FILLET" and shape_of(objects[0]).Solids):
            panel.ask_fillet_radius(document, selection)
            return
        edges = selected_edges(selection)
        if len(edges) != 2:
            raise ValueError("Seleziona due bordi 2D usando Ctrl per aggiungere il secondo.")
        command = EditPoints(panel, document, "FILLET2D", references=edges)
    else:
        command = EditPoints(panel, document, mode, names)
    panel.stop_input()
    panel.start_points(command)
    panel.entry.setFocus()
