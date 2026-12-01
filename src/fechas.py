"""Gestión de fechas importantes (cumpleaños, aniversarios, eventos anuales) con aviso anticipado."""

from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.db import get_db, now_utc_iso, today_local_iso


async def agregar_fecha_importante(
    db_path: Path,
    titulo: str,
    dia: int,
    mes: int,
    anio: int | None = None,
    categoria: str = "cumpleanos",
    avisar_dias_antes: str = "7,1,0",
) -> dict[str, Any]:
    """Guarda una fecha importante que se repite cada año."""
    nombre = titulo.strip()
    if not nombre:
        raise ValueError("El título no puede estar vacío.")
    if categoria not in ("cumpleanos", "aniversario", "evento"):
        raise ValueError("Categoría debe ser 'cumpleanos', 'aniversario' o 'evento'.")
    # Validar que día/mes sean válidos (usando 2024 para permitir 29 feb)
    date(2024, mes, dia)

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO fechas_importantes (titulo, dia, mes, anio, categoria, avisar_dias_antes, creado_en)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (nombre, dia, mes, anio, categoria, avisar_dias_antes, now_utc_iso()),
        )
        await db.commit()
        fecha_id = cur.lastrowid

    return {
        "id": fecha_id,
        "titulo": nombre,
        "dia": dia,
        "mes": mes,
        "anio": anio,
        "categoria": categoria,
    }


async def listar_fechas_importantes(db_path: Path) -> list[dict[str, Any]]:
    """Lista todas las fechas importantes ordenadas por mes y día."""
    async with get_db(db_path) as db:
        cur = await db.execute(
            "SELECT id, titulo, dia, mes, anio, categoria, avisar_dias_antes FROM fechas_importantes ORDER BY mes ASC, dia ASC"
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


def _proxima_ocurrencia(dia: int, mes: int, hoy: date) -> date:
    for year in (hoy.year, hoy.year + 1):
        try:
            candidato = date(year, mes, dia)
        except ValueError:
            # 29 de febrero en año no bisiesto -> 28 de febrero
            candidato = date(year, 2, 28)
        if candidato >= hoy:
            return candidato
    return date(hoy.year + 1, mes, dia)


async def proximas_fechas(
    db_path: Path,
    tz: ZoneInfo,
    fecha_ref: str | None = None,
    ventana_dias: int = 7,
) -> list[dict[str, Any]]:
    """Devuelve fechas importantes que caen hoy o dentro de los próximos `ventana_dias` días."""
    hoy = date.fromisoformat(fecha_ref) if fecha_ref else date.fromisoformat(today_local_iso(tz))
    todas = await listar_fechas_importantes(db_path)
    avisos = []
    for f in todas:
        prox = _proxima_ocurrencia(f["dia"], f["mes"], hoy)
        faltan = (prox - hoy).days
        if 0 <= faltan <= ventana_dias:
            avisos.append(
                {
                    "id": f["id"],
                    "titulo": f["titulo"],
                    "categoria": f["categoria"],
                    "fecha": prox.isoformat(),
                    "faltan_dias": faltan,
                }
            )
    avisos.sort(key=lambda x: x["faltan_dias"])
    return avisos
