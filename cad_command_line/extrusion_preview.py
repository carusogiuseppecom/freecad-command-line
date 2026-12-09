"""Transient filled extrusion geometry driven by one signed height in millimetres."""

import math

import FreeCAD as App
from pivy import coin

from .drawing import TOLERANCE
from .view_styles import _model_root


def _wireframe(paths):
    outline = coin.SoSeparator()
    vertices = [tuple(point) for path in paths for point in path]
    if vertices:
        coords = coin.SoCoordinate3()
        coords.point.setValues(0, len(vertices), vertices)
        lines = coin.SoLineSet()
        lines.numVertices.setValues(0, len(paths), [len(path) for path in paths])
        outline.addChild(coords)
        outline.addChild(lines)
    return outline


def _filled_prism(face, deflection):
    # OCCT triangulates the trimmed faces, including any holes in either cap.
    prism = face.extrude(App.Vector(0, 0, 1))
    vertices, triangles = prism.tessellate(deflection)
    if not triangles:
        raise ValueError("Impossibile creare l’anteprima di questa regione.")
    fill = coin.SoSeparator()
    style = coin.SoDrawStyle()
    style.style = coin.SoDrawStyle.FILLED
    hints = coin.SoShapeHints()
    hints.vertexOrdering = coin.SoShapeHints.COUNTERCLOCKWISE
    hints.shapeType = coin.SoShapeHints.UNKNOWN_SHAPE_TYPE
    material = coin.SoMaterial()
    material.diffuseColor = (0.18, 0.67, 0.90)
    material.emissiveColor = (0.02, 0.09, 0.13)
    material.transparency = 0.55
    coords = coin.SoCoordinate3()
    coords.point.setValues(0, len(vertices), [tuple(point) for point in vertices])
    faces = coin.SoIndexedFaceSet()
    indices = [index for a, b, c in triangles for index in (a, b, c, -1)]
    faces.coordIndex.setValues(0, len(indices), indices)
    for node in (style, hints, material, coords, faces):
        fill.addChild(node)
    return fill


class ExtrusionPreview:
    def __init__(self, view, profiles):
        self.root = coin.SoSeparator()
        self.root.setName("CadLineExtrusionPreview")
        pick = coin.SoPickStyle()
        pick.style = coin.SoPickStyle.UNPICKABLE
        pick.setOverride(True)
        self.root.addChild(pick)
        pen = coin.SoDrawStyle()
        pen.lineWidth = 2
        self.root.addChild(pen)
        color = coin.SoBaseColor()
        color.rgb = (0.25, 0.84, 1.0)
        self.root.addChild(color)
        self.volume = coin.SoSwitch()
        self.volume.whichChild = coin.SO_SWITCH_NONE
        solids = coin.SoSeparator()
        self.volume.addChild(solids)
        self.root.addChild(self.volume)
        self.height = coin.SoScale()
        z_axis = App.Vector(0, 0, 1)
        for world_face, normal in profiles:
            frame = App.Placement(world_face.CenterOfMass, App.Rotation(z_axis, normal))
            face = world_face.copy()
            face.Placement = frame.inverse() * face.Placement
            pose = coin.SoTransform()
            pose.translation.setValue(tuple(frame.Base))
            pose.rotation.setValue(frame.Rotation.Q)
            tolerance = max(0.0001, face.BoundBox.DiagonalLength / 1200)
            paths = [edge.discretize(Deflection=tolerance) for edge in face.Edges if not edge.Degenerated]
            outline = _wireframe(paths)
            base = coin.SoSeparator()
            base.addChild(pose)
            base.addChild(outline)
            self.root.addChild(base)
            body = coin.SoSeparator()
            body.addChild(pose)
            # Share the same scalar transform in each profile's local Z frame.
            body.addChild(self.height)
            body.addChild(_filled_prism(face, tolerance))
            body.addChild(_wireframe([(v.Point, v.Point + z_axis) for v in face.Vertexes]))
            cap = coin.SoTranslation()
            cap.translation = (0, 0, 1)
            body.addChild(cap)
            body.addChild(outline)
            solids.addChild(body)
        self.scene = _model_root(view)
        self.scene.ref()  # The view can close before the command receives the change signal.
        self.scene.insertChild(self.root, 0)

    def update(self, height):
        if self.scene is None:
            return
        # Coin fields are 32-bit floats; the command line accepts Python doubles.
        if not math.isfinite(height) or not TOLERANCE < abs(height) <= 3.402823466e38:
            self.volume.whichChild = coin.SO_SWITCH_NONE
            return
        self.height.scaleFactor.setValue(1, 1, height)
        self.volume.whichChild = 0

    def close(self):
        if self.scene is not None:
            if self.scene.findChild(self.root) >= 0:
                self.scene.removeChild(self.root)
            self.scene.unref()
            self.scene = None
