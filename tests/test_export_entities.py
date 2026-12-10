import unittest

import FreeCAD as App
import Part

from cad_command_line.export_entities import collect_layers, collect_objects, dxf_entities, iter_shape_parts


V = App.Vector


class LayerProxy:
    Type = "Layer"


class ExportEntitiesTests(unittest.TestCase):
    def setUp(self):
        self.document = App.newDocument("DxfEntityTest")

    def tearDown(self):
        App.closeDocument(self.document.Name)

    def feature(self, name, shape):
        obj = self.document.addObject("Part::Feature", name)
        obj.Shape = shape
        return obj

    def geometry(self, shape):
        obj = self.feature("Geometry", shape)
        item, = collect_objects(self.document, [obj])
        return list(dxf_entities(item))

    def test_container_instances_retain_world_coordinates(self):
        container = self.document.addObject("App::Part", "Assembly")
        container.Placement = App.Placement(V(17, 0, 0), App.Rotation())
        line = self.feature("BaseLine", Part.makeLine(V(4, 0, 0), V(7, 0, 0)))
        line.Visibility = False
        link = self.document.addObject("App::Link", "PlacedLine")
        link.LinkedObject = line
        link.LinkPlacement = App.Placement(V(0, 15, 2), App.Rotation())
        container.addObject(link)
        self.document.recompute()
        item, = collect_objects(self.document)
        self.assertEqual(item.obj, link)
        self.assertEqual(item.shape.Vertexes[0].Point, V(21, 15, 2))
        selected, = collect_objects(self.document, [link, container])
        self.assertEqual(selected.obj, link)
        self.assertEqual(selected.shape.Vertexes[0].Point, item.shape.Vertexes[0].Point)

    def test_off_layer_can_be_switched_on_and_hidden_history_is_excluded(self):
        base = self.document.addObject("Part::Box", "Box")
        tool = self.document.addObject("Part::Cylinder", "Tool")
        final = self.document.addObject("Part::Cut", "Result")
        final.Base, final.Tool = base, tool
        base.Visibility = tool.Visibility = False
        layer = self.document.addObject("App::FeaturePython", "DraftLayer")
        layer.Proxy = LayerProxy()
        layer.Label = "Spento"
        layer.addProperty("App::PropertyLinkListHidden", "Group")
        layer.Group = [final]
        layer.Visibility = final.Visibility = False
        defs = self.document.addObject("App::DocumentObjectGroup", "_BlockDefinitions")
        defs.addObject(self.feature("Definition", Part.makeCircle(1)))
        self.document.recompute()
        item, = collect_objects(self.document)
        self.assertEqual((item.obj, item.layer, item.visible), (final, "Spento", True))
        self.assertFalse(next(layer for layer in collect_layers(self.document, [item])
                              if layer.name == "Spento").visible)
        self.assertEqual([i.obj for i in collect_objects(self.document, iter([base]))], [base])
        layer.Visibility = True
        self.assertFalse(collect_objects(self.document)[0].visible)

    def test_closed_wire_and_circle_in_tilted_planes(self):
        p, q, r = V(6, 8, 2), V(12, 8, 2), V(6, 8, 7)
        kind, tags = self.geometry(Part.makePolygon([p, q, r, p]))[0]
        self.assertEqual(kind, "LWPOLYLINE")
        self.assertEqual((dict(tags)[90], dict(tags)[70]), (3, 1))
        self.assertAlmostEqual(abs(dict(tags)[38]), 8)
        normal = V(0, 1, 0)
        kind, tags = self.geometry(Part.makeCircle(5, p, normal))[0]
        data = dict(tags)
        self.assertEqual(kind, "CIRCLE")
        self.assertEqual((data[10], data[20], data[30]), (-6, 2, 8))
        self.assertEqual((data[210], data[220], data[230]), (0, 1, 0))
        self.assertEqual(data[40], 5)

    def test_analytic_curves_and_compound_parts(self):
        arc = Part.Arc(V(2, 0, 0), V(0, 2, 0), V(-2, 0, 0)).toShape()
        ellipse = Part.Ellipse(V(2, 3, 4), 6, 3).toShape()
        spline = Part.BSplineCurve()
        spline.interpolate([V(0, 0, 0), V(1, 0, 2), V(3, 1, 3), V(5, 2, 0)])
        entities = self.geometry(Part.makeCompound([arc, ellipse, spline.toShape()]))
        self.assertEqual([ent[0] for ent in entities], ["ARC", "ELLIPSE", "SPLINE"])
        self.assertAlmostEqual(dict(entities[0][1])[51], 180)
        self.assertAlmostEqual(dict(entities[1][1])[40], 0.5)
        data = dict(entities[2][1])
        self.assertEqual(data[72], data[73] + data[71] + 1)
        aggregate = Part.makeCompound([Part.makeBox(1, 2, 3), Part.makeCompound([arc, ellipse])])
        self.assertEqual([part.ShapeType for part in iter_shape_parts(aggregate)], ["Solid", "Edge", "Edge"])

    def test_closed_wire_with_reversed_arc_is_one_editable_polyline(self):
        arc = Part.Arc(V(2, 0, 0), V(0, 2, 0), V(-2, 0, 0)).toShape()
        line = Part.makeLine(V(2, 0, 0), V(-2, 0, 0))
        kind, tags = self.geometry(Part.Wire([line, arc]))[0]
        data = dict(tags)
        self.assertEqual((kind, data[90], data[70]), ("LWPOLYLINE", 2, 1))
        # Traverse from -X to +X through +Y. The arc turns clockwise about +Z.
        self.assertAlmostEqual(data[42] * data[230], -1)


if __name__ == "__main__":
    unittest.main()
