"""Transient outlines of the changed boundary during a face edit."""

import FreeCAD as App
import Part
from PySide import QtCore

from .drawing import TOLERANCE
from .presspull_input import OutlinePreview
from .reference_edge import world_shape


def _edge_key(edge):
    # Boolean operations can rebuild unchanged edges with new OCC identities.
    # Compare world samples in both directions for display purposes only.
    start, end = edge.ParameterRange
    points = tuple(tuple(round(v, 6) for v in edge.valueAt(start + (end - start) * t))
                   for t in (0, 0.25, 0.5, 0.75, 1))
    return round(edge.Length, 6), min(points, points[::-1])


class FaceMovePreview:
    def __init__(self, pointer, target):
        self.pointer = pointer
        self.target = target
        self.original = {_edge_key(edge) for edge in world_shape(target.source).Edges
                         if not edge.Degenerated}
        self.overlay = None
        self.delta = None
        self.error = False
        self.timer = QtCore.QTimer(pointer.panel)
        self.timer.setSingleShot(True)
        self.timer.setInterval(65)
        self.timer.timeout.connect(self.draw)

    def clear(self):
        if self.overlay is not None:
            self.overlay.close()
            self.overlay = None

    def update(self, delta):
        if self.delta is not None and (delta - self.delta).Length < TOLERANCE:
            return
        self.delta = App.Vector(delta)
        if delta.Length < TOLERANCE:
            self.timer.stop()
            self.clear()
            if self.error:
                self.pointer.panel.update_prompt()
                self.error = False
        elif not self.timer.isActive():
            self.timer.start()

    def draw(self):
        if not self.pointer.active():
            return
        self.clear()
        try:
            shape = self.target.preview(self.delta)
            edges = [edge for edge in shape.Edges if not edge.Degenerated
                     and _edge_key(edge) not in self.original]
            if edges:
                self.overlay = OutlinePreview(self.pointer, Part.makeCompound(edges), "CadLineMovedFaces")
            if self.error:
                self.pointer.panel.update_prompt()
            self.error = False
        except (ValueError, RuntimeError, Part.OCCError) as error:
            self.error = True
            self.pointer.panel.entry.setPlaceholderText(str(error))

    def close(self):
        self.timer.stop()
        self.timer.deleteLater()
        self.clear()
