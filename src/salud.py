"""Lógica determinista de salud, mediciones, sueño, catálogo nutricional y gustitos."""

from datetime import date, datetime, timedelta
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.db import get_db, now_utc_iso, today_local_iso


_MOMENTOS_VALIDOS = ("desayuno", "almuerzo", "cena", "piqueo", "gustito")


def _hora_local(creado_en: str, tz: ZoneInfo) -> str:
    """Convierte un timestamp ISO UTC a hora local HH:MM."""
    try:
        return datetime.fromisoformat(creado_en).astimezone(tz).strftime("%H:%M")
    except ValueError:
        return ""


def _row_to_comida(row: Any, tz: ZoneInfo) -> dict[str, Any]:
    """Serializa una fila de registro_comidas con hora local."""
    return {
        "id": row["id"],
        "fecha": row["fecha"],
        "hora": _hora_local(row["creado_en"], tz),
        "momento": row["momento"],
        "descripcion": row["descripcion"],
        "kcal": round(float(row["kcal"]), 0),
        "proteina_g": round(float(row["proteina_g"]), 1),
        "es_gustito": bool(row["es_gustito"]),
    }


def calcular_grasa_navy(
    cintura_cm: float,
    cuello_cm: float,
    altura_cm: float,
) -> float:
    """Calcula % de grasa corporal aproximado (fórmula US Navy para hombre)."""
    if cintura_cm <= cuello_cm:
        raise ValueError("La cintura debe ser mayor que el cuello.")
    if altura_cm <= 0:
        raise ValueError("La altura debe ser mayor a 0.")
    denom = 1.0324 - 0.19077 * math.log10(cintura_cm - cuello_cm) + 0.15456 * math.log10(altura_cm)
    pct = 495.0 / denom - 450.0
    return round(max(2.0, min(pct, 60.0)), 1)


async def registrar_medicion(
    db_path: Path,
    tz: ZoneInfo,
    peso_kg: float,
    cintura_cm: float | None = None,
    cuello_cm: float | None = None,
    altura_cm: float | None = None,
    porcentaje_grasa: float | None = None,
    nota: str | None = None,
    fecha: str | None = None,
) -> dict[str, Any]:
    """Guarda una medición histórica y compara contra la medición anterior e inicial."""
    if peso_kg <= 0:
        raise ValueError("El peso debe ser mayor a 0.")
    fecha_iso = fecha or today_local_iso(tz)
    date.fromisoformat(fecha_iso)

    grasa = porcentaje_grasa
    if grasa is None and cintura_cm and cuello_cm and altura_cm:
        grasa = calcular_grasa_navy(cintura_cm, cuello_cm, altura_cm)

    async with get_db(db_path) as db:
        cur_prev = await db.execute(
            "SELECT peso_kg, porcentaje_grasa FROM mediciones ORDER BY fecha DESC, id DESC LIMIT 1"
        )
        prev = await cur_prev.fetchone()

        cur_init = await db.execute(
            "SELECT peso_kg, porcentaje_grasa FROM mediciones ORDER BY fecha ASC, id ASC LIMIT 1"
        )
        init = await cur_init.fetchone()

        cur = await db.execute(
            """
            INSERT INTO mediciones (
                fecha, peso_kg, cintura_cm, cuello_cm, altura_cm, porcentaje_grasa, nota, creado_en
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fecha_iso,
                round(peso_kg, 2),
                cintura_cm,
                cuello_cm,
                altura_cm,
                grasa,
                nota.strip() if nota else None,
                now_utc_iso(),
            ),
        )
        await db.commit()
        med_id = cur.lastrowid

    return {
        "id": med_id,
        "fecha": fecha_iso,
        "peso_kg": round(peso_kg, 2),
        "porcentaje_grasa": grasa,
        "delta_peso_anterior": round(peso_kg - prev["peso_kg"], 2) if prev else None,
        "delta_peso_inicial": round(peso_kg - init["peso_kg"], 2) if init else None,
        "delta_grasa_anterior": (
            round(grasa - prev["porcentaje_grasa"], 1)
            if (grasa is not None and prev and prev["porcentaje_grasa"] is not None)
            else None
        ),
    }


async def registrar_sueno(
    db_path: Path,
    tz: ZoneInfo,
    hora_dormir: str,
    hora_despertar: str,
    fecha: str | None = None,
) -> dict[str, Any]:
    """Registra hora de dormir y despertar (HH:MM) y detecta desvelo."""
    fecha_iso = fecha or today_local_iso(tz)
    date.fromisoformat(fecha_iso)

    h1, m1 = map(int, hora_dormir.split(":"))
    h2, m2 = map(int, hora_despertar.split(":"))
    min_dormir = h1 * 60 + m1
    min_despertar = h2 * 60 + m2
    if min_despertar <= min_dormir:
        min_despertar += 24 * 60
    horas = round((min_despertar - min_dormir) / 60, 2)
    desvelo = horas < 7.0 or (23 * 60 < min_dormir or min_dormir < 6 * 60)

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO registro_sueno (fecha, hora_dormir, hora_despertar, horas_sueno, creado_en)
            VALUES (?, ?, ?, ?, ?)
            """,
            (fecha_iso, hora_dormir, hora_despertar, horas, now_utc_iso()),
        )
        await db.commit()
        rec_id = cur.lastrowid

    return {
        "id": rec_id,
        "fecha": fecha_iso,
        "hora_dormir": hora_dormir,
        "hora_despertar": hora_despertar,
        "horas_sueno": horas,
        "desvelo": desvelo,
    }


async def agregar_alimento(
    db_path: Path,
    nombre: str,
    kcal: float,
    proteina_g: float = 0,
    carbos_g: float = 0,
    grasas_g: float = 0,
    unidad_base: str = "100g",
) -> dict[str, Any]:
    """Agrega o actualiza un ingrediente unitario en `alimentos`."""
    nom = nombre.strip()
    if not nom:
        raise ValueError("El nombre del alimento no puede estar vacío.")
    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO alimentos (nombre, unidad_base, kcal, proteina_g, carbos_g, grasas_g)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(nombre) DO UPDATE SET
                unidad_base = excluded.unidad_base,
                kcal = excluded.kcal,
                proteina_g = excluded.proteina_g,
                carbos_g = excluded.carbos_g,
                grasas_g = excluded.grasas_g
            """,
            (nom, unidad_base, kcal, proteina_g, carbos_g, grasas_g),
        )
        await db.commit()
    return {"nombre": nom, "unidad_base": unidad_base, "kcal": kcal, "proteina_g": proteina_g}


async def agregar_receta(
    db_path: Path,
    nombre: str,
    categoria: str,
    kcal: float,
    proteina_g: float = 0,
    carbos_g: float = 0,
    grasas_g: float = 0,
    es_gustito: bool = False,
    notas: str | None = None,
) -> dict[str, Any]:
    """Agrega o actualiza una receta/plato en `recetas`."""
    if categoria not in ("desayuno", "almuerzo", "cena", "piqueo", "postre", "gustito"):
        raise ValueError("Categoría de receta inválida.")
    nom = nombre.strip()
    if not nom:
        raise ValueError("El nombre de la receta no puede estar vacío.")
    gustito_flag = 1 if (es_gustito or categoria == "gustito") else 0

    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO recetas (nombre, categoria, kcal, proteina_g, carbos_g, grasas_g, es_gustito, notas)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(nombre) DO UPDATE SET
                categoria = excluded.categoria,
                kcal = excluded.kcal,
                proteina_g = excluded.proteina_g,
                carbos_g = excluded.carbos_g,
                grasas_g = excluded.grasas_g,
                es_gustito = excluded.es_gustito,
                notas = excluded.notas
            """,
            (nom, categoria, kcal, proteina_g, carbos_g, grasas_g, gustito_flag, notas),
        )
        await db.commit()
    return {"nombre": nom, "categoria": categoria, "kcal": kcal, "es_gustito": bool(gustito_flag)}


async def sugerir_comidas(
    db_path: Path,
    categoria: str,
    kcal_objetivo: float,
    limite: int = 3,
) -> list[dict[str, Any]]:
    """Sugiere recetas de una categoría ajustando la porción a las kcal disponibles."""
    if kcal_objetivo <= 0:
        return []
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            SELECT id, nombre, categoria, kcal, proteina_g, notas
            FROM recetas
            WHERE categoria = ? AND kcal > 0
            ORDER BY ABS(kcal - ?) ASC
            LIMIT ?
            """,
            (categoria, kcal_objetivo, limite),
        )
        rows = await cur.fetchall()

    return [
        {
            "id": r["id"],
            "nombre": r["nombre"],
            "kcal_base": r["kcal"],
            "proteina_base": r["proteina_g"],
            "porcion_sugerida": round(kcal_objetivo / r["kcal"], 2),
            "kcal_ajustada": round(kcal_objetivo, 0),
        }
        for r in rows
    ]


async def buscar_receta(db_path: Path, query: str) -> dict[str, Any]:
    """Busca recetas y alimentos por nombre para estimar kcal y macros."""
    patron = f"%{query.strip()}%"
    async with get_db(db_path) as db:
        cur_r = await db.execute(
            "SELECT nombre, categoria, kcal, proteina_g, es_gustito, notas FROM recetas WHERE LOWER(nombre) LIKE LOWER(?) LIMIT 5",
            (patron,),
        )
        recetas = [dict(r) for r in await cur_r.fetchall()]

        cur_a = await db.execute(
            "SELECT nombre, unidad_base, kcal, proteina_g FROM alimentos WHERE LOWER(nombre) LIKE LOWER(?) LIMIT 5",
            (patron,),
        )
        alimentos = [dict(a) for a in await cur_a.fetchall()]
    return {"recetas": recetas, "alimentos": alimentos}


async def registrar_comida(
    db_path: Path,
    tz: ZoneInfo,
    momento: str,
    descripcion: str,
    kcal: float,
    proteina_g: float = 0,
    carbos_g: float = 0,
    grasas_g: float = 0,
    es_gustito: bool = False,
    meta_kcal_dia: float = 2200,
    fecha: str | None = None,
) -> dict[str, Any]:
    """Registra una comida del día y calcula las calorías restantes."""
    if momento not in ("desayuno", "almuerzo", "cena", "piqueo", "gustito"):
        raise ValueError("Momento debe ser desayuno, almuerzo, cena, piqueo o gustito.")
    if kcal < 0:
        raise ValueError("Las calorías no pueden ser negativas.")
    fecha_iso = fecha or today_local_iso(tz)
    date.fromisoformat(fecha_iso)
    gustito_flag = 1 if (es_gustito or momento == "gustito") else 0

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO registro_comidas (
                fecha, momento, descripcion, kcal, proteina_g, carbos_g, grasas_g, es_gustito, creado_en
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (fecha_iso, momento, descripcion.strip(), kcal, proteina_g, carbos_g, grasas_g, gustito_flag, now_utc_iso()),
        )
        await db.commit()
        comida_id = cur.lastrowid

    resumen = await resumen_nutricion_hoy(db_path, tz, meta_kcal_dia=meta_kcal_dia, fecha=fecha_iso)
    return {"id": comida_id, "registrado": descripcion.strip(), "es_gustito": bool(gustito_flag), **resumen}


async def resumen_nutricion_hoy(
    db_path: Path,
    tz: ZoneInfo,
    meta_kcal_dia: float = 2200,
    fecha: str | None = None,
) -> dict[str, Any]:
    """Devuelve kcal y macros acumulados en el día, lista de comidas y restante."""
    fecha_iso = fecha or today_local_iso(tz)
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            SELECT COALESCE(SUM(kcal), 0) AS kcal,
                   COALESCE(SUM(proteina_g), 0) AS proteina_g,
                   COALESCE(SUM(carbos_g), 0) AS carbos_g,
                   COALESCE(SUM(grasas_g), 0) AS grasas_g,
                   COUNT(*) AS comidas
            FROM registro_comidas
            WHERE fecha = ? AND eliminado = 0
            """,
            (fecha_iso,),
        )
        row = await cur.fetchone()

        cur_lista = await db.execute(
            """
            SELECT id, fecha, momento, descripcion, kcal, proteina_g, es_gustito, creado_en
            FROM registro_comidas
            WHERE fecha = ? AND eliminado = 0
            ORDER BY id ASC
            """,
            (fecha_iso,),
        )
        comidas = [_row_to_comida(r, tz) for r in await cur_lista.fetchall()]

    total_kcal = round(float(row["kcal"]), 0)
    return {
        "fecha": fecha_iso,
        "comidas_registradas": int(row["comidas"]),
        "comidas": comidas,
        "total_kcal": total_kcal,
        "restante_kcal": round(meta_kcal_dia - total_kcal, 0),
        "proteina_g": round(float(row["proteina_g"]), 1),
        "carbos_g": round(float(row["carbos_g"]), 1),
        "grasas_g": round(float(row["grasas_g"]), 1),
    }


async def listar_comidas(
    db_path: Path,
    tz: ZoneInfo,
    fecha: str | None = None,
    query: str | None = None,
    limite: int = 20,
) -> dict[str, Any]:
    """Lista comidas de una fecha o busca en el historial cuándo se comió algo."""
    condiciones = ["eliminado = 0"]
    params: list[Any] = []

    if query and query.strip():
        condiciones.append("LOWER(descripcion) LIKE LOWER(?)")
        params.append(f"%{query.strip()}%")
    elif fecha:
        date.fromisoformat(fecha)
        condiciones.append("fecha = ?")
        params.append(fecha)
    else:
        fecha = today_local_iso(tz)
        condiciones.append("fecha = ?")
        params.append(fecha)

    where_sql = " AND ".join(condiciones)
    order_sql = "fecha DESC, id DESC" if (query and query.strip()) else "id ASC"
    params.append(max(1, min(limite, 50)))

    async with get_db(db_path) as db:
        cur = await db.execute(
            f"""
            SELECT id, fecha, momento, descripcion, kcal, proteina_g, es_gustito, creado_en
            FROM registro_comidas
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ?
            """,
            params,
        )
        items = [_row_to_comida(r, tz) for r in await cur.fetchall()]

    return {
        "fecha": fecha,
        "query": query.strip() if query else None,
        "total": len(items),
        "comidas": items,
    }


async def editar_comida(
    db_path: Path,
    comida_id: int,
    momento: str | None = None,
    descripcion: str | None = None,
    kcal: float | None = None,
    proteina_g: float | None = None,
    es_gustito: bool | None = None,
) -> dict[str, Any]:
    """Edita una comida registrada activa y devuelve el antes y después."""
    if momento is not None and momento not in _MOMENTOS_VALIDOS:
        raise ValueError("Momento debe ser desayuno, almuerzo, cena, piqueo o gustito.")
    if kcal is not None and kcal < 0:
        raise ValueError("Las calorías no pueden ser negativas.")

    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            SELECT id, fecha, momento, descripcion, kcal, proteina_g, es_gustito
            FROM registro_comidas
            WHERE id = ? AND eliminado = 0
            """,
            (comida_id,),
        )
        row = await cur.fetchone()
        if not row:
            raise ValueError(f"No encontré una comida activa con ID {comida_id}.")

        antes = {
            "id": row["id"],
            "fecha": row["fecha"],
            "momento": row["momento"],
            "descripcion": row["descripcion"],
            "kcal": round(float(row["kcal"]), 0),
            "proteina_g": round(float(row["proteina_g"]), 1),
            "es_gustito": bool(row["es_gustito"]),
        }

        nuevo_momento = momento if momento is not None else row["momento"]
        nueva_desc = descripcion.strip() if descripcion is not None else row["descripcion"]
        nueva_kcal = float(kcal) if kcal is not None else float(row["kcal"])
        nueva_prot = float(proteina_g) if proteina_g is not None else float(row["proteina_g"])
        nuevo_gustito = int(es_gustito) if es_gustito is not None else (1 if nuevo_momento == "gustito" else row["es_gustito"])

        await db.execute(
            """
            UPDATE registro_comidas
            SET momento = ?, descripcion = ?, kcal = ?, proteina_g = ?, es_gustito = ?
            WHERE id = ?
            """,
            (nuevo_momento, nueva_desc, nueva_kcal, nueva_prot, nuevo_gustito, comida_id),
        )
        await db.commit()

    despues = {
        "id": comida_id,
        "fecha": row["fecha"],
        "momento": nuevo_momento,
        "descripcion": nueva_desc,
        "kcal": round(nueva_kcal, 0),
        "proteina_g": round(nueva_prot, 1),
        "es_gustito": bool(nuevo_gustito),
    }
    return {"antes": antes, "despues": despues}


async def eliminar_comida(db_path: Path, comida_id: int) -> dict[str, Any]:
    """Realiza un borrado lógico (eliminado = 1) de una comida registrada."""
    async with get_db(db_path) as db:
        cur = await db.execute(
            """
            SELECT id, fecha, momento, descripcion, kcal, proteina_g
            FROM registro_comidas
            WHERE id = ? AND eliminado = 0
            """,
            (comida_id,),
        )
        row = await cur.fetchone()
        if not row:
            raise ValueError(f"No encontré una comida activa con ID {comida_id}.")

        await db.execute("UPDATE registro_comidas SET eliminado = 1 WHERE id = ?", (comida_id,))
        await db.commit()

    return {
        "eliminado": {
            "id": row["id"],
            "fecha": row["fecha"],
            "momento": row["momento"],
            "descripcion": row["descripcion"],
            "kcal": round(float(row["kcal"]), 0),
            "proteina_g": round(float(row["proteina_g"]), 1),
        }
    }


async def estado_gustitos(db_path: Path, tz: ZoneInfo) -> dict[str, Any]:
    """Cuenta gustitos de los últimos 7/30 días y días desde el último gustito."""
    hoy = date.fromisoformat(today_local_iso(tz))
    hace_7 = (hoy - timedelta(days=6)).isoformat()
    hace_30 = (hoy - timedelta(days=29)).isoformat()

    async with get_db(db_path) as db:
        cur_7 = await db.execute(
            "SELECT COUNT(*) AS c FROM registro_comidas WHERE es_gustito = 1 AND eliminado = 0 AND fecha >= ?",
            (hace_7,),
        )
        en_7 = int((await cur_7.fetchone())["c"])

        cur_30 = await db.execute(
            "SELECT COUNT(*) AS c FROM registro_comidas WHERE es_gustito = 1 AND eliminado = 0 AND fecha >= ?",
            (hace_30,),
        )
        en_30 = int((await cur_30.fetchone())["c"])

        cur_last = await db.execute(
            "SELECT fecha FROM registro_comidas WHERE es_gustito = 1 AND eliminado = 0 ORDER BY fecha DESC LIMIT 1"
        )
        last_row = await cur_last.fetchone()

    dias_sin = (hoy - date.fromisoformat(last_row["fecha"])).days if last_row else None
    return {
        "gustitos_ultimos_7_dias": en_7,
        "gustitos_ultimos_30_dias": en_30,
        "dias_sin_gustito": dias_sin,
        "puede_darse_gustito": en_7 == 0 and (dias_sin is None or dias_sin >= 7),
    }
