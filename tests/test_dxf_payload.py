import struct
import tempfile
import unittest
from pathlib import Path

from cad_command_line.dxf_payload import normalize_binary_dxf, read_model
from cad_command_line.dxf_probe import AcisProbe, contains_acis, probe_acis


def section(name, groups):
    return [(0, "SECTION"), (2, name), *groups, (0, "ENDSEC")]


class DxfPayloadTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def ascii_dxf(self, *sections):
        path = self.folder / "example.dxf"
        lines = [f"{c}\n{v}\n" for groups in sections for c, v in groups]
        path.write_text("".join(lines) + "0\nEOF\n", encoding="utf-8")
        return path

    def test_scopes_and_sat_continuation_across_escape(self):
        block = section("BLOCKS", [
            (0, "BLOCK"), (2, "Inner"), (10, 4), (0, "3DSOLID"), (5, "a"),
            (8, "pareti"), (1, "^"), (3, " "), (1, "Pl"), (0, "ENDBLK"),
            (0, "BLOCK"), (2, "Outer"), (0, "INSERT"), (2, "INNER"), (0, "ENDBLK"),
        ])
        paper_only = section("ENTITIES", [(0, "INSERT"), (2, "Outer"), (67, 1)])
        path = self.ascii_dxf(block, paper_only)
        self.assertFalse(contains_acis(path))
        self.assertTrue(contains_acis(path, paper_space=True))
        self.assertEqual(probe_acis(path), AcisProbe(set(), set()))
        self.assertEqual(probe_acis(path, paper_space=True), AcisProbe({"A"}, set()))
        path = self.ascii_dxf(block, section("ENTITIES", [(0, "INSERT"), (2, "outer")]))
        self.assertTrue(contains_acis(path))
        model = read_model(path)
        inner = model.blocks["INNER"]
        self.assertEqual(inner.base, (4, 0, 0))
        entity, = inner.entities
        self.assertEqual(entity.layer, "pareti")
        self.assertEqual(model.payload(entity), "A\nO3")

    def test_missing_and_truncated_bodies_are_explicit(self):
        entities = section("ENTITIES", [(0, "3DSOLID"), (5, "1F")])
        path = self.ascii_dxf(entities)
        model = read_model(path)
        with self.assertRaisesRegex(ValueError, "1F"):
            model.payload(model.entities[0])
        record = section("ACDSDATA", [(0, "ACDSRECORD"), (2, "AcDbDs::ID"), (320, "1F"),
                                      (2, "ASM_Data"), (94, 2), (310, "FA")])
        with self.assertRaisesRegex(ValueError, "1F"):
            read_model(self.ascii_dxf(entities, record))
        self.assertEqual(probe_acis(path), AcisProbe({"1F"}, {"1F"}))

    def test_long_sat_records_from_autocad_and_from_other_writers(self):
        # Encoded '^ ' is one capital A, even across a 255-byte boundary.
        first = "n" * 254 + "^"
        middle = " " + "m" * 254
        last = "l|"
        prefix_chunks = [(3, first), (3, middle), (1, last)]
        suffix_chunks = [(1, first), (3, middle), (3, last)]
        expected = "1" * 254 + "A" + "2" * 254 + "3#"
        for groups in (prefix_chunks, suffix_chunks):
            with self.subTest(groups=groups[0][0]):
                entity = [(0, "3DSOLID"), (5, "a"), (1, "n|"), *groups, (1, "m|")]
                model = read_model(self.ascii_dxf(section("ENTITIES", entity)))
                self.assertEqual(model.payload(model.entities[0]), "1#\n" + expected + "\n2#")

    def test_ambiguous_full_length_sat_chunks_do_not_guess(self):
        entity = [(0, "3DSOLID"), (5, "a"), (1, "n" * 255), (3, "m" * 255), (1, "l|")]
        with self.assertRaisesRegex(ValueError, "ambiguo"):
            read_model(self.ascii_dxf(section("ENTITIES", entity)))

    def test_probe_matches_payloads_to_placed_entities_and_ignores_previews(self):
        definitions = section("BLOCKS", [
            (0, "BLOCK"), (2, "Used"), (0, "3DSOLID"), (5, "a"), (0, "ENDBLK"),
            (0, "BLOCK"), (2, "Unused"), (0, "BODY"), (5, "c"), (0, "ENDBLK"),
        ])
        entities = section("ENTITIES", [
            (0, "INSERT"), (2, "Used"), (0, "INSERT"), (2, "used"),
            (0, "3DSOLID"), (5, "b"), (310, "F00D"),
            (0, "3DSOLID"), (5, "d"), (1, ""), (3, "abc"),
            (0, "3DSOLID"), (5, "e"), (3, "abc"),
        ])
        attachments = section("ACDSDATA", [
            (0, "ACDSRECORD"), (2, "AcDbDs::ID"), (320, "A"),
            (2, "ASM_Data"), (94, 2), (310, "AA"), (310, "BB"),
            (0, "ACDSRECORD"), (2, "AcDbDs::ID"), (320, "B"),
            (2, "Preview_Bitmap"), (310, "AB"),
        ])
        path = self.ascii_dxf(definitions, entities, attachments)
        self.assertEqual(probe_acis(path), AcisProbe({"A", "B", "D", "E"}, {"B", "E"}))
        available = set()
        model = read_model(path, load_payloads=False, payload_handles=available)
        self.assertEqual(model.payloads, {})
        self.assertEqual(available, {"A", "D"})

    def test_binary_dxf_preserves_solids_units_and_2d_groups(self):
        header = section("HEADER", [(9, "$ACADVER"), (1, "AC1032"), (9, "$INSUNITS"), (70, 4)])
        entities = section("ENTITIES", [
            (0, "CIRCLE"), (40, 4.5), (0, "3DSOLID"), (5, "f1"), (8, "cilindrò"),
        ])
        sab = b"ASM BinaryFile4\r\n\x00"
        acds = section("ACDSDATA", [(0, "ACDSRECORD"), (2, "AcDbDs::ID"), (320, "F1"),
                                    (2, "ASM_Data"), (94, len(sab)), (310, sab)])
        path = self.folder / "binary.dxf"
        encoded = bytearray(b"AutoCAD Binary DXF\r\n\x1a\0")
        for code, value in [*header, *entities, *acds, (0, "EOF")]:
            encoded.extend(struct.pack("<H", code))
            if code == 310:
                encoded.extend(bytes([len(value)]) + value)
            elif code in (40, 70, 94):
                fmt = {40: "<d", 70: "<h", 94: "<i"}[code]
                encoded.extend(struct.pack(fmt, value))
            else:
                encoded.extend(value.encode("utf-8") + b"\0")
        path.write_bytes(encoded)
        normalized = normalize_binary_dxf(path, self.folder)
        self.assertIn(b"CIRCLE\n 40\n4.5\n", normalized.read_bytes())
        self.assertEqual(normalized, normalize_binary_dxf(normalized, self.folder))
        for version in (path, normalized):
            self.assertTrue(contains_acis(version))
            self.assertEqual(probe_acis(version), AcisProbe({"F1"}, set()))
            model = read_model(version)
            self.assertEqual(model.units, 4)
            entity, = model.entities
            self.assertEqual((entity.handle, entity.layer), ("F1", "cilindrò"))
            self.assertEqual(model.payload(entity), sab)
