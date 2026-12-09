"""Signed height input for a parametric extrusion of one or more regions."""

import Part

from .drawing import TOLERANCE, number
from .solids import extrude_regions, extrusion_geometry


class ExtrusionPoints:
    command = "EXTRUDE"
    project_to_xy = False
    prompt = "EXTRUDE · Muovi il mouse e clicca, oppure digita l’altezza in mm e premi Invio"

    def __init__(self, document, sources, picked_point=None):
        self.document = document
        self.sources = [(source.Name, source) for source in sources]
        geometry = extrusion_geometry(document, sources)
        self.profiles = [(face, normal) for _, faces, normal, _ in geometry for face in faces]
        first_faces, self.normal = geometry[0][1:3]
        self.last_point = first_faces[0].CenterOfMass
        if picked_point is not None:
            vertex = Part.Vertex(picked_point)
            if any(face.distToShape(vertex)[0] <= TOLERANCE for face in first_faces):
                self.last_point = picked_point
        self.result = None
        self.solids = []

    @staticmethod
    def parse_height(text):
        return number(text.strip().replace(",", "."))

    def height_at(self, point):
        return (point - self.last_point).dot(self.normal)

    def accept_point(self, point):
        return self.finish(self.height_at(point))

    def feed(self, text):
        return self.finish(self.parse_height(text)) if text.strip() else False

    def finish(self, height):
        sources = []
        for name, original in self.sources:
            source = self.document.getObject(name)
            if source is None or source != original:
                raise ValueError("Una regione è stata rimossa. Premi Esc e ripeti EXTRUDE.")
            sources.append(source)
        self.solids = extrude_regions(self.document, sources, height)
        self.result = f"EXTRUDE · Solidi creati: {len(self.solids)} · Altezza {height:.7g} mm"
        return True
