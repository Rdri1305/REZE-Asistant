"""Lógica determinista de recordatorios puntuales para REZE."""

from datetime import datetime
from pathlib import Path
from typing import Any

from src.db import get_db, now_utc_iso


async def crear_recordatorio(
    db_path: Path,
    mensaje: str,
    disparar_en: str,
) -> dict[str, Any]:
    """Guarda un recordatorio puntual en formato ISO (YYYY-MM-DDTHH:MM)."""
    texto = mensaje.strip()
    if not texto:
        raise ValueError("El mensaje del recordatorio no puede estar vacío.")
    datetime.fromisoformat(disparar_en)

    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO recordatorios (mensaje, disparar_en, enviado, creado_en)
            VALUES (?, ?, 0, ?)
            """,
            (texto, disparar_en, now_utc_iso()),
        )
        await db.commit()
        rec_id = cursor.lastrowid

    return {"id": rec_id, "mensaje": texto, "disparar_en": disparar_en}


async def listar_recordatorios(
    db_path: Path,
    solo_pendientes: bool = True,
) -> list[dict[str, Any]]:
    """Lista los recordatorios programados."""
    where_sql = "WHERE enviado = 0" if solo_pendientes else ""
    async with get_db(db_path) as db:
        cursor = await db.execute(
            f"""
            SELECT id, mensaje, disparar_en, enviado
            FROM recordatorios
            {where_sql}
            ORDER BY disparar_en ASC, id ASC
            """
        )
        rows = await cursor.fetchall()

    return [
        {
            "id": r["id"],
            "mensaje": r["mensaje"],
            "disparar_en": r["disparar_en"],
            "enviado": bool(r["enviado"]),
        }
        for r in rows
    ]
