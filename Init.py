import FreeCAD


FreeCAD.addImportType(
    "Disegno a comandi DWG/DXF 2D + 3D (*.dwg *.DWG *.dxf *.DXF)",
    "cad_command_line.dwg_reader",
)
FreeCAD.addExportType(
    "Disegno a comandi DXF modificabile 2D + 3D (*.dxf)",
    "cad_command_line.dxf_export",
)
