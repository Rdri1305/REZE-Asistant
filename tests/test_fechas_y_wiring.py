"""Tests para fechas importantes, formato HTML del plan diario y coherencia de herramientas."""

import inspect
from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
import pytest_asyncio

from src import fechas, ia, scheduler
from src.db import init_db

TZ = ZoneInfo("America/Lima")


@pytest_asyncio.fixture
async def db_fx(tmp_path: Path) -> Path:
    path = tmp_path / "test_reze.db"
    await init_db(path)
    return path


@pytest.mark.asyncio
async def test_fechas_importantes_y_cruce_de_anio(db_fx: Path):
    await fechas.agregar_fecha_importante(db_fx, "Cumpleaños de mamá", dia=2, mes=1, categoria="cumpleanos")
    await fechas.agregar_fecha_importante(db_fx, "Entrega final", dia=30, mes=12, categoria="evento")
    await fechas.agregar_fecha_importante(db_fx, "Lejano", dia=15, mes=6, categoria="evento")

    avisos = await fechas.proximas_fechas(db_fx, TZ, fecha_ref="2026-12-28", ventana_dias=7)
    assert len(avisos) == 2
    assert avisos[0]["titulo"] == "Entrega final"
    assert avisos[0]["faltan_dias"] == 2
    assert avisos[1]["titulo"] == "Cumpleaños de mamá"
    assert avisos[1]["faltan_dias"] == 5

    # Verificar que aparece en el plan matutino HTML
    plan = {
        "fecha": "2026-12-28",
        "calendar_conectado": False,
        "eventos": [],
        "huecos_libres": [],
        "tareas_pendientes": [],
    }
    html_msg = scheduler.formatear_plan_matutino(
        plan=plan,
        clima=None,
        noticias=[],
        lista_compras={"items": []},
        balance={"total_ingresos_soles": 0.0, "total_gastos_soles": 0.0},
        fechas_prox=avisos,
    )
    assert "Cumpleaños de mamá" in html_msg
    assert "en 5 días" in html_msg


def test_todas_las_herramientas_de_ia_estan_conectadas():
    src_code = inspect.getsource(ia._ejecutar_herramienta)
    nombres_declarados = [spec["name"] for spec in ia.TOOL_SPECS]
    assert len(nombres_declarados) == len(set(nombres_declarados))
    for nombre in nombres_declarados:
        assert f'nombre == "{nombre}"' in src_code, f"Falta handler en _ejecutar_herramienta para {nombre}"

    # Verificar enrutamiento ligero de herramientas
    salud_tools = {t["name"] for t in ia._seleccionar_tools("acabo de tomar sopita con galleta soda")}
    assert "registrar_comida" in salud_tools
    assert "buscar_receta" in salud_tools
    assert len(salud_tools) < len(ia.TOOL_SPECS)


@pytest.mark.asyncio
async def test_evolucion_personalidad_cada_8_mensajes(tmp_path: Path, monkeypatch):
    from src.config import Config
    from src.db import get_db

    db_path = tmp_path / "evo.db"
    await init_db(db_path)
    pers_path = tmp_path / "personalidad.md"
    pers_path.write_text("Eres REZE.\n\n## Evolución\n", encoding="utf-8")

    cfg = Config(
        telegram_bot_token="fake:token",
        telegram_allowed_user_id=1,
        gemini_api_keys=(),
        gemini_model_flash="gemini-2.5-flash",
        gemini_model_pro="gemini-2.5-pro",
        groq_api_key="gsk_fake",
        groq_model="openai/gpt-oss-120b",
        openrouter_api_key=None,
        openrouter_model="x",
        timezone=TZ,
        db_path=db_path,
        context_path=tmp_path / "contexto.md",
        personality_path=pers_path,
        bloques_path=tmp_path / "bloques.yaml",
        bloques_example_path=tmp_path / "bloques.example.yaml",
        calendar_credentials_path=tmp_path / "credentials.json",
        calendar_token_path=tmp_path / "token.json",
    )

    async def fake_resumir(_cfg, _prompt):
        return "Prefiere respuestas breves con humor sutil."

    monkeypatch.setattr(ia, "_resumir_texto_simple", fake_resumir)

    async with get_db(db_path) as db:
        for i in range(7):
            await db.execute(
                "INSERT INTO historial_chat (rol, texto, creado_en) VALUES ('usuario', ?, '2026-12-01')",
                (f"msg {i}",),
            )
        await db.commit()

    # Con 7 mensajes aún no toca
    r1 = await ia.evolucionar_personalidad_si_toca(cfg, cada_mensajes=8)
    assert r1["actualizado"] is False

    # Con 8 mensajes sí revisa y actualiza personalidad.md
    async with get_db(db_path) as db:
        await db.execute(
            "INSERT INTO historial_chat (rol, texto, creado_en) VALUES ('usuario', 'msg 8', '2026-12-01')"
        )
        await db.commit()

    r2 = await ia.evolucionar_personalidad_si_toca(cfg, cada_mensajes=8)
    assert r2["actualizado"] is True
    assert "Prefiere respuestas breves" in pers_path.read_text(encoding="utf-8")
