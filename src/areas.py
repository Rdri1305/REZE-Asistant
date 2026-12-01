"""Lógica determinista de áreas personales, modo foco y métricas de salida para REZE."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.db import get_db, now_utc_iso, today_local_iso


async def _resolve_area(db, nombre: str) -> tuple[int, str]:
    cur = await db.execute(
        "SELECT id, nombre FROM areas WHERE LOWER(nombre) LIKE LOWER(?) AND activo = 1 LIMIT 1",
        (f"%{nombre.strip()}%",),
    )
    row = await cur.fetchone()
    if not row:
        raise ValueError(f"No encontré el área '{nombre}'.")
    return int(row["id"]), str(row["nombre"])


async def registrar_sesion(
    db_path: Path,
    tz: ZoneInfo,
    area: str,
    duracion_min: int,
    nota: str | None = None,
    fecha: str | None = None,
    cantidad: float | None = None,
    unidad: str | None = None,
) -> dict[str, Any]:
    """Registra una sesión de práctica o proyecto en un área personal."""
    if duracion_min <= 0:
        raise ValueError("La duración debe ser mayor a 0 minutos.")
    fecha_iso = fecha or today_local_iso(tz)
    date.fromisoformat(fecha_iso)

    async with get_db(db_path) as db:
        area_id, area_nombre = await _resolve_area(db, area)
        cur = await db.execute(
            """
            INSERT INTO sesiones (area_id, fecha, duracion_min, nota, cantidad, unidad)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                area_id,
                fecha_iso,
                int(duracion_min),
                nota.strip() if nota else None,
                cantidad,
                unidad.strip() if unidad else None,
            ),
        )
        await db.commit()
        sesion_id = cur.lastrowid

    progreso = await progreso_areas(db_path, tz, semana_fecha=fecha_iso)
    area_prog = next((a for a in progreso["areas"] if a["area"] == area_nombre), None)

    return {
        "id": sesion_id,
        "area": area_nombre,
        "fecha": fecha_iso,
        "duracion_min": int(duracion_min),
        "cantidad": cantidad,
        "unidad": unidad,
        "progreso_semana": area_prog,
    }


async def progreso_areas(
    db_path: Path,
    tz: ZoneInfo,
    semana_fecha: str | None = None,
) -> dict[str, Any]:
    """Calcula horas hechas vs meta semanal (lunes a domingo) y déficit por área."""
    ref = date.fromisoformat(semana_fecha) if semana_fecha else date.fromisoformat(today_local_iso(tz))
    lunes = ref - timedelta(days=ref.weekday())
    domingo = lunes + timedelta(days=6)

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            SELECT a.nombre, a.horas_semana_meta, a.prioridad,
                   COALESCE(SUM(s.duracion_min), 0) AS total_min
            FROM areas a
            LEFT JOIN sesiones s
                ON s.area_id = a.id
               AND s.fecha >= ? AND s.fecha <= ?
            WHERE a.activo = 1
            GROUP BY a.id, a.nombre, a.horas_semana_meta, a.prioridad
            ORDER BY a.prioridad ASC
            """,
            (lunes.isoformat(), domingo.isoformat()),
        )
        rows = await cur.fetchall()

    areas = []
    for r in rows:
        hechas_h = round(r["total_min"] / 60, 2)
        meta_h = float(r["horas_semana_meta"])
        deficit_h = round(max(0.0, meta_h - hechas_h), 2)
        areas.append(
            {
                "area": r["nombre"],
                "horas_hechas": hechas_h,
                "meta_horas": meta_h,
                "deficit_horas": deficit_h,
                "prioridad": r["prioridad"],
            }
        )

    areas.sort(key=lambda x: (-x["deficit_horas"], x["prioridad"]))
    return {
        "desde": lunes.isoformat(),
        "hasta": domingo.isoformat(),
        "areas": areas,
    }


async def iniciar_foco(db_path: Path, area: str, nota: str | None = None) -> dict[str, Any]:
    """Inicia un temporizador de modo foco en un área."""
    async with get_db(db_path) as db:
        cur = await db.execute(
            "SELECT f.inicio_utc, a.nombre FROM foco_activo f JOIN areas a ON a.id = f.area_id WHERE f.id = 1"
        )
        existente = await cur.fetchone()
        if existente:
            raise ValueError(
                f"Ya tienes un foco activo en '{existente['nombre']}' desde {existente['inicio_utc']}. "
                "Termínalo antes de iniciar otro."
            )

        area_id, area_nombre = await _resolve_area(db, area)
        ahora = now_utc_iso()
        await db.execute(
            "INSERT INTO foco_activo (id, area_id, inicio_utc, nota) VALUES (1, ?, ?, ?)",
            (area_id, ahora, nota.strip() if nota else None),
        )
        await db.commit()

    return {"area": area_nombre, "inicio_utc": ahora, "nota": nota}


async def terminar_foco(
    db_path: Path,
    tz: ZoneInfo,
    cantidad: float | None = None,
    unidad: str | None = None,
    nota: str | None = None,
) -> dict[str, Any]:
    """Finaliza el modo foco activo, calcula minutos transcurridos y guarda la sesión."""
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            SELECT f.inicio_utc, f.nota, a.nombre AS area
            FROM foco_activo f
            JOIN areas a ON a.id = f.area_id
            WHERE f.id = 1
            """
        )
        row = await cur.fetchone()
        if not row:
            raise ValueError("No tienes ningún modo foco activo en este momento.")

        inicio = datetime.fromisoformat(row["inicio_utc"])
        ahora = datetime.now(timezone.utc)
        minutos = max(1, round((ahora - inicio).total_seconds() / 60))
        nota_final = nota or row["nota"]
        area_nombre = str(row["area"])

        await db.execute("DELETE FROM foco_activo WHERE id = 1")
        await db.commit()

    return await registrar_sesion(
        db_path=db_path,
        tz=tz,
        area=area_nombre,
        duracion_min=minutos,
        nota=nota_final,
        cantidad=cantidad,
        unidad=unidad,
    )
