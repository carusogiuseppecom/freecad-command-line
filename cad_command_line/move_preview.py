"""Transient, unpickable geometry for interactive translation."""

from pivy import coin

from .editing import get_objects
from .view_styles import _model_root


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
        self.translation = coin.SoTranslation()
        for node in (pick, material, binding, self.translation):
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
            container = obj.getGlobalPlacement() * obj.Placement.inverse()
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
        self.translation.translation.setValue(delta.x, delta.y, delta.z)
        self.switch.whichChild = 0 if delta.Length else coin.SO_SWITCH_NONE

    def close(self):
        if self.scene is not None:
            if self.scene.findChild(self.switch) >= 0:
                self.scene.removeChild(self.switch)
            self.scene = None
            self.switch = None
