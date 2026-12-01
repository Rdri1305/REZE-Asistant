"""Lógica determinista de lista de compras y recordatorios recurrentes para REZE."""

from datetime import date, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.db import get_db, now_utc_iso, today_local_iso
from src import finanzas


def _to_soles(cents: int | None) -> float | None:
    return round(cents / 100, 2) if cents is not None else None


async def anotar_compra(
    db_path: Path,
    tz: ZoneInfo,
    producto: str,
    precio_estimado: float | None = None,
    categoria: str | None = None,
    nota: str | None = None,
    cada_dias: int | None = None,
    proxima_fecha: str | None = None,
) -> dict[str, Any]:
    """Agrega un producto a la lista de compras, opcionalmente recurrente."""
    nombre = producto.strip()
    if not nombre:
        raise ValueError("El nombre del producto no puede estar vacío.")
    if precio_estimado is not None and precio_estimado <= 0:
        raise ValueError("El precio estimado debe ser mayor a 0.")
    if cada_dias is not None and cada_dias <= 0:
        raise ValueError("cada_dias debe ser mayor a 0.")

    if proxima_fecha:
        date.fromisoformat(proxima_fecha)
    elif cada_dias:
        proxima_fecha = (date.fromisoformat(today_local_iso(tz)) + timedelta(days=cada_dias)).isoformat()

    precio_cent = round(precio_estimado * 100) if precio_estimado is not None else None

    async with get_db(db_path) as db:
        cat_id = None
        cat_nombre = None
        if categoria:
            cat_id, cat_nombre, _ = await finanzas._resolve_categoria(db, categoria, "gasto")

        cursor = await db.execute(
            """
            INSERT INTO lista_compras (
                producto, precio_estimado_cent, categoria_id, nota,
                estado, cada_dias, proxima_fecha, creado_en
            )
            VALUES (?, ?, ?, ?, 'pendiente', ?, ?, ?)
            """,
            (
                nombre,
                precio_cent,
                cat_id,
                nota.strip() if nota else None,
                cada_dias,
                proxima_fecha,
                now_utc_iso(),
            ),
        )
        await db.commit()
        item_id = cursor.lastrowid

    return {
        "id": item_id,
        "producto": nombre,
        "precio_estimado_soles": _to_soles(precio_cent),
        "categoria": cat_nombre,
        "cada_dias": cada_dias,
        "proxima_fecha": proxima_fecha,
    }


async def listar_compras(
    db_path: Path,
    estado: str = "pendiente",
) -> dict[str, Any]:
    """Lista compras pendientes o compradas junto con el total estimado."""
    if estado not in ("pendiente", "comprado"):
        raise ValueError("El estado debe ser 'pendiente' o 'comprado'.")

    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            SELECT lc.id, lc.producto, lc.precio_estimado_cent, c.nombre AS categoria,
                   lc.nota, lc.estado, lc.cada_dias, lc.proxima_fecha
            FROM lista_compras lc
            LEFT JOIN categorias c ON c.id = lc.categoria_id
            WHERE lc.estado = ?
            ORDER BY
                CASE WHEN lc.proxima_fecha IS NULL THEN 1 ELSE 0 END ASC,
                lc.proxima_fecha ASC,
                lc.id ASC
            """,
            (estado,),
        )
        rows = await cursor.fetchall()

    items = []
    total_cent = 0
    for r in rows:
        if r["precio_estimado_cent"]:
            total_cent += r["precio_estimado_cent"]
        items.append(
            {
                "id": r["id"],
                "producto": r["producto"],
                "precio_estimado_soles": _to_soles(r["precio_estimado_cent"]),
                "categoria": r["categoria"],
                "nota": r["nota"],
                "cada_dias": r["cada_dias"],
                "proxima_fecha": r["proxima_fecha"],
            }
        )

    return {
        "estado": estado,
        "items": items,
        "total_estimado_soles": _to_soles(total_cent),
    }


async def marcar_comprado(
    db_path: Path,
    tz: ZoneInfo,
    compra_id: int,
    precio_real: float | None = None,
    registrar_gasto: bool = True,
    categoria: str | None = None,
    mensaje_original: str = "",
) -> dict[str, Any]:
    """Marca un ítem como comprado, opcionalmente lo registra en transacciones y reprograma si es recurrente."""
    hoy_iso = today_local_iso(tz)
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            SELECT lc.*, c.nombre AS categoria_nombre
            FROM lista_compras lc
            LEFT JOIN categorias c ON c.id = lc.categoria_id
            WHERE lc.id = ? AND lc.estado = 'pendiente'
            """,
            (compra_id,),
        )
        row = await cursor.fetchone()
        if not row:
            raise ValueError(f"No encontré un ítem pendiente con ID {compra_id}.")

        await db.execute("UPDATE lista_compras SET estado = 'comprado' WHERE id = ?", (compra_id,))

        proximo_id = None
        proxima_fecha = None
        if row["cada_dias"]:
            proxima_fecha = (date.fromisoformat(hoy_iso) + timedelta(days=int(row["cada_dias"]))).isoformat()
            cur_next = await db.execute(
                """
                INSERT INTO lista_compras (
                    producto, precio_estimado_cent, categoria_id, nota,
                    estado, cada_dias, proxima_fecha, creado_en
                )
                VALUES (?, ?, ?, ?, 'pendiente', ?, ?, ?)
                """,
                (
                    row["producto"],
                    round(precio_real * 100) if precio_real is not None else row["precio_estimado_cent"],
                    row["categoria_id"],
                    row["nota"],
                    row["cada_dias"],
                    proxima_fecha,
                    now_utc_iso(),
                ),
            )
            proximo_id = cur_next.lastrowid

        await db.commit()

    monto_final = precio_real if precio_real is not None else _to_soles(row["precio_estimado_cent"])
    tx_registrada = None
    if registrar_gasto and monto_final and monto_final > 0:
        cat_final = categoria or row["categoria_nombre"] or "Otros"
        tx_registrada = await finanzas.registrar_transaccion(
            db_path=db_path,
            tz=tz,
            tipo="gasto",
            monto=float(monto_final),
            categoria=cat_final,
            concepto=row["producto"],
            razon=row["nota"],
            mensaje_original=mensaje_original,
        )

    return {
        "compra_id": compra_id,
        "producto": row["producto"],
        "transaccion": tx_registrada,
        "proximo_recordatorio_id": proximo_id,
        "proxima_fecha": proxima_fecha,
    }
