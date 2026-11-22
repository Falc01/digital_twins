"""
Testes básicos do backend funcional.

Usa TestClient do FastAPI + o Excel real fornecido pelo usuário.
"""

import io
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

# Garante que podemos importar o pacote
import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from dyntable.logic.table_manager import TableManager
from src.api.dependencies import get_table_manager
from src.api.main import app
from shared.config import DATA_DIR

client = TestClient(app)


@pytest.fixture
def isolated_data_dir(tmp_path):
    """Isola TableManager em tmp_path sem tocar nem poluir infra/dados."""
    mgr = TableManager(str(tmp_path / "datalake"))
    app.dependency_overrides[get_table_manager] = lambda: mgr
    try:
        yield mgr, tmp_path
    finally:
        app.dependency_overrides.pop(get_table_manager, None)


def test_root():
    r = client.get("/")
    assert r.status_code == 200
    assert "Gêmeo Digital IoT Backend" in r.text


def test_status_initial(isolated_data_dir):
    r = client.get("/status")
    assert r.status_code == 200
    assert "status" in r.json()


def test_ingest_and_query_user_excel(isolated_data_dir):
    """Teste end-to-end isolado com o Excel real que o usuário adicionou."""
    xlsx_path = Path(DATA_DIR) / "dados_temperatura_salvador_pelourinho.xlsx"
    assert xlsx_path.exists(), "Excel de teste não encontrado"

    table_name = "test_estacao_funcional"

    # Upload
    with open(xlsx_path, "rb") as f:
        files = {"file": (xlsx_path.name, f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
        data = {"table_name": table_name}
        r = client.post("/ingest", files=files, data=data)

    assert r.status_code == 200, r.text
    payload = r.json()
    assert payload["table"] == table_name
    assert payload["rows_ingested"] > 2000

    # List tables
    r = client.get("/tables")
    assert r.status_code == 200
    assert table_name in r.json()["tables"]

    # Get schema
    r = client.get(f"/tables/{table_name}")
    assert r.status_code == 200
    info = r.json()
    assert info["row_count"] > 2000
    assert len(info["columns"]) > 15

    # Query rows (dados reais)
    r = client.get(f"/tables/{table_name}/rows?limit=3")
    assert r.status_code == 200
    rows_resp = r.json()
    assert rows_resp["returned"] == 3
    assert "temperatura" in str(rows_resp).lower() or "data" in rows_resp["rows"][0]["data"]

    # Status deve refletir a ingestão recente
    r = client.get("/status")
    assert r.status_code == 200
    st = r.json()
    assert st["tabela"] == table_name or st["status"] in ("ok", "sucesso")


def test_ingest_rejects_xls_corrupt_xlsx_and_bad_csv(isolated_data_dir):
    """P1-1 / P1-2: garante HTTP 400 (nunca 500) em .xls legado, .xlsx corrompido, .csv vazio/espaços e NUL."""
    # .xls legado
    r = client.post(
        "/ingest",
        files={"file": ("legado.xls", io.BytesIO(b"not-a-valid-xls"), "application/vnd.ms-excel")},
        data={"table_name": "tab_xls"},
    )
    assert r.status_code == 400

    # .xlsx corrompido
    r = client.post(
        "/ingest",
        files={"file": ("corrupto.xlsx", io.BytesIO(b"corrupted-zip-bytes"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"table_name": "tab_corrupt"},
    )
    assert r.status_code == 400

    # .csv vazio (0 bytes)
    r = client.post(
        "/ingest",
        files={"file": ("vazio.csv", io.BytesIO(b""), "text/csv")},
        data={"table_name": "tab_vazio"},
    )
    assert r.status_code == 400

    # .csv somente espaços
    r = client.post(
        "/ingest",
        files={"file": ("espacos.csv", io.BytesIO(b"   \n  \n"), "text/csv")},
        data={"table_name": "tab_espacos"},
    )
    assert r.status_code == 400

    # .csv com bytes NUL
    r = client.post(
        "/ingest",
        files={"file": ("nul.csv", io.BytesIO(b"a,b\n1\x00,2\n"), "text/csv")},
        data={"table_name": "tab_nul"},
    )
    assert r.status_code == 400


def test_path_traversal_and_tables_validation(isolated_data_dir):
    """P2-1 / P2-2: bloqueia path traversal e tipos/tamanhos inválidos com HTTP 400."""
    mgr, tmp_path = isolated_data_dir

    # Traversal em criação, consulta, delete e ingestão
    r = client.post("/tables/", json={"name": "../escape"})
    assert r.status_code == 400
    assert not (tmp_path / "escape.dyndb").exists()

    r = client.post(
        "/ingest",
        files={"file": ("ok.csv", io.BytesIO(b"temp,lat,lon\n25.0,-12.97,-38.51\n"), "text/csv")},
        data={"table_name": "../escape"},
    )
    assert r.status_code == 400
    assert not (tmp_path / "escape.dyndb").exists()

    encoded_backslash = quote("..\\escape", safe="")
    assert client.get(f"/tables/{encoded_backslash}").status_code == 400
    assert client.delete(f"/tables/{encoded_backslash}").status_code == 400
    assert client.get("/tables/..escape").status_code == 400
    assert client.delete("/tables/..escape").status_code == 400
    assert client.get(f"/tables/{quote('../escape', safe='')}").status_code in (400, 404)

    # Nomes longos / não-string / payloads inválidos em colunas
    assert client.post("/tables/", json={"name": "x" * 65}).status_code == 400
    assert client.post("/tables/", json={"name": 123}).status_code == 400

    assert client.post("/tables/", json={"name": "t_valida"}).status_code == 201
    assert client.post("/tables/t_valida/columns", json={"name": 123, "type": "INT"}).status_code == 400
    assert client.post("/tables/t_valida/columns", json={"name": "col1", "type": ["INT"]}).status_code == 400
    assert client.post("/tables/t_valida/columns", json={"name": "col1", "type": "INT"}).status_code == 201
    assert client.patch("/tables/t_valida/columns/col1", json={"name": 123}).status_code == 400
    assert client.post("/tables/t_valida/columns/col1/rename", json={"new_name": 123}).status_code == 400


def test_sensors_nan_infinity_and_simulation_contract(isolated_data_dir):
    """P2-3 / P2-4: rejeita NaN/Infinity e garante contrato completo de simulation.py."""
    mgr, _ = isolated_data_dir
    r = client.post(
        "/ingest",
        files={"file": ("geo.csv", io.BytesIO(b"latitude,longitude,temperatura\n-12.971,-38.510,27.5\n"), "text/csv")},
        data={"table_name": "sensores_geo"},
    )
    assert r.status_code == 200
    assert client.post("/tables/sensores_geo/active").status_code == 200

    # Rejeita NaN / Infinity em PATCH /sensors/{id}
    assert client.patch("/sensors/SNS-001", json={"lat": "NaN", "lng": -38.51}).status_code == 400
    assert client.patch("/sensors/SNS-001", json={"lng": "Infinity"}).status_code == 400

    # Rejeita NaN / Inf nos GETs de simulação
    assert client.get("/simulation/macroflow?time_hours=nan").status_code == 422
    assert client.get("/simulation/markov/matrix?time_hours=inf").status_code == 422

    # sigma=0.0 deve retornar 400 (nunca ZeroDivisionError 500)
    r_bad = client.post(
        "/api/v1/simulation/macroflow",
        json={"regime": "trimodal", "peaks": [{"tau": 12.0, "sigma": 0.0, "weight": 0.5}]},
    )
    assert r_bad.status_code == 400

    # POST /macroflow honra use_incremental e fourier_beta0 no topo
    r_inc = client.post("/api/v1/simulation/macroflow", json={"current_time_hours": 10.0, "use_incremental": True})
    assert r_inc.status_code == 200
    assert r_inc.json()["N_rotina"] == r_inc.json()["delta_N_rotina"]

    r_fourier = client.post(
        "/api/v1/simulation/macro-flow/calculate",
        json={"current_time_hours": 12.0, "regime": "fourier", "fourier_beta0": 120.0, "fourier_harmonics": [[0.0, 0.0]]},
    )
    assert r_fourier.status_code == 200
    assert abs(r_fourier.json()["N_bairro_total"] - 120.0) < 1e-4

    # GET /macroflow e /macroflow/curve repassam Doc 01-A/B
    r_get = client.get("/api/v1/simulation/macroflow?time_hours=16.0&day_of_week=5&season=SUMMER&weather=SUNNY")
    assert r_get.status_code == 200
    assert abs(r_get.json()["gamma_seasonality"] - 1.5) < 1e-4

    r_curve = client.get("/api/v1/simulation/macroflow/curve?day_of_week=5&season=SUMMER&weather=SUNNY")
    assert r_curve.status_code == 200
    curve_json = r_curve.json()
    assert curve_json["N_max_bairro"] == 420
    assert curve_json["N_min_bairro"] == 25
    assert abs(curve_json["gamma_seasonality"] - 1.5) < 1e-4
