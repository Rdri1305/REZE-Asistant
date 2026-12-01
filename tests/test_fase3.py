"""Tests unitarios deterministas para Fase 3 de REZE."""

from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
import pytest_asyncio
import yaml

from src import calendario, finanzas, scheduler
from src.config import Config
from src.db import init_db

TZ = ZoneInfo("America/Lima")


@pytest_asyncio.fixture
async def cfg_tmp(tmp_path: Path) -> Config:
    db_path = tmp_path / "test_reze.db"
    await init_db(db_path)
    bloques_ex = Path(__file__).resolve().parent.parent / "bloques.example.yaml"
    return Config(
        telegram_bot_token="fake:token",
        telegram_allowed_user_id=123456,
        gemini_api_keys=(),
        gemini_model_flash="gemini-2.5-flash",
        gemini_model_pro="gemini-2.5-pro",
        groq_api_key="gsk_fake",
        groq_model="openai/gpt-oss-120b",
        openrouter_api_key=None,
        openrouter_model="meta-llama/llama-3.3-70b-instruct:free",
        timezone=TZ,
        db_path=db_path,
        context_path=tmp_path / "contexto.md",
        personality_path=tmp_path / "personalidad.md",
        bloques_path=tmp_path / "bloques.yaml",
        bloques_example_path=bloques_ex,
        calendar_credentials_path=tmp_path / "credentials.json",
        calendar_token_path=tmp_path / "token.json",
    )


def test_calcular_huecos_libres_con_margenes_y_regreso(cfg_tmp: Config):
    bloques_cfg = yaml.safe_load(cfg_tmp.bloques_example_path.read_text(encoding="utf-8"))
    eventos = [
        {"titulo": "Británico", "inicio": "07:00", "fin": "08:30"},
        {"titulo": "GYM", "inicio": "09:00", "fin": "11:00"},  # margen 30m antes -> ocupa 08:30-11:00
        {"titulo": "Almuerzo", "inicio": "12:00", "fin": "13:00"},
        {"titulo": "Transporte", "inicio": "13:30", "fin": "15:30"},
        {"titulo": "Arquitectura y Diseño de Software", "inicio": "15:30", "fin": "18:00"},
        {"titulo": "Evento Raro", "inicio": "20:00", "fin": "21:00"},
    ]
    res = calendario.calcular_huecos_libres(eventos, bloques_cfg)
    # 08:30-09:00 NO es libre por el margen del GYM; 18:00-19:30 ocupado por regreso de la U (90m)
    assert res["huecos_libres"] == [
        {"inicio": "11:00", "fin": "12:00", "min": 60},
        {"inicio": "13:00", "fin": "13:30", "min": 30},
        {"inicio": "19:30", "fin": "20:00", "min": 30},
        {"inicio": "21:00", "fin": "22:00", "min": 60},
    ]
    assert res["eventos_desconocidos"] == ["Evento Raro"]


def test_clasificar_evento_persiste_en_yaml(cfg_tmp: Config):
    calendario.clasificar_evento(cfg_tmp, "Evento Raro", "flexible")
    data = yaml.safe_load(cfg_tmp.bloques_path.read_text(encoding="utf-8"))
    assert "Evento Raro" in data["flexibles"]


@pytest.mark.asyncio
async def test_cierre_mensual_semanal_y_catchup_db(cfg_tmp: Config):
    await finanzas.registrar_transaccion(
        cfg_tmp.db_path, TZ, "ingreso", 500.0, "Trabajos", "proyecto", fecha="2026-11-15"
    )
    await finanzas.registrar_transaccion(
        cfg_tmp.db_path, TZ, "gasto", 120.5, "Comida", "mercado", fecha="2026-11-20"
    )
    cierre = await finanzas.cerrar_mes(cfg_tmp.db_path, TZ, mes="2026-11")
    assert cierre["guardado"] is True
    assert cierre["total_ingresos_soles"] == 500.0
    assert cierre["total_gastos_soles"] == 120.5
    assert cierre["balance_soles"] == 379.5

    sem = await finanzas.resumen_semanal(cfg_tmp.db_path, TZ)
    assert "movimientos" in sem

    assert await scheduler.ya_ejecutado(cfg_tmp, "plan_matutino", "2026-11-30") is False
    await scheduler.marcar_ejecutado(cfg_tmp, "plan_matutino", "2026-11-30")
    assert await scheduler.ya_ejecutado(cfg_tmp, "plan_matutino", "2026-11-30") is True
