"""Tests unitarios deterministas para Fase 5 (Salud, Mediciones y Nutrición) de REZE."""

from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
import pytest_asyncio

from src import salud
from src.db import init_db

TZ = ZoneInfo("America/Lima")


@pytest_asyncio.fixture
async def db_f5(tmp_path: Path) -> Path:
    path = tmp_path / "test_reze.db"
    await init_db(path)
    return path


@pytest.mark.asyncio
async def test_mediciones_navy_y_progreso(db_f5: Path):
    m1 = await salud.registrar_medicion(
        db_f5, TZ, peso_kg=75.0, cintura_cm=84.0, cuello_cm=38.0, altura_cm=175.0, fecha="2026-11-01"
    )
    assert m1["porcentaje_grasa"] is not None
    assert m1["delta_peso_anterior"] is None

    m2 = await salud.registrar_medicion(
        db_f5, TZ, peso_kg=73.5, cintura_cm=81.0, cuello_cm=38.0, altura_cm=175.0, fecha="2026-12-01"
    )
    assert m2["delta_peso_anterior"] == -1.5
    assert m2["delta_grasa_anterior"] < 0


@pytest.mark.asyncio
async def test_registro_sueno_y_desvelo(db_f5: Path):
    s_ok = await salud.registrar_sueno(db_f5, TZ, "22:30", "06:00", fecha="2026-12-01")
    assert s_ok["horas_sueno"] == 7.5
    assert s_ok["desvelo"] is False

    s_late = await salud.registrar_sueno(db_f5, TZ, "01:00", "06:00", fecha="2026-12-02")
    assert s_late["horas_sueno"] == 5.0
    assert s_late["desvelo"] is True


@pytest.mark.asyncio
async def test_nutricion_recetas_sugerencias_y_gustitos(db_f5: Path):
    await salud.agregar_alimento(db_f5, "Lentejas", kcal=116, proteina_g=9.0)
    await salud.agregar_receta(db_f5, "Guiso de lentejas con pollo", "almuerzo", kcal=600, proteina_g=45)
    await salud.agregar_receta(db_f5, "Tortilla de atún", "cena", kcal=400, proteina_g=35)

    r1 = await salud.registrar_comida(
        db_f5, TZ, "desayuno", "Avena con 2 huevos", kcal=450, proteina_g=22, meta_kcal_dia=2200, fecha="2026-12-01"
    )
    assert r1["restante_kcal"] == 1750

    sug = await salud.sugerir_comidas(db_f5, "cena", kcal_objetivo=600)
    assert sug[0]["nombre"] == "Tortilla de atún"
    assert sug[0]["porcion_sugerida"] == 1.5

    # Gustito antiguo (hace 10 días) -> hoy puede darse gustito
    await salud.registrar_comida(
        db_f5, TZ, "gustito", "Pizza", kcal=800, es_gustito=True, fecha="2026-11-20"
    )
    g = await salud.estado_gustitos(db_f5, TZ)
    assert g["gustitos_ultimos_30_dias"] >= 1
    assert g["puede_darse_gustito"] is True


@pytest.mark.asyncio
async def test_listar_editar_y_eliminar_comidas(db_f5: Path):
    c1 = await salud.registrar_comida(
        db_f5, TZ, "piqueo", "Sopita con cabello de ángel y galleta soda", kcal=180, proteina_g=8.5, fecha="2026-12-01"
    )
    await salud.registrar_comida(
        db_f5, TZ, "gustito", "Pizza", kcal=750, proteina_g=28, es_gustito=True, fecha="2026-11-28"
    )

    resumen = await salud.resumen_nutricion_hoy(db_f5, TZ, fecha="2026-12-01")
    assert resumen["comidas_registradas"] == 1
    assert len(resumen["comidas"]) == 1
    assert resumen["comidas"][0]["descripcion"] == "Sopita con cabello de ángel y galleta soda"
    assert len(resumen["comidas"][0]["hora"]) == 5  # HH:MM

    hist = await salud.listar_comidas(db_f5, TZ, query="pizza")
    assert hist["total"] == 1
    assert hist["comidas"][0]["fecha"] == "2026-11-28"

    editado = await salud.editar_comida(db_f5, c1["id"], kcal=270, proteina_g=5.5)
    assert editado["antes"]["kcal"] == 180
    assert editado["despues"]["kcal"] == 270

    resumen2 = await salud.resumen_nutricion_hoy(db_f5, TZ, fecha="2026-12-01")
    assert resumen2["total_kcal"] == 270
    assert resumen2["proteina_g"] == 5.5

    eliminado = await salud.eliminar_comida(db_f5, c1["id"])
    assert eliminado["eliminado"]["id"] == c1["id"]

    resumen3 = await salud.resumen_nutricion_hoy(db_f5, TZ, fecha="2026-12-01")
    assert resumen3["comidas_registradas"] == 0
    assert resumen3["total_kcal"] == 0
