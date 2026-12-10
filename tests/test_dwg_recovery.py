"""Use a second converter only when model geometry was lost in DWG conversion."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from cad_command_line import dwg_reader


def write_solids(path, payloads, *, layout="Model"):
    pairs = [(0, "SECTION"), (2, "ENTITIES")]
    for handle, sat in payloads.items():
        pairs += [(0, "3DSOLID"), (5, handle), (410, layout)]
        if sat:
            pairs.append((1, "Pl"))
    pairs += [(0, "ENDSEC"), (0, "EOF")]
    path.write_text("".join(f"{code}\n{value}\n" for code, value in pairs), encoding="ascii")
    return path


class DwgRecoveryTest(unittest.TestCase):
    def setUp(self):
        staging = TemporaryDirectory()
        self.addCleanup(staging.cleanup)
        self.folder = Path(staging.name)
        self.source = self.folder / "model.dwg"
        self.first = self.folder / "output.dxf"
        self.second = self.folder / "recovered.dxf"
        self.enterContext(patch.object(dwg_reader, "_convert_dwg", return_value=self.first))
        self.console = self.enterContext(patch.object(dwg_reader, "_autocad_console", return_value="console"))
        self.retry = self.enterContext(patch.object(dwg_reader, "_recover_dwg", return_value=self.second))

    def test_native_fallback_recovers_all_handles(self):
        write_solids(self.first, {"A1": True, "A2": False})
        write_solids(self.second, {"A1": True, "A2": True})
        progress = Mock()
        self.assertEqual(dwg_reader.prepare_drawing(self.source, self.folder, "converter", progress=progress),
                         (self.second, True))
        progress.assert_called_once()
        self.retry.assert_called_once()
        write_solids(self.second, {"A2": True})
        with self.assertRaisesRegex(ValueError, "incompleto"):
            dwg_reader.prepare_drawing(self.source, self.folder, "converter")

    def test_no_retry_for_complete_geometry_dxf_or_unused_paper_space(self):
        write_solids(self.first, {"A1": True})
        self.assertEqual(dwg_reader.prepare_drawing(self.source, self.folder, "converter"), (self.first, True))
        write_solids(self.first, {"A1": False}, layout="Layout1")
        self.assertEqual(dwg_reader.prepare_drawing(self.source, self.folder, "converter"), (self.first, True))
        write_solids(self.first, {"A1": False})
        self.assertEqual(dwg_reader.prepare_drawing(self.first, self.folder, None), (self.first, True))
        self.console.assert_not_called()
        self.retry.assert_not_called()

    def test_missing_converter_explains_how_to_recover_original_geometry(self):
        write_solids(self.first, {"A1": False})
        self.console.return_value = None
        with self.assertRaisesRegex(ValueError, "DWG originale"):
            dwg_reader.prepare_drawing(self.source, self.folder, "converter")
        self.retry.assert_not_called()
