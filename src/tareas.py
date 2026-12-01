"""Lógica determinista de tareas y prioridades para REZE."""

from datetime import date, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.db import get_db, now_utc_iso, today_local_iso


def _validate_date_opt(fecha: str | None) -> str | None:
    if not fecha:
        return None
    date.fromisoformat(fecha)
    return fecha


async def _marcar_vencidas(db, hoy_iso: str) -> None:
    """Marca como vencidas (fue_vencida=1) las tareas pendientes cuya fecha límite ya pasó."""
    await db.execute(
        """
        UPDATE tareas
        SET fue_vencida = 1,
            fecha_limite_original = COALESCE(fecha_limite_original, fecha_limite)
        WHERE estado IN ('pendiente', 'en_progreso')
          AND fecha_limite IS NOT NULL
          AND fecha_limite < ?
          AND fue_vencida = 0
        """,
        (hoy_iso,),
    )


async def crear_tarea(
    db_path: Path,
    tz: ZoneInfo,
    titulo: str,
    tipo: str = "personal",
    fecha_limite: str | None = None,
    duracion_min: int | None = None,
    es_grupal: bool = False,
    descripcion: str | None = None,
    cada_dias: int | None = None,
) -> dict[str, Any]:
    """Crea una tarea y señala si supera 2 h o si es grupal."""
    titulo_limpio = titulo.strip()
    if not titulo_limpio:
        raise ValueError("El título de la tarea no puede estar vacío.")
    if tipo not in ("universidad", "proyecto", "personal"):
        raise ValueError("El tipo debe ser 'universidad', 'proyecto' o 'personal'.")
    if duracion_min is not None and duracion_min <= 0:
        raise ValueError("La duración debe ser mayor a 0 minutos.")
    if cada_dias is not None and cada_dias <= 0:
        raise ValueError("La recurrencia (cada_dias) debe ser mayor a 0.")

    fecha_iso = _validate_date_opt(fecha_limite)
    hoy_iso = today_local_iso(tz)
    fue_vencida = 1 if (fecha_iso and fecha_iso < hoy_iso) else 0
    ahora = now_utc_iso()

    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO tareas (
                titulo, descripcion, tipo, es_grupal, duracion_min,
                fecha_limite, fecha_limite_original, fue_vencida,
                estado, cada_dias, creado_en
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pendiente', ?, ?)
            """,
            (
                titulo_limpio,
                descripcion.strip() if descripcion else None,
                tipo,
                1 if es_grupal else 0,
                duracion_min,
                fecha_iso,
                fecha_iso,
                fue_vencida,
                cada_dias,
                ahora,
            ),
        )
        await db.commit()
        tarea_id = cursor.lastrowid

    return {
        "id": tarea_id,
        "titulo": titulo_limpio,
        "tipo": tipo,
        "fecha_limite": fecha_iso,
        "duracion_min": duracion_min,
        "es_grupal": es_grupal,
        "cada_dias": cada_dias,
        "vencida": bool(fue_vencida),
        "sugerir_division": bool(duracion_min and duracion_min > 120),
    }


async def listar_tareas(
    db_path: Path,
    tz: ZoneInfo,
    estado: str | None = "pendiente",
    tipo: str | None = None,
) -> list[dict[str, Any]]:
    """Lista tareas ordenadas por prioridad: vencidas -> fecha límite -> más cortas -> más antiguas."""
    hoy_iso = today_local_iso(tz)
    filtros = []
    params: list[Any] = []

    if estado:
        if estado == "activas":
            filtros.append("estado IN ('pendiente', 'en_progreso')")
        else:
            filtros.append("estado = ?")
            params.append(estado)
    if tipo in ("universidad", "proyecto", "personal"):
        filtros.append("tipo = ?")
        params.append(tipo)

    where_sql = f"WHERE {' AND '.join(filtros)}" if filtros else ""

    async with get_db(db_path) as db:
        await _marcar_vencidas(db, hoy_iso)
        await db.commit()

        cursor = await db.execute(
            f"""
            SELECT id, titulo, descripcion, tipo, es_grupal, duracion_min,
                   fecha_limite, fecha_limite_original, fue_vencida, estado,
                   cada_dias, creado_en, completado_en
            FROM tareas
            {where_sql}
            ORDER BY
                fue_vencida DESC,
                CASE WHEN fecha_limite IS NULL THEN 1 ELSE 0 END ASC,
                fecha_limite ASC,
                CASE WHEN duracion_min IS NULL THEN 1 ELSE 0 END ASC,
                duracion_min ASC,
                creado_en ASC,
                id ASC
            """,
            params,
        )
        rows = await cursor.fetchall()

    return [
        {
            "id": r["id"],
            "titulo": r["titulo"],
            "descripcion": r["descripcion"],
            "tipo": r["tipo"],
            "es_grupal": bool(r["es_grupal"]),
            "duracion_min": r["duracion_min"],
            "fecha_limite": r["fecha_limite"],
            "fecha_limite_original": r["fecha_limite_original"],
            "vencida": bool(r["fue_vencida"]),
            "estado": r["estado"],
            "cada_dias": r["cada_dias"],
        }
        for r in rows
    ]


async def actualizar_tarea(
    db_path: Path,
    tz: ZoneInfo,
    tarea_id: int,
    estado: str | None = None,
    fecha_limite: str | None = None,
    duracion_min: int | None = None,
    titulo: str | None = None,
) -> dict[str, Any]:
    """Actualiza una tarea; preserva fue_vencida y genera la siguiente si es recurrente."""
    if estado and estado not in ("pendiente", "en_progreso", "completada", "descartada"):
        raise ValueError("Estado inválido.")
    if duracion_min is not None and duracion_min <= 0:
        raise ValueError("La duración debe ser mayor a 0.")

    nueva_fecha = _validate_date_opt(fecha_limite)
    hoy_iso = today_local_iso(tz)

    async with get_db(db_path) as db:
        await _marcar_vencidas(db, hoy_iso)
        cursor = await db.execute("SELECT * FROM tareas WHERE id = ?", (tarea_id,))
        row = await cursor.fetchone()
        if not row:
            raise ValueError(f"No encontré una tarea con ID {tarea_id}.")

        nuevo_estado = estado or row["estado"]
        fecha_final = nueva_fecha if fecha_limite is not None else row["fecha_limite"]
        dur_final = duracion_min if duracion_min is not None else row["duracion_min"]
        titulo_final = titulo.strip() if titulo else row["titulo"]

        fue_vencida = row["fue_vencida"]
        if fecha_final and fecha_final < hoy_iso and nuevo_estado in ("pendiente", "en_progreso"):
            fue_vencida = 1

        completado_en = now_utc_iso() if nuevo_estado == "completada" else row["completado_en"]

        await db.execute(
            """
            UPDATE tareas
            SET titulo = ?, estado = ?, fecha_limite = ?, duracion_min = ?,
                fue_vencida = ?, completado_en = ?
            WHERE id = ?
            """,
            (titulo_final, nuevo_estado, fecha_final, dur_final, fue_vencida, completado_en, tarea_id),
        )

        siguiente_id = None
        siguiente_fecha = None
        if nuevo_estado == "completada" and row["cada_dias"] and row["estado"] != "completada":
            base_date = date.fromisoformat(hoy_iso)
            siguiente_fecha = (base_date + timedelta(days=int(row["cada_dias"]))).isoformat()
            cur_next = await db.execute(
                """
                INSERT INTO tareas (
                    titulo, descripcion, tipo, es_grupal, duracion_min,
                    fecha_limite, fecha_limite_original, fue_vencida,
                    estado, cada_dias, creado_en
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'pendiente', ?, ?)
                """,
                (
                    titulo_final,
                    row["descripcion"],
                    row["tipo"],
                    row["es_grupal"],
                    dur_final,
                    siguiente_fecha,
                    siguiente_fecha,
                    row["cada_dias"],
                    now_utc_iso(),
                ),
            )
            siguiente_id = cur_next.lastrowid

        await db.commit()

    return {
        "id": tarea_id,
        "titulo": titulo_final,
        "estado": nuevo_estado,
        "fecha_limite": fecha_final,
        "duracion_min": dur_final,
        "vencida": bool(fue_vencida),
        "siguiente_tarea_id": siguiente_id,
        "siguiente_fecha": siguiente_fecha,
    }


async def eliminar_tarea(
    db_path: Path,
    tz: ZoneInfo,
    tarea_id: int,
    confirmado: bool = False,
) -> dict[str, Any]:
    """Descarta una tarea; si está vencida exige confirmación explícita."""
    hoy_iso = today_local_iso(tz)
    async with get_db(db_path) as db:
        await _marcar_vencidas(db, hoy_iso)
        cursor = await db.execute("SELECT * FROM tareas WHERE id = ?", (tarea_id,))
        row = await cursor.fetchone()
        if not row:
            raise ValueError(f"No encontré una tarea con ID {tarea_id}.")

        if row["fue_vencida"] and not confirmado:
            await db.commit()
            return {
                "eliminada": False,
                "requiere_confirmacion": True,
                "id": tarea_id,
                "titulo": row["titulo"],
                "mensaje": "Esta tarea está vencida. Confirma explícitamente si deseas olvidarla.",
            }

        await db.execute("UPDATE tareas SET estado = 'descartada' WHERE id = ?", (tarea_id,))
        await db.commit()

    return {"eliminada": True, "requiere_confirmacion": False, "id": tarea_id, "titulo": row["titulo"]}
