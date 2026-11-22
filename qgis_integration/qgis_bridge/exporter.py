"""
qgis_integration/qgis_bridge/exporter.py
========================================
Camada de compatibilidade para o exportador canônico (backend/qgis_bridge/exporter.py).
Evita divergência v1 (GeoJSON) vs v2 (GeoPackage + CSV em modo WAL) e garante resolução de paths
independente do diretório de trabalho.
"""

from __future__ import annotations

import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKSPACE = os.path.abspath(os.path.join(_HERE, "..", ".."))
_BACKEND = os.path.join(_WORKSPACE, "backend")
_BACKEND_SRC = os.path.join(_BACKEND, "src")

for _p in (_BACKEND_SRC, _BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_BACKEND_EXPORTER_PATH = os.path.join(_BACKEND, "qgis_bridge", "exporter.py")
_spec = importlib.util.spec_from_file_location("backend_qgis_bridge_exporter", _BACKEND_EXPORTER_PATH)
assert _spec and _spec.loader, f"Não foi possível localizar {_BACKEND_EXPORTER_PATH}"
_backend_mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _backend_mod
_spec.loader.exec_module(_backend_mod)

ExportResult = _backend_mod.ExportResult
TableExporter = _backend_mod.TableExporter
detect_coordinate_columns = _backend_mod.detect_coordinate_columns
export_all_tables = _backend_mod.export_all_tables
export_csv = _backend_mod.export_csv
export_gpkg = _backend_mod.export_gpkg
save_to_gpkg = _backend_mod.save_to_gpkg
table_to_csv_string = _backend_mod.table_to_csv_string

__all__ = [
    "ExportResult",
    "TableExporter",
    "detect_coordinate_columns",
    "export_all_tables",
    "export_csv",
    "export_gpkg",
    "save_to_gpkg",
    "table_to_csv_string",
]
