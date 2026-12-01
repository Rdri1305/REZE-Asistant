"""Monitor del servidor (CPU, RAM, disco, temperatura) y estado de REZE."""

from pathlib import Path
from typing import Any

import psutil

from src.config import Config
from src.db import get_db


def _leer_temperatura_celsius() -> float | None:
    if not hasattr(psutil, "sensors_temperatures"):
        return None
    try:
        temps = psutil.sensors_temperatures()
        if not temps:
            return None
        for entries in temps.values():
            for entry in entries:
                if entry.current:
                    return round(float(entry.current), 1)
    except Exception:
        return None
    return None


async def obtener_estado_sistema(config: Config) -> dict[str, Any]:
    """Recopila métricas del hardware, cola pendiente, proveedores IA y último backup."""
    cpu_pct = psutil.cpu_percent(interval=0.1)
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage(str(config.db_path.parent))
    temp_c = _leer_temperatura_celsius()

    proveedores = []
    if config.gemini_api_keys:
        proveedores.append(f"Gemini ({len(config.gemini_api_keys)} key)")
    if config.groq_api_key:
        proveedores.append(f"Groq ({config.groq_model})")
    if config.openrouter_api_key:
        proveedores.append("OpenRouter")

    pendientes = 0
    ultimo_backup = None
    async with get_db(config.db_path) as db:
        cur_p = await db.execute("SELECT COUNT(*) AS total FROM mensajes_pendientes")
        row_p = await cur_p.fetchone()
        pendientes = int(row_p["total"]) if row_p else 0

        cur_b = await db.execute(
            "SELECT archivo, destino, exitoso, creado_en FROM backups_log ORDER BY id DESC LIMIT 1"
        )
        row_b = await cur_b.fetchone()
        if row_b:
            ultimo_backup = {
                "archivo": row_b["archivo"],
                "destino": row_b["destino"],
                "exitoso": bool(row_b["exitoso"]),
                "creado_en": row_b["creado_en"],
            }

    return {
        "cpu_pct": round(cpu_pct, 1),
        "ram_usada_gb": round(ram.used / (1024**3), 2),
        "ram_total_gb": round(ram.total / (1024**3), 2),
        "ram_pct": round(ram.percent, 1),
        "disco_libre_gb": round(disk.free / (1024**3), 1),
        "disco_pct": round(disk.percent, 1),
        "temp_c": temp_c,
        "proveedores_ia": proveedores,
        "mensajes_pendientes": pendientes,
        "ultimo_backup": ultimo_backup,
        "voz_salida_activa": config.voice_reply_enabled,
    }
