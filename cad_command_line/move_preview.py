"""Transient, unpickable geometry for interactive translation."""

from pivy import coin
import FreeCAD as App

from .editing import get_objects
from .view_styles import _model_root


def parent_placement(obj):
    if hasattr(obj, "getGlobalPlacement"):
        return obj.getGlobalPlacement() * obj.Placement.inverse()
    # App::Link exposes its local LinkPlacement and parent, but has no
    # getGlobalPlacement method in FreeCAD 26.3.
    parent = obj.getParentGeoFeatureGroup()
    return parent.getGlobalPlacement() if parent is not None else App.Placement()


class MovePreview:
    def __init__(self, view, document, names):
        self.scene = _model_root(view)
        self.switch = coin.SoSwitch()
        self.switch.setName("CadLineMovePreview")
        self.switch.whichChild = coin.SO_SWITCH_NONE
        group = coin.SoSeparator()
        pick = coin.SoPickStyle()
        pick.style = coin.SoPickStyle.UNPICKABLE
        pick.setOverride(True)
        material = coin.SoMaterial()
        material.diffuseColor = (0.25, 0.78, 1.0)
        material.emissiveColor = (0.04, 0.14, 0.18)
        material.transparency = 0.45
        material.setOverride(True)
        binding = coin.SoMaterialBinding()
        binding.value = coin.SoMaterialBinding.OVERALL
        binding.setOverride(True)
        self.transform = coin.SoTransform()
        for node in (pick, material, binding, self.transform):
            group.addChild(node)

        selected = set(names)
        for obj in get_objects(document, selected):
            parent = obj.getParentGeoFeatureGroup()
            while parent is not None and parent.Name not in selected:
                parent = parent.getParentGeoFeatureGroup()
            if parent is not None:
                continue  # The selected ancestor already draws this child.
            if not hasattr(obj, "Placement"):
                raise ValueError(f"{obj.Label} non ha una posizione modificabile.")
            # The view provider's graph includes its local placement. Reuse its
            # tessellation and apply only the missing parent transform.
            container = parent_placement(obj)
            transform = coin.SoTransform()
            transform.translation.setValue(tuple(container.Base))
            transform.rotation.setValue(container.Rotation.Q)
            instance = coin.SoSeparator()
            instance.addChild(transform)
            instance.addChild(obj.ViewObject.RootNode)
            group.addChild(instance)
        self.switch.addChild(group)
        self.scene.insertChild(self.switch, 0)

    def update(self, delta):
        if self.scene is None:
            return
        self.transform.translation.setValue(delta.x, delta.y, delta.z)
        self.switch.whichChild = 0 if delta.Length else coin.SO_SWITCH_NONE

    def rotate(self, placement):
        if self.scene is not None:
            self.transform.translation.setValue(tuple(placement.Base))
            self.transform.rotation.setValue(placement.Rotation.Q)
            self.switch.whichChild = 0 if abs(placement.Rotation.Angle) > 1e-10 else coin.SO_SWITCH_NONE

    def close(self):
        if self.scene is not None:
            if self.scene.findChild(self.switch) >= 0:
                self.scene.removeChild(self.switch)
            self.scene = None
            self.switch = None
