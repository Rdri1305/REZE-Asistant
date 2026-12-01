"""Tests unitarios deterministas para Fase 4 de REZE."""

from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
import pytest_asyncio
from cryptography.fernet import InvalidToken

from src import areas, backup, finanzas, sistema, voz
from src.config import Config
from src.db import init_db

TZ = ZoneInfo("America/Lima")


@pytest_asyncio.fixture
async def cfg_f4(tmp_path: Path) -> Config:
    db_path = tmp_path / "test_reze.db"
    await init_db(db_path)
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
        bloques_example_path=tmp_path / "bloques.example.yaml",
        calendar_credentials_path=tmp_path / "credentials.json",
        calendar_token_path=tmp_path / "token.json",
        backup_password="clave_secreta_de_prueba",
        backup_dir=tmp_path / "backups",
    )


@pytest.mark.asyncio
async def test_areas_sesiones_y_modo_foco(cfg_f4: Config):
    ses = await areas.registrar_sesion(
        cfg_f4.db_path,
        TZ,
        "Manga",
        90,
        nota="White Noise cap 1",
        fecha="2026-12-01",
        cantidad=4,
        unidad="páginas",
    )
    assert ses["area"] == "Manga"
    assert ses["progreso_semana"]["horas_hechas"] == 1.5
    assert ses["progreso_semana"]["deficit_horas"] == 3.5

    # Modo foco: iniciar y terminar
    foco = await areas.iniciar_foco(cfg_f4.db_path, "Música", nota="escalas")
    assert foco["area"] == "Música"
    with pytest.raises(ValueError):
        await areas.iniciar_foco(cfg_f4.db_path, "Desarrollo")

    fin = await areas.terminar_foco(cfg_f4.db_path, TZ, cantidad=2, unidad="ejercicios")
    assert fin["area"] == "Música"
    assert fin["duracion_min"] >= 1


@pytest.mark.asyncio
async def test_backup_cifrado_y_restauracion(cfg_f4: Config, tmp_path: Path):
    await finanzas.registrar_transaccion(
        cfg_f4.db_path, TZ, "gasto", 25.0, "Comida", "cena prueba", fecha="2026-12-01"
    )
    res = await backup.ejecutar_backup(
        cfg_f4.db_path, cfg_f4.backup_dir, cfg_f4.backup_password
    )
    enc_path = Path(res["ruta"])
    assert enc_path.exists()

    # Contraseña incorrecta debe fallar
    with pytest.raises(InvalidToken):
        backup.restaurar_backup_cifrado_sync(enc_path, tmp_path / "fail.db", "otra_clave")

    # Contraseña correcta restaura e integra datos
    rest_db = tmp_path / "restored.db"
    rest = backup.restaurar_backup_cifrado_sync(enc_path, rest_db, cfg_f4.backup_password)
    assert rest["integrity_check"] == "ok"

    consulta = await finanzas.consultar_finanzas(rest_db, "2026-12-01", "2026-12-31")
    assert consulta["total_gastos_soles"] == 25.0


@pytest.mark.asyncio
async def test_estado_sistema_y_limpieza_tts(cfg_f4: Config):
    est = await sistema.obtener_estado_sistema(cfg_f4)
    assert est["ram_total_gb"] > 0
    assert est["disco_libre_gb"] >= 0
    assert "Groq" in est["proveedores_ia"][0]

    limpio = voz.limpiar_markdown_para_tts("*Hola* `mundo` 😊🎉 [link](https://x.com)")
    assert limpio == "Hola mundo link"
