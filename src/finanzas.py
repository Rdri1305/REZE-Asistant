"""Lógica determinista de finanzas (SQLite) para REZE."""

from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.db import get_db, now_utc_iso, today_local_iso


def _to_soles(cents: int) -> float:
    return round(cents / 100, 2)


def _validate_date(fecha: str | None, tz: ZoneInfo) -> str:
    if not fecha:
        return today_local_iso(tz)
    date.fromisoformat(fecha)
    return fecha


async def _resolve_categoria(db, nombre: str, tipo: str) -> tuple[int, str, bool]:
    """Busca una categoría por nombre y tipo; si no existe, usa la categoría por defecto."""
    cursor = await db.execute(
        """
        SELECT id, nombre FROM categorias
        WHERE LOWER(nombre) = LOWER(?) AND tipo = ? AND activo = 1
        """,
        (nombre.strip(), tipo),
    )
    row = await cursor.fetchone()
    if row:
        return int(row["id"]), str(row["nombre"]), False

    fallback = "Otros" if tipo == "gasto" else "Otros ingresos"
    cursor = await db.execute(
        "SELECT id, nombre FROM categorias WHERE nombre = ? AND tipo = ?",
        (fallback, tipo),
    )
    fb_row = await cursor.fetchone()
    if not fb_row:
        raise ValueError(f"No existe la categoría '{nombre}' ni el respaldo '{fallback}'.")
    return int(fb_row["id"]), str(fb_row["nombre"]), True


async def registrar_transaccion(
    db_path: Path,
    tz: ZoneInfo,
    tipo: str,
    monto: float,
    categoria: str,
    concepto: str,
    fecha: str | None = None,
    razon: str | None = None,
    metodo_pago: str | None = None,
    mensaje_original: str = "",
) -> dict[str, Any]:
    """Registra un gasto o ingreso validado en la base de datos."""
    if tipo not in ("gasto", "ingreso"):
        raise ValueError("El tipo debe ser 'gasto' o 'ingreso'.")
    if monto <= 0:
        raise ValueError("El monto debe ser mayor a 0.")
    concepto_limpio = concepto.strip()
    if not concepto_limpio:
        raise ValueError("El concepto no puede estar vacío.")

    monto_cent = round(monto * 100)
    if monto_cent <= 0:
        raise ValueError("El monto es demasiado pequeño.")

    fecha_iso = _validate_date(fecha, tz)
    ahora = now_utc_iso()

    async with get_db(db_path) as db:
        cat_id, cat_nombre, usada_fallback = await _resolve_categoria(db, categoria, tipo)
        cursor = await db.execute(
            """
            INSERT INTO transacciones (
                fecha, monto_cent, tipo, categoria_id, concepto,
                razon, metodo_pago, mensaje_original, creado_en, actualizado_en
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fecha_iso,
                monto_cent,
                tipo,
                cat_id,
                concepto_limpio,
                razon.strip() if razon else None,
                metodo_pago.strip() if metodo_pago else None,
                mensaje_original,
                ahora,
                ahora,
            ),
        )
        await db.commit()
        tx_id = cursor.lastrowid

    return {
        "id": tx_id,
        "fecha": fecha_iso,
        "tipo": tipo,
        "monto_soles": _to_soles(monto_cent),
        "categoria": cat_nombre,
        "categoria_fallback": usada_fallback,
        "concepto": concepto_limpio,
        "razon": razon,
        "metodo_pago": metodo_pago,
    }


async def editar_transaccion(
    db_path: Path,
    tx_id: int,
    monto: float | None = None,
    categoria: str | None = None,
    concepto: str | None = None,
    fecha: str | None = None,
    razon: str | None = None,
    metodo_pago: str | None = None,
) -> dict[str, Any]:
    """Edita campos de una transacción existente y devuelve el antes y después."""
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            SELECT t.*, c.nombre AS categoria_nombre
            FROM transacciones t
            JOIN categorias c ON c.id = t.categoria_id
            WHERE t.id = ? AND t.eliminado = 0
            """,
            (tx_id,),
        )
        row = await cursor.fetchone()
        if not row:
            raise ValueError(f"No encontré una transacción activa con ID {tx_id}.")

        antes = {
            "id": row["id"],
            "fecha": row["fecha"],
            "tipo": row["tipo"],
            "monto_soles": _to_soles(row["monto_cent"]),
            "categoria": row["categoria_nombre"],
            "concepto": row["concepto"],
            "razon": row["razon"],
            "metodo_pago": row["metodo_pago"],
        }

        nuevo_monto_cent = row["monto_cent"]
        if monto is not None:
            if monto <= 0:
                raise ValueError("El monto debe ser mayor a 0.")
            nuevo_monto_cent = round(monto * 100)

        nuevo_cat_id = row["categoria_id"]
        nuevo_cat_nombre = row["categoria_nombre"]
        if categoria is not None:
            nuevo_cat_id, nuevo_cat_nombre, _ = await _resolve_categoria(db, categoria, row["tipo"])

        nueva_fecha = row["fecha"]
        if fecha is not None:
            date.fromisoformat(fecha)
            nueva_fecha = fecha

        nuevo_concepto = concepto.strip() if concepto is not None else row["concepto"]
        nueva_razon = razon.strip() if razon is not None else row["razon"]
        nuevo_metodo = metodo_pago.strip() if metodo_pago is not None else row["metodo_pago"]

        await db.execute(
            """
            UPDATE transacciones
            SET fecha = ?, monto_cent = ?, categoria_id = ?, concepto = ?,
                razon = ?, metodo_pago = ?, actualizado_en = ?
            WHERE id = ?
            """,
            (
                nueva_fecha,
                nuevo_monto_cent,
                nuevo_cat_id,
                nuevo_concepto,
                nueva_razon,
                nuevo_metodo,
                now_utc_iso(),
                tx_id,
            ),
        )
        await db.commit()

    despues = {
        "id": tx_id,
        "fecha": nueva_fecha,
        "tipo": row["tipo"],
        "monto_soles": _to_soles(nuevo_monto_cent),
        "categoria": nuevo_cat_nombre,
        "concepto": nuevo_concepto,
        "razon": nueva_razon,
        "metodo_pago": nuevo_metodo,
    }
    return {"antes": antes, "despues": despues}


async def eliminar_transaccion(db_path: Path, tx_id: int) -> dict[str, Any]:
    """Realiza un borrado lógico (eliminado = 1) de una transacción."""
    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            SELECT t.id, t.fecha, t.tipo, t.monto_cent, t.concepto, c.nombre AS categoria
            FROM transacciones t
            JOIN categorias c ON c.id = t.categoria_id
            WHERE t.id = ? AND t.eliminado = 0
            """,
            (tx_id,),
        )
        row = await cursor.fetchone()
        if not row:
            raise ValueError(f"No encontré una transacción activa con ID {tx_id}.")

        await db.execute(
            "UPDATE transacciones SET eliminado = 1, actualizado_en = ? WHERE id = ?",
            (now_utc_iso(), tx_id),
        )
        await db.commit()

    return {
        "eliminado": True,
        "id": row["id"],
        "fecha": row["fecha"],
        "tipo": row["tipo"],
        "monto_soles": _to_soles(row["monto_cent"]),
        "categoria": row["categoria"],
        "concepto": row["concepto"],
    }


async def consultar_finanzas(
    db_path: Path,
    desde: str,
    hasta: str,
    categoria: str | None = None,
    tipo: str | None = None,
) -> dict[str, Any]:
    """Calcula totales exactos y desglose por categoría mediante SQL."""
    date.fromisoformat(desde)
    date.fromisoformat(hasta)

    filtros = ["t.eliminado = 0", "t.fecha >= ?", "t.fecha <= ?"]
    params: list[Any] = [desde, hasta]

    if categoria:
        filtros.append("LOWER(c.nombre) = LOWER(?)")
        params.append(categoria.strip())
    if tipo in ("gasto", "ingreso"):
        filtros.append("t.tipo = ?")
        params.append(tipo)

    where_sql = " AND ".join(filtros)

    async with get_db(db_path) as db:
        cursor = await db.execute(
            f"""
            SELECT t.tipo, c.nombre AS categoria, SUM(t.monto_cent) AS total_cent, COUNT(*) AS cantidad
            FROM transacciones t
            JOIN categorias c ON c.id = t.categoria_id
            WHERE {where_sql}
            GROUP BY t.tipo, c.nombre
            ORDER BY total_cent DESC
            """,
            params,
        )
        rows = await cursor.fetchall()

    total_ingresos_cent = 0
    total_gastos_cent = 0
    desglose_gastos: list[dict[str, Any]] = []
    desglose_ingresos: list[dict[str, Any]] = []

    for r in rows:
        item = {
            "categoria": r["categoria"],
            "total_soles": _to_soles(r["total_cent"]),
            "cantidad": r["cantidad"],
        }
        if r["tipo"] == "ingreso":
            total_ingresos_cent += r["total_cent"]
            desglose_ingresos.append(item)
        else:
            total_gastos_cent += r["total_cent"]
            desglose_gastos.append(item)

    return {
        "desde": desde,
        "hasta": hasta,
        "total_ingresos_soles": _to_soles(total_ingresos_cent),
        "total_gastos_soles": _to_soles(total_gastos_cent),
        "balance_soles": _to_soles(total_ingresos_cent - total_gastos_cent),
        "gastos_por_categoria": desglose_gastos,
        "ingresos_por_categoria": desglose_ingresos,
    }


async def listar_transacciones(
    db_path: Path,
    desde: str,
    hasta: str,
    categoria: str | None = None,
    limite: int = 20,
) -> list[dict[str, Any]]:
    """Lista las transacciones activas en un rango de fechas."""
    date.fromisoformat(desde)
    date.fromisoformat(hasta)

    filtros = ["t.eliminado = 0", "t.fecha >= ?", "t.fecha <= ?"]
    params: list[Any] = [desde, hasta]

    if categoria:
        filtros.append("LOWER(c.nombre) = LOWER(?)")
        params.append(categoria.strip())

    params.append(max(1, min(limite, 50)))
    where_sql = " AND ".join(filtros)

    async with get_db(db_path) as db:
        cursor = await db.execute(
            f"""
            SELECT t.id, t.fecha, t.tipo, t.monto_cent, c.nombre AS categoria,
                   t.concepto, t.razon, t.metodo_pago
            FROM transacciones t
            JOIN categorias c ON c.id = t.categoria_id
            WHERE {where_sql}
            ORDER BY t.fecha DESC, t.id DESC
            LIMIT ?
            """,
            params,
        )
        rows = await cursor.fetchall()

    return [
        {
            "id": r["id"],
            "fecha": r["fecha"],
            "tipo": r["tipo"],
            "monto_soles": _to_soles(r["monto_cent"]),
            "categoria": r["categoria"],
            "concepto": r["concepto"],
            "razon": r["razon"],
            "metodo_pago": r["metodo_pago"],
        }
        for r in rows
    ]


async def definir_presupuesto(
    db_path: Path,
    categoria: str,
    limite: float,
) -> dict[str, Any]:
    """Define o actualiza un presupuesto mensual (en soles) para una categoría de gasto."""
    if limite <= 0:
        raise ValueError("El límite debe ser mayor a 0.")
    limite_cent = round(limite * 100)

    async with get_db(db_path) as db:
        cat_id, cat_nombre, fallback = await _resolve_categoria(db, categoria, "gasto")
        if fallback and categoria.strip().lower() != cat_nombre.lower():
            raise ValueError(f"No encontré la categoría de gasto '{categoria}'.")

        await db.execute(
            """
            INSERT INTO presupuestos (categoria_id, limite_cent, activo)
            VALUES (?, ?, 1)
            ON CONFLICT(categoria_id) DO UPDATE SET limite_cent = excluded.limite_cent, activo = 1
            """,
            (cat_id, limite_cent),
        )
        await db.commit()

    return {"categoria": cat_nombre, "limite_soles": _to_soles(limite_cent)}


async def estado_presupuestos(
    db_path: Path,
    tz: ZoneInfo,
    mes: str | None = None,
) -> list[dict[str, Any]]:
    """Calcula el consumo del mes frente a cada presupuesto configurado."""
    import calendar

    mes_str = mes or today_local_iso(tz)[:7]
    anio, num_mes = map(int, mes_str.split("-"))
    ultimo_dia = calendar.monthrange(anio, num_mes)[1]
    desde = f"{mes_str}-01"
    hasta = f"{mes_str}-{ultimo_dia:02d}"

    async with get_db(db_path) as db:
        cursor = await db.execute(
            """
            SELECT c.nombre AS categoria, p.limite_cent,
                   COALESCE(SUM(t.monto_cent), 0) AS gastado_cent
            FROM presupuestos p
            JOIN categorias c ON c.id = p.categoria_id
            LEFT JOIN transacciones t
                ON t.categoria_id = p.categoria_id
               AND t.tipo = 'gasto'
               AND t.eliminado = 0
               AND t.fecha >= ? AND t.fecha <= ?
            WHERE p.activo = 1
            GROUP BY p.categoria_id, c.nombre, p.limite_cent
            ORDER BY gastado_cent DESC
            """,
            (desde, hasta),
        )
        rows = await cursor.fetchall()

    res = []
    for r in rows:
        pct = round((r["gastado_cent"] / r["limite_cent"]) * 100, 1)
        res.append(
            {
                "categoria": r["categoria"],
                "gastado_soles": _to_soles(r["gastado_cent"]),
                "limite_soles": _to_soles(r["limite_cent"]),
                "porcentaje": pct,
                "alerta": pct >= 80.0,
            }
        )
    return res


async def exportar_csv(
    db_path: Path,
    desde: str | None = None,
    hasta: str | None = None,
) -> str:
    """Exporta las transacciones activas en formato CSV."""
    import csv
    import io

    filtros = ["t.eliminado = 0"]
    params: list[Any] = []
    if desde:
        date.fromisoformat(desde)
        filtros.append("t.fecha >= ?")
        params.append(desde)
    if hasta:
        date.fromisoformat(hasta)
        filtros.append("t.fecha <= ?")
        params.append(hasta)

    where_sql = " AND ".join(filtros)
    async with get_db(db_path) as db:
        cursor = await db.execute(
            f"""
            SELECT t.id, t.fecha, t.tipo, t.monto_cent, c.nombre AS categoria,
                   t.concepto, t.razon, t.metodo_pago
            FROM transacciones t
            JOIN categorias c ON c.id = t.categoria_id
            WHERE {where_sql}
            ORDER BY t.fecha DESC, t.id DESC
            """,
            params,
        )
        rows = await cursor.fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "fecha", "tipo", "monto_soles", "categoria", "concepto", "razon", "metodo_pago"])
    for r in rows:
        writer.writerow(
            [
                r["id"],
                r["fecha"],
                r["tipo"],
                f"{_to_soles(r['monto_cent']):.2f}",
                r["categoria"],
                r["concepto"],
                r["razon"] or "",
                r["metodo_pago"] or "",
            ]
        )
    return buf.getvalue()


async def cerrar_mes(
    db_path: Path,
    tz: ZoneInfo,
    mes: str | None = None,
    analisis_ia: str | None = None,
) -> dict[str, Any]:
    """Calcula y guarda el cierre mensual exacto en `resumenes_mensuales`."""
    import calendar
    import json

    mes_str = mes or today_local_iso(tz)[:7]
    anio, num_mes = map(int, mes_str.split("-"))
    ultimo_dia = calendar.monthrange(anio, num_mes)[1]
    desde = f"{mes_str}-01"
    hasta = f"{mes_str}-{ultimo_dia:02d}"

    res = await consultar_finanzas(db_path, desde, hasta)
    ing_cent = round(res["total_ingresos_soles"] * 100)
    gas_cent = round(res["total_gastos_soles"] * 100)
    bal_cent = ing_cent - gas_cent

    por_cat_cent = {
        item["categoria"]: round(item["total_soles"] * 100)
        for item in res["gastos_por_categoria"]
    }

    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO resumenes_mensuales (
                mes, total_ingresos_cent, total_gastos_cent, balance_cent,
                por_categoria, analisis_ia, generado_en
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(mes) DO UPDATE SET
                total_ingresos_cent = excluded.total_ingresos_cent,
                total_gastos_cent = excluded.total_gastos_cent,
                balance_cent = excluded.balance_cent,
                por_categoria = excluded.por_categoria,
                analisis_ia = COALESCE(excluded.analisis_ia, resumenes_mensuales.analisis_ia),
                generado_en = excluded.generado_en
            """,
            (
                mes_str,
                ing_cent,
                gas_cent,
                bal_cent,
                json.dumps(por_cat_cent, ensure_ascii=False),
                analisis_ia,
                now_utc_iso(),
            ),
        )
        await db.commit()

    return {
        "mes": mes_str,
        **res,
        "guardado": True,
    }


async def resumen_semanal(db_path: Path, tz: ZoneInfo) -> dict[str, Any]:
    """Calcula totales y lista de movimientos de los últimos 7 días (sin IA)."""
    from datetime import timedelta

    hoy = date.fromisoformat(today_local_iso(tz))
    hace_7 = (hoy - timedelta(days=6)).isoformat()
    hoy_iso = hoy.isoformat()

    totales = await consultar_finanzas(db_path, hace_7, hoy_iso)
    movimientos = await listar_transacciones(db_path, hace_7, hoy_iso, limite=50)
    return {
        **totales,
        "movimientos": movimientos,
    }
