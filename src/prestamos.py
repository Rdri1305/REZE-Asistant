"""Lógica determinista de préstamos y deudas para REZE."""

from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.db import get_db, now_utc_iso, today_local_iso


def _to_soles(cents: int) -> float:
    return round(cents / 100, 2)


async def registrar_prestamo(
    db_path: Path,
    tz: ZoneInfo,
    tipo: str,
    persona: str,
    monto: float,
    concepto: str | None = None,
    fecha_limite: str | None = None,
) -> dict[str, Any]:
    """Registra dinero que prestaste ('me_deben') o dinero que debes ('debo')."""
    if tipo not in ("me_deben", "debo"):
        raise ValueError("El tipo debe ser 'me_deben' o 'debo'.")
    persona_limpia = persona.strip()
    if not persona_limpia:
        raise ValueError("Debes indicar el nombre de la persona.")
    if monto <= 0:
        raise ValueError("El monto debe ser mayor a 0.")
    if fecha_limite:
        date.fromisoformat(fecha_limite)

    monto_cent = round(monto * 100)
    hoy_iso = today_local_iso(tz)

    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO prestamos (
                tipo, persona, monto_cent, concepto, fecha, fecha_limite, saldado, creado_en
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                tipo,
                persona_limpia,
                monto_cent,
                concepto.strip() if concepto else None,
                hoy_iso,
                fecha_limite,
                now_utc_iso(),
            ),
        )
        await db.commit()
        prestamo_id = cursor.lastrowid

    return {
        "id": prestamo_id,
        "tipo": tipo,
        "persona": persona_limpia,
        "monto_soles": _to_soles(monto_cent),
        "concepto": concepto,
        "fecha": hoy_iso,
        "fecha_limite": fecha_limite,
    }


async def listar_prestamos(
    db_path: Path,
    saldado: bool = False,
) -> list[dict[str, Any]]:
    """Lista préstamos pendientes o saldados."""
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            SELECT id, tipo, persona, monto_cent, concepto, fecha, fecha_limite, saldado
            FROM prestamos
            WHERE saldado = ?
            ORDER BY fecha DESC, id DESC
            """,
            (1 if saldado else 0,),
        )
        rows = await cursor.fetchall()

    return [
        {
            "id": r["id"],
            "tipo": r["tipo"],
            "persona": r["persona"],
            "monto_soles": _to_soles(r["monto_cent"]),
            "concepto": r["concepto"],
            "fecha": r["fecha"],
            "fecha_limite": r["fecha_limite"],
            "saldado": bool(r["saldado"]),
        }
        for r in rows
    ]


async def saldar_prestamo(db_path: Path, prestamo_id: int) -> dict[str, Any]:
    """Marca un préstamo como pagado/cobrado."""
    async with get_db(db_path) as db:
        cursor = await db.execute(
            "SELECT id, tipo, persona, monto_cent FROM prestamos WHERE id = ? AND saldado = 0",
            (prestamo_id,),
        )
        row = await cursor.fetchone()
        if not row:
            raise ValueError(f"No encontré un préstamo pendiente con ID {prestamo_id}.")

        await db.execute(
            "UPDATE prestamos SET saldado = 1, saldado_en = ? WHERE id = ?",
            (now_utc_iso(), prestamo_id),
        )
        await db.commit()

    return {
        "saldado": True,
        "id": row["id"],
        "tipo": row["tipo"],
        "persona": row["persona"],
        "monto_soles": _to_soles(row["monto_cent"]),
    }
