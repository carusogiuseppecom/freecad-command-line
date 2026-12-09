"""Regression for Draft changing a line's first endpoint during MOVE undo."""

import unittest

import Draft
import FreeCAD as App

from cad_command_line.editing import move


class DraftLineMoveTest(unittest.TestCase):
    def test_two_lifts_then_undo_and_redo(self):
        doc = App.newDocument("TestDraftLineMove")
        self.addCleanup(App.closeDocument, doc.Name)
        doc.UndoMode = 1
        a = App.Vector(10, 25, 40)
        b = App.Vector(50, 5, 40)
        c = App.Vector(60, 35, 40)
        endpoints = [(a, b), (b, c), (c, (a + b) * 0.5)]
        lines = [Draft.make_line(p, q) for p, q in endpoints]
        doc.recompute()
        doc.clearUndos()

        def verify(height):
            doc.recompute()
            delta = App.Vector(0, 0, height)
            for line, (p, q) in zip(lines, endpoints):
                want = (p + delta, q + delta)
                for actual, expected in zip(line.Shape.Vertexes, want):
                    self.assertLess((actual.Point - expected).Length, 1e-7)
                for actual, expected in zip((line.Start, line.End), want):
                    self.assertLess((actual - expected).Length, 1e-7)
                self.assertAlmostEqual(line.Shape.Length, (q - p).Length)

        move(doc, lines, App.Vector(0, 0, 12.5))
        move(doc, lines, App.Vector(0, 0, 7.25))
        verify(19.75)
        self.assertEqual(doc.UndoCount, 2)
        doc.undo()
        verify(12.5)
        doc.redo()
        verify(19.75)
        doc.undo()
        doc.undo()
        verify(0)
