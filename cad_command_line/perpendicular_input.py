"""Transient perpendicular acquisition shared by LINE and unconstrained MOVE."""

import FreeCAD as App
import FreeCADGui as Gui
import Part

from .drawing import TOLERANCE, coordinates
from .perpendicular import Reference
from .reference_edge import edge_at_screen


class PerpendicularInput:
    def __init__(self, pointer, snaps):
        self.pointer = pointer
        self.snaps = snaps
        self.base = pointer.command.last_point
        self.midpoint = None
        self.reference = None
        self.picking = self.locked = self.active = False

    def highlight(self, enabled):
        if self.active != enabled:
            self.active = enabled
            self.pointer.color_guide(enabled)
            self.pointer.panel.update_prompt()

    def sync_base(self):
        base = self.pointer.command.last_point
        if base != self.base:
            self.midpoint = None
            self.reference = None
            self.picking = self.locked = False
            self.highlight(False)
            self.base = base

    def prompt(self):
        name = self.pointer.command.command
        if self.picking:
            return f"{name} · Clicca la linea o lo spigolo di riferimento"
        if self.locked or self.active:
            return f"{name} · Perpendicolare · Indica il verso, poi clicca o digita i mm · P cambia spigolo"
        if self.reference is not None:
            return f"{name} · Punto medio acquisito · Avvicinati alla perpendicolare o prosegui liberamente"
        return self.pointer.command.prompt

    def begin_pick(self):
        self.sync_base()
        if self.base is None:
            raise ValueError("Scegli prima il punto base della perpendicolare.")
        self.picking = True
        self.locked = False
        self.midpoint = None
        self.reference = None
        self.highlight(False)
        self.pointer.show_preview()
        if self.pointer.ghost is not None:
            self.pointer.ghost.update(App.Vector())
        self.pointer.clear_native_marker()
        self.snaps.clear_markers()
        self.pointer.panel.update_prompt()

    def pick(self, screen):
        hit = edge_at_screen(self.pointer.view, self.pointer.command.document, screen)
        if hit is None:
            raise ValueError("Clicca sul bordo di una faccia o su una linea.")
        self.reference = Reference(hit, self.base, self.pointer.view)
        self.picking = False
        self.locked = True
        self.highlight(True)
        self.pointer.command.aim(self.base + self.reference.direction)

    def acquire_midpoint(self, screen):
        hit = self.snaps.midpoint_reference(screen)
        if hit is not None and hit is not self.midpoint:
            self.midpoint = hit
            try:
                self.reference = Reference(hit, self.base, self.pointer.view)
            except (ValueError, RuntimeError, Part.OCCError):
                self.reference = None
            self.pointer.panel.update_prompt()

    def resolve(self, screen, point, snapped):
        self.sync_base()
        if self.base is None or self.picking:
            return point
        if not self.locked:
            modes = set(Gui.Snapper.active_snaps)
            if modes == {"Lock"} or {"Lock", "Midpoint"}.issubset(modes):
                self.acquire_midpoint(screen)
            else:
                self.midpoint = None
                had_reference = self.reference is not None
                self.reference = None
                if had_reference:
                    self.pointer.panel.update_prompt()
            tolerance = 11 if self.active else 8
            self.highlight(self.reference is not None and
                           self.reference.near_guide(self.pointer, screen, self.base, tolerance))
        if not self.active:
            return point
        if snapped is not None:
            projected = self.reference.project(snapped, self.base)
            if (snapped - projected).Length <= TOLERANCE:
                return projected
        return self.reference.point_at(self.pointer, screen, self.base)

    def feed(self, text):
        self.sync_base()
        if text.upper() == "P":
            self.begin_pick()
            return None
        if self.picking:
            if text:
                raise ValueError(self.prompt())
            return None
        if self.active and any(char in text for char in ",<@"):
            target = coordinates(text, self.base, allow_z=True)
            return self.pointer.command.accept_point(self.reference.project(target, self.base))
        return self.pointer.command.feed(text)
