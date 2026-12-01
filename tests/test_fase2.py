"""Tests unitarios deterministas para Fase 1 y Fase 2 de REZE."""

from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
import pytest_asyncio

from src import compras, finanzas, memoria, prestamos, recordatorios, tareas
from src.db import init_db

TZ = ZoneInfo("America/Lima")


@pytest_asyncio.fixture
async def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "test_reze.db"
    await init_db(path)
    return path


@pytest.mark.asyncio
async def test_finanzas_crud_presupuestos_y_csv(db_path: Path):
    tx1 = await finanzas.registrar_transaccion(
        db_path, TZ, "gasto", 15.50, "Comida", "almuerzo", fecha="2026-11-10"
    )
    tx2 = await finanzas.registrar_transaccion(
        db_path, TZ, "ingreso", 200.00, "Trabajos", "freelance", fecha="2026-11-10"
    )
    assert tx1["monto_soles"] == 15.50

    editado = await finanzas.editar_transaccion(db_path, tx1["id"], monto=18.00)
    assert editado["antes"]["monto_soles"] == 15.50
    assert editado["despues"]["monto_soles"] == 18.00

    res = await finanzas.consultar_finanzas(db_path, "2026-11-01", "2026-11-30")
    assert res["total_ingresos_soles"] == 200.00
    assert res["total_gastos_soles"] == 18.00
    assert res["balance_soles"] == 182.00

    await finanzas.definir_presupuesto(db_path, "Comida", 20.00)
    pres = await finanzas.estado_presupuestos(db_path, TZ, mes="2026-11")
    assert pres[0]["porcentaje"] == 90.0
    assert pres[0]["alerta"] is True

    csv_out = await finanzas.exportar_csv(db_path)
    assert "almuerzo" in csv_out and "18.00" in csv_out

    await finanzas.eliminar_transaccion(db_path, tx2["id"])
    res_after = await finanzas.consultar_finanzas(db_path, "2026-11-01", "2026-11-30")
    assert res_after["total_ingresos_soles"] == 0.0


@pytest.mark.asyncio
async def test_tareas_prioridad_vencidas_y_recurrencia(db_path: Path):
    # Crear tareas en orden desordenado
    t_larga = await tareas.crear_tarea(
        db_path, TZ, "Proyecto largo", "proyecto", fecha_limite="2099-12-05", duracion_min=180
    )
    assert t_larga["sugerir_division"] is True

    t_corta = await tareas.crear_tarea(
        db_path, TZ, "Tarea corta", "personal", fecha_limite="2099-12-05", duracion_min=30
    )
    t_vencida = await tareas.crear_tarea(
        db_path, TZ, "Informe vencido", "universidad", fecha_limite="2020-01-01", duracion_min=90
    )

    ordenadas = await tareas.listar_tareas(db_path, TZ)
    assert [t["id"] for t in ordenadas] == [t_vencida["id"], t_corta["id"], t_larga["id"]]
    assert ordenadas[0]["vencida"] is True

    # Posponer una vencida mantiene vencida=True
    pospuesta = await tareas.actualizar_tarea(db_path, TZ, t_vencida["id"], fecha_limite="2099-12-10")
    assert pospuesta["vencida"] is True

    # Borrar vencida sin confirmar pide confirmación
    intento = await tareas.eliminar_tarea(db_path, TZ, t_vencida["id"], confirmado=False)
    assert intento["eliminada"] is False
    assert intento["requiere_confirmacion"] is True

    borrada = await tareas.eliminar_tarea(db_path, TZ, t_vencida["id"], confirmado=True)
    assert borrada["eliminada"] is True

    # Tarea recurrente crea la siguiente al completarse
    t_rec = await tareas.crear_tarea(db_path, TZ, "Limpiar filtro", "personal", cada_dias=15)
    comp = await tareas.actualizar_tarea(db_path, TZ, t_rec["id"], estado="completada")
    assert comp["siguiente_tarea_id"] is not None


@pytest.mark.asyncio
async def test_compras_recordatorios_prestamos_y_memoria(db_path: Path, tmp_path: Path):
    c1 = await compras.anotar_compra(
        db_path, TZ, "Filamento PLA", precio_estimado=65.0, categoria="Maker", cada_dias=30
    )
    lista = await compras.listar_compras(db_path)
    assert lista["total_estimado_soles"] == 65.0

    comprado = await compras.marcar_comprado(db_path, TZ, c1["id"], precio_real=68.0)
    assert comprado["transaccion"]["monto_soles"] == 68.0
    assert comprado["proximo_recordatorio_id"] is not None

    rec = await recordatorios.crear_recordatorio(db_path, "Llamar al profe", "2026-12-01T17:00")
    assert rec["id"] > 0
    recs = await recordatorios.listar_recordatorios(db_path)
    assert len(recs) == 1

    pr = await prestamos.registrar_prestamo(db_path, TZ, "me_deben", "Carlos", 20.0, "almuerzo")
    assert len(await prestamos.listar_prestamos(db_path)) == 1
    await prestamos.saldar_prestamo(db_path, pr["id"])
    assert len(await prestamos.listar_prestamos(db_path)) == 0

    ctx_file = tmp_path / "contexto.md"
    memoria.guardar_memoria(ctx_file, "Entreno los lunes")
    assert "Entreno" in memoria.ver_memoria(ctx_file)["contenido"]
    assert memoria.olvidar_memoria(ctx_file, "lunes")["eliminadas"] == 1
