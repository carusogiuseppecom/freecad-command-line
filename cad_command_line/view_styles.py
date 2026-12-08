"""Document draw styles, with a temporary transparency override in each 3D view."""

import FreeCADGui as Gui
from pivy import coin


STYLES = (
    ("standard", "Standard"),
    ("wireframe", "Wireframe"),
    ("shaded", "Shaded"),
    ("flat_lines", "Shaded con spigoli"),
    ("xray", "X-ray"),
    ("hidden_line", "Linee nascoste"),
    ("no_shading", "Senza ombreggiatura"),
    ("points", "Punti"),
)

_NATIVE = {
    "standard": "Std_DrawStyleAsIs",
    "wireframe": "Std_DrawStyleWireframe",
    "shaded": "Std_DrawStyleShaded",
    "flat_lines": "Std_DrawStyleFlatLines",
    "hidden_line": "Std_DrawStyleHiddenLine",
    "no_shading": "Std_DrawStyleNoShading",
    "points": "Std_DrawStylePoints",
}
_XRAY_NODE = "CadLineXrayMaterial"


def _model_root(view):
    root = view.getSceneGraph()
    for index in range(root.getNumChildren()):
        child = root.getChild(index)
        if child.getTypeId().getName() == "SoFCUnifiedSelection":
            return child
    raise RuntimeError("FreeCAD non espone la scena del modello in questa vista.")


def _xray_index(root):
    for index in range(root.getNumChildren()):
        if root.getChild(index).getName() == _XRAY_NODE:
            return index
    return -1


def _native_actions():
    return {action.objectName(): action for action in Gui.Command.get("Std_DrawStyle").getAction()}


def document_views():
    document = Gui.activeDocument()
    return document.mdiViewsOfType("Gui::View3DInventor") if document is not None else []


def is_xray(view):
    return _xray_index(_model_root(view)) >= 0


def current_style(view):
    """Return the style shown in the active 3D viewport."""
    if is_xray(view):
        return "xray"
    actions = _native_actions()
    return next((key for key, name in _NATIVE.items() if actions[name].isChecked()), "standard")


def clear_xray(view):
    root = _model_root(view)
    index = _xray_index(root)
    if index >= 0:
        root.removeChild(index)
        view.redraw()


def set_style(view, identifier):
    if view != Gui.getMainWindow().getActiveWindow():
        raise ValueError("Attiva prima la vista 3D.")
    views = document_views()
    if identifier != "xray":
        action = _native_actions()[_NATIVE[identifier]]
        for sibling in views:
            clear_xray(sibling)
        action.trigger()
        return
    _native_actions()[_NATIVE["flat_lines"]].trigger()
    for sibling in views:
        _apply_xray(sibling)


def sync_view(view):
    """Include new views in the X-ray style of their document."""
    root = _model_root(view)
    if _xray_index(root) < 0 and any(
        _xray_index(_model_root(sibling)) >= 0 for sibling in document_views() if sibling != view
    ):
        set_style(view, "xray")


def _apply_xray(view):
    root = _model_root(view)
    if _xray_index(root) >= 0:
        return
    material = coin.SoMaterial()
    material.setName(_XRAY_NODE)
    for name in ("ambientColor", "diffuseColor", "specularColor", "emissiveColor", "shininess"):
        getattr(material, name).setIgnored(True)
    material.transparency.setValue(0.72)
    material.setOverride(True)
    # ObjectGroup contains the view providers. The work plane, selection
    # highlights and drawing aids keep their own materials.
    for index in range(root.getNumChildren()):
        if root.getChild(index).getName() == "ObjectGroup":
            root.insertChild(material, index)
            view.redraw()
            return
    raise RuntimeError("FreeCAD non espone il gruppo degli oggetti in questa vista.")
