"""Choice of selectable model elements along a viewport pick ray."""

from collections import Counter
from typing import NamedTuple

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from .selection_modes import _element_type


_SETTINGS = App.ParamGet("User parameter:BaseApp/Preferences/Mod/FreeCADCommandLine")
_KEY = "SelectionCycling"
_KINDS = {"Face": "Faccia", "Edge": "Spigolo", "Vertex": "Vertice"}


def mode():
    return 0 if _SETTINGS.GetInt(_KEY, 2) == 0 else 2


def set_mode(value):
    value = str(value).strip()
    if value not in ("0", "2"):
        raise ValueError("SELECTIONCYCLING accetta 0 (disattivato) o 2 (elenco).")
    _SETTINGS.SetInt(_KEY, int(value))
    return int(value)


class PickCandidate(NamedTuple):
    root: object
    path: str
    owner: object
    hit: dict
    label: str


def candidates(view, document, screen, element_filter=""):
    from .selection_filter import _accessible, selection_owner

    choices = {}
    for hit in view.getObjectsInfo(tuple(screen)) or ():
        if not hit or not hit.get("Object"):
            continue
        root = hit.get("ParentObject") or document.getObject(hit["Object"])
        if root is None or root.Document != document:
            continue
        path = hit.get("SubName") or hit.get("Component", "")
        kind = _element_type(path)
        if element_filter and kind != element_filter:
            continue
        try:
            owner = selection_owner(root, path, whole_bodies=not element_filter)
            if owner.Document != document or not _accessible(owner):
                continue
        except (ValueError, RuntimeError, ReferenceError):
            continue  # The object may disappear on recompute before mouse release.

        if element_filter:
            chain = root.getSubObjectList(path)
            index = chain.index(owner)
            # Distinct Link instances can point to the same FaceN; retain the
            # complete path *inside* the instance. Collapse duplicate ray hits.
            relative = path.split(".", index)[-1]
            key = owner.Name, relative
            component = path.rsplit(".", 1)[-1]
            labels = [str(obj.Label) for obj in chain[index:]]
            label = f"{' / '.join(labels)} · {_KINDS[kind]} {component[len(kind):]}"
        else:
            root, path = owner, ""
            key, label = (owner.Name, ""), owner.Label
        if key not in choices:
            choices[key] = PickCandidate(root, path, owner, hit, label)

    repeated = Counter(choice.label for choice in choices.values())
    result = []
    for key, choice in choices.items():
        if repeated[choice.label] > 1:
            identity = ".".join(part for part in key if part)
            choice = choice._replace(label=f"{choice.label} ({identity})")
        result.append(choice)
    return result


def choose(parent, global_pos, choices, on_pick, on_clear=None):
    """Open a non-blocking menu; only an activated action changes selection."""
    menu = QtWidgets.QMenu(parent)
    menu.setObjectName("CadLineSelectionCycling")
    menu.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
    menu.addSection("Selezione")
    actions = {}
    for choice in choices:
        # Qt interprets '&' as a shortcut mnemonic in QMenu.
        action = menu.addAction(choice.label.replace("&", "&&"))
        actions[action] = choice
    menu.addSeparator()
    clear = menu.addAction("Nessuno")

    def highlight(action):
        choice = actions.get(action)
        if choice is None:
            Gui.Selection.clearPreselection()
            return
        try:
            if choice.root.Document == App.ActiveDocument:
                hit = choice.hit
                Gui.Selection.setPreselection(choice.root, choice.path,
                                              hit.get("x", 0), hit.get("y", 0), hit.get("z", 0))
        except (ReferenceError, RuntimeError):
            Gui.Selection.clearPreselection()

    def activate(action):
        if action in actions:
            on_pick(actions[action])
        elif action == clear and on_clear is not None:
            on_clear()

    menu.hovered.connect(highlight)
    menu.triggered.connect(activate)
    menu.aboutToHide.connect(Gui.Selection.clearPreselection)
    menu.aboutToHide.connect(menu.deleteLater)
    menu.popup(global_pos)
    if actions:
        menu.setActiveAction(next(iter(actions)))
    return menu
