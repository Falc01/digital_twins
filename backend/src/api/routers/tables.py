"""
Routers para gerenciamento e consulta de tabelas dinâmicas.

Usado pelo frontend externo para descobrir dados e buscar leituras.
"""

from __future__ import annotations

from typing import Optional
from pathlib import Path

from fastapi import APIRouter, Query, HTTPException, Body

from src.api.dependencies import TableManagerDep
from src.api.schemas import (
    TableList, TableInfo, ColumnInfo,
    RowsResponse, RowResponse,
)
from dyntable.data._core import DynRow
from dyntable.data._types import (
    DynType,
    DynTableError,
    ColumnNotFoundError,
    DuplicateColumnError,
    ColumnNameError,
)
from dyntable.logic.table_manager import TableNotFoundError, TableAlreadyExistsError
from shared.config import DATA_DIR

router = APIRouter(prefix="/tables", tags=["tables"])


@router.get("/", response_model=TableList)
def list_tables(mgr: TableManagerDep) -> TableList:
    return TableList(tables=mgr.list_tables())


@router.post("/", status_code=201)
def create_table(payload: dict = Body(...), mgr: TableManagerDep = None):
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        raise HTTPException(status_code=400, detail="Campo 'name' deve ser uma string não vazia")
    clean_name = name.strip()
    try:
        mgr.create(clean_name)
    except TableAlreadyExistsError:
        raise HTTPException(status_code=409, detail=f"Tabela '{clean_name}' já existe")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"table": clean_name}


@router.delete("/{name}", status_code=204)
def delete_table(name: str, mgr: TableManagerDep = None):
    try:
        mgr.delete(name)
        # Limpar os arquivos de exportação correspondentes (CSV e GeoPackage)
        for ext in (".csv", ".gpkg", ".gpkg-wal", ".gpkg-shm"):
            Path(Path(mgr.folder) / f"{name}{ext}").unlink(missing_ok=True)
    except TableNotFoundError:
        raise HTTPException(status_code=404, detail=f"Tabela '{name}' não encontrada")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{name}", response_model=TableInfo)
def get_table(name: str, mgr: TableManagerDep) -> TableInfo:
    try:
        exists = mgr.exists(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not exists:
        raise HTTPException(status_code=404, detail=f"Tabela '{name}' não encontrada")

    t = mgr.get(name)
    cols = [
        ColumnInfo(name=c.name, type=c.dtype.name, nullable=c.nullable)
        for c in t.columns
    ]
    return TableInfo(
        name=t.name,
        columns=cols,
        row_count=t.row_count,
        col_count=t.col_count,
    )


@router.get("/{name}/rows", response_model=RowsResponse)
def get_rows(
    name: str,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    mgr: TableManagerDep = None,
) -> RowsResponse:
    try:
        exists = mgr.exists(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not exists:
        raise HTTPException(status_code=404, detail=f"Tabela '{name}' não encontrada")

    t = mgr.get(name)
    total = t.row_count

    rows: list[RowResponse] = []
    for i, row in enumerate(t):
        if i < offset:
            continue
        if len(rows) >= limit:
            break
        rows.append(
            RowResponse(
                id=row.id,
                created_at=row.created_at_str,
                data={col: row[col] for col in t.column_names},
            )
        )

    return RowsResponse(
        table=name,
        total=total,
        returned=len(rows),
        rows=rows,
    )


def _sync_exports(table, folder: str) -> None:
    try:
        from qgis_bridge.exporter import export_csv, export_gpkg
        export_csv(table, folder)
        export_gpkg(table, folder)
        print(f"[tables] Tabela {table.name} exportada para CSV/GPKG após alteração de coluna.")
    except Exception as e:
        print(f"[tables] Falha ao sincronizar exportações pós-modificação de {table.name}: {e}")


@router.post("/{name}/columns", status_code=201)
def add_column(name: str, payload: dict = Body(...), mgr: TableManagerDep = None):
    try:
        exists = mgr.exists(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not exists:
        raise HTTPException(status_code=404, detail=f"Tabela '{name}' não encontrada")
    col_name = payload.get("name")
    col_type = payload.get("type")
    if (
        not isinstance(col_name, str)
        or not isinstance(col_type, str)
        or not col_name.strip()
        or not col_type.strip()
    ):
        raise HTTPException(status_code=400, detail="Campos 'name' e 'type' devem ser strings não vazias")
    try:
        dtype = DynType[col_type]
    except (KeyError, TypeError):
        raise HTTPException(status_code=400, detail=f"Tipo inválido: '{col_type}'")
    table = mgr.get(name)
    try:
        table.add_column(col_name, dtype, payload.get("nullable", True))
    except DuplicateColumnError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except (ColumnNameError, DynTableError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    mgr.save(table)
    _sync_exports(table, mgr.folder)
    return {"column": col_name}


@router.delete("/{name}/columns/{column_name}", status_code=204)
def remove_column(name: str, column_name: str, mgr: TableManagerDep = None):
    try:
        exists = mgr.exists(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not exists:
        raise HTTPException(status_code=404, detail=f"Tabela '{name}' não encontrada")
    table = mgr.get(name)
    try:
        table.remove_column(column_name)
    except ColumnNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except DynTableError as e:
        raise HTTPException(status_code=400, detail=str(e))
    mgr.save(table)
    _sync_exports(table, mgr.folder)


@router.patch("/{name}/columns/{column_name}")
def rename_column(
    name: str,
    column_name: str,
    payload: dict = Body(...),
    mgr: TableManagerDep = None,
):
    try:
        exists = mgr.exists(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not exists:
        raise HTTPException(status_code=404, detail=f"Tabela '{name}' não encontrada")
    new_name = payload.get("name")
    if not isinstance(new_name, str) or not new_name.strip():
        raise HTTPException(status_code=400, detail="Campo 'name' deve ser uma string não vazia")
    table = mgr.get(name)
    try:
        table.rename_column(column_name, new_name)
    except ColumnNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except DuplicateColumnError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except (ColumnNameError, DynTableError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    mgr.save(table)
    _sync_exports(table, mgr.folder)
    return {"column": new_name}


@router.post("/{name}/columns/{column_name}/rename")
def rename_column_post(
    name: str,
    column_name: str,
    payload: dict = Body(...),
    mgr: TableManagerDep = None,
):
    try:
        exists = mgr.exists(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not exists:
        raise HTTPException(status_code=404, detail=f"Tabela '{name}' não encontrada")
    new_name = payload.get("new_name") if "new_name" in payload else payload.get("name")
    if not isinstance(new_name, str) or not new_name.strip():
        raise HTTPException(status_code=400, detail="Campo 'new_name' deve ser uma string não vazia")
    table = mgr.get(name)
    try:
        table.rename_column(column_name, new_name)
    except ColumnNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except DuplicateColumnError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except (ColumnNameError, DynTableError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    mgr.save(table)
    _sync_exports(table, mgr.folder)
    return {"column": new_name}


@router.post("/{name}/active")
def activate_table(name: str, mgr: TableManagerDep = None):
    try:
        exists = mgr.exists(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not exists:
        raise HTTPException(status_code=404, detail=f"Tabela '{name}' não encontrada")
    
    table = mgr.get(name)
    
    import json
    from datetime import datetime
    status_path = Path(mgr.folder) / "status.json"
    data = {
        "ultima_atualizacao": datetime.now().isoformat(timespec="seconds"),
        "status": "sucesso",
        "tabela": name,
        "rows_adicionados": table.row_count,
    }
    status_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    
    return {"status": "sucesso", "active_table": name}
