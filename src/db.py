"""Inicialización y acceso a la base de datos SQLite de REZE."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator
from zoneinfo import ZoneInfo

import aiosqlite

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS categorias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    tipo TEXT NOT NULL CHECK (tipo IN ('gasto', 'ingreso')),
    activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS transacciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    monto_cent INTEGER NOT NULL CHECK (monto_cent > 0),
    tipo TEXT NOT NULL CHECK (tipo IN ('gasto', 'ingreso')),
    categoria_id INTEGER NOT NULL REFERENCES categorias(id),
    concepto TEXT NOT NULL,
    razon TEXT,
    metodo_pago TEXT,
    mensaje_original TEXT NOT NULL DEFAULT '',
    eliminado INTEGER NOT NULL DEFAULT 0,
    creado_en TEXT NOT NULL,
    actualizado_en TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_transacciones_fecha
    ON transacciones(fecha) WHERE eliminado = 0;

CREATE TABLE IF NOT EXISTS resumenes_mensuales (
    mes TEXT PRIMARY KEY,
    total_ingresos_cent INTEGER NOT NULL,
    total_gastos_cent INTEGER NOT NULL,
    balance_cent INTEGER NOT NULL,
    por_categoria TEXT NOT NULL,
    analisis_ia TEXT,
    generado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tareas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo TEXT NOT NULL,
    descripcion TEXT,
    tipo TEXT NOT NULL CHECK (tipo IN ('universidad', 'proyecto', 'personal')),
    es_grupal INTEGER NOT NULL DEFAULT 0,
    tarea_padre_id INTEGER REFERENCES tareas(id),
    duracion_min INTEGER,
    fecha_limite TEXT,
    fecha_limite_original TEXT,
    fue_vencida INTEGER NOT NULL DEFAULT 0,
    estado TEXT NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'en_progreso', 'completada', 'descartada')),
    cada_dias INTEGER,
    creado_en TEXT NOT NULL,
    completado_en TEXT
);

CREATE TABLE IF NOT EXISTS mensajes_pendientes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    texto TEXT NOT NULL,
    intentos INTEGER NOT NULL DEFAULT 0,
    ultimo_error TEXT,
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS areas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    descripcion TEXT NOT NULL,
    horas_semana_meta REAL NOT NULL DEFAULT 0,
    prioridad INTEGER NOT NULL DEFAULT 5,
    activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS sesiones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    area_id INTEGER NOT NULL REFERENCES areas(id),
    fecha TEXT NOT NULL,
    duracion_min INTEGER NOT NULL CHECK (duracion_min > 0),
    nota TEXT,
    cantidad REAL,
    unidad TEXT
);

CREATE TABLE IF NOT EXISTS foco_activo (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    area_id INTEGER NOT NULL REFERENCES areas(id),
    inicio_utc TEXT NOT NULL,
    nota TEXT
);

CREATE TABLE IF NOT EXISTS backups_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    archivo TEXT NOT NULL,
    tamano_bytes INTEGER NOT NULL,
    destino TEXT NOT NULL,
    exitoso INTEGER NOT NULL,
    error TEXT,
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lista_compras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    producto TEXT NOT NULL,
    precio_estimado_cent INTEGER,
    categoria_id INTEGER REFERENCES categorias(id),
    nota TEXT,
    estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'comprado')),
    cada_dias INTEGER,
    proxima_fecha TEXT,
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recordatorios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mensaje TEXT NOT NULL,
    disparar_en TEXT NOT NULL,
    enviado INTEGER NOT NULL DEFAULT 0,
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prestamos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL CHECK (tipo IN ('me_deben', 'debo')),
    persona TEXT NOT NULL,
    monto_cent INTEGER NOT NULL CHECK (monto_cent > 0),
    concepto TEXT,
    fecha TEXT NOT NULL,
    fecha_limite TEXT,
    saldado INTEGER NOT NULL DEFAULT 0,
    creado_en TEXT NOT NULL,
    saldado_en TEXT
);

CREATE TABLE IF NOT EXISTS presupuestos (
    categoria_id INTEGER PRIMARY KEY REFERENCES categorias(id),
    limite_cent INTEGER NOT NULL CHECK (limite_cent > 0),
    activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS historial_chat (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rol TEXT NOT NULL CHECK (rol IN ('usuario', 'reze')),
    texto TEXT NOT NULL,
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs_ejecutados (
    job_id TEXT NOT NULL,
    fecha TEXT NOT NULL,
    ejecutado_en TEXT NOT NULL,
    PRIMARY KEY (job_id, fecha)
);

CREATE TABLE IF NOT EXISTS mediciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    peso_kg REAL NOT NULL,
    cintura_cm REAL,
    cuello_cm REAL,
    altura_cm REAL,
    porcentaje_grasa REAL,
    nota TEXT,
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS registro_sueno (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    hora_dormir TEXT NOT NULL,
    hora_despertar TEXT NOT NULL,
    horas_sueno REAL NOT NULL,
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alimentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    unidad_base TEXT NOT NULL DEFAULT '100g',
    kcal REAL NOT NULL,
    proteina_g REAL NOT NULL DEFAULT 0,
    carbos_g REAL NOT NULL DEFAULT 0,
    grasas_g REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS recetas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    categoria TEXT NOT NULL CHECK (categoria IN ('desayuno', 'almuerzo', 'cena', 'piqueo', 'postre', 'gustito')),
    kcal REAL NOT NULL,
    proteina_g REAL NOT NULL DEFAULT 0,
    carbos_g REAL NOT NULL DEFAULT 0,
    grasas_g REAL NOT NULL DEFAULT 0,
    es_gustito INTEGER NOT NULL DEFAULT 0,
    notas TEXT
);

CREATE TABLE IF NOT EXISTS receta_ingredientes (
    receta_id INTEGER NOT NULL REFERENCES recetas(id),
    alimento_id INTEGER NOT NULL REFERENCES alimentos(id),
    cantidad REAL NOT NULL,
    PRIMARY KEY (receta_id, alimento_id)
);

CREATE TABLE IF NOT EXISTS registro_comidas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    momento TEXT NOT NULL CHECK (momento IN ('desayuno', 'almuerzo', 'cena', 'piqueo', 'gustito')),
    descripcion TEXT NOT NULL,
    receta_id INTEGER REFERENCES recetas(id),
    kcal REAL NOT NULL,
    proteina_g REAL NOT NULL DEFAULT 0,
    carbos_g REAL NOT NULL DEFAULT 0,
    grasas_g REAL NOT NULL DEFAULT 0,
    es_gustito INTEGER NOT NULL DEFAULT 0,
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fechas_importantes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo TEXT NOT NULL,
    dia INTEGER NOT NULL CHECK (dia BETWEEN 1 AND 31),
    mes INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
    anio INTEGER,
    categoria TEXT NOT NULL DEFAULT 'cumpleanos'
        CHECK (categoria IN ('cumpleanos', 'aniversario', 'evento')),
    avisar_dias_antes TEXT NOT NULL DEFAULT '7,1,0',
    creado_en TEXT NOT NULL
);
"""

INITIAL_CATEGORIES: list[tuple[str, str]] = [
    ("Comida", "gasto"),
    ("Golosinas", "gasto"),
    ("Transporte", "gasto"),
    ("Universidad", "gasto"),
    ("Ocio", "gasto"),
    ("Servicios", "gasto"),
    ("Salud", "gasto"),
    ("Otros", "gasto"),
    ("Trabajos", "ingreso"),
    ("Mesada/Apoyo", "ingreso"),
    ("Otros ingresos", "ingreso"),
]

INITIAL_AREAS: list[tuple[str, str, float, int]] = [
    ("Manga", "Dibujo y animación en tablet, historia White Noise", 5.0, 1),
    ("Música", "Guitarra eléctrica/acústica, teoría, rítmica, voz con distorsión", 4.0, 2),
    ("Canal", "Streams como Mandarina, edición, cámara Sony RAW, audio", 6.0, 3),
    ("Desarrollo", "Software, AWS, LINGO, mods con IA para videojuegos", 4.0, 4),
    ("Maker", "Impresión 3D, electrónica, Luger P08, carcasas, tanque 2:1", 3.0, 5),
    ("Memoria y lectura", "Anki, lectura rápida, palacio de la memoria, perfilación", 3.0, 6),
]


def now_utc_iso() -> str:
    """Devuelve la fecha/hora actual en UTC formato ISO 8601."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today_local_iso(tz: ZoneInfo) -> str:
    """Devuelve la fecha local actual (YYYY-MM-DD)."""
    return datetime.now(tz).date().isoformat()


@asynccontextmanager
async def get_db(db_path: Path) -> AsyncIterator[aiosqlite.Connection]:
    """Abre una conexión SQLite con Row factory y foreign keys activas."""
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        await conn.close()


async def init_db(db_path: Path) -> None:
    """Crea el esquema inicial y carga categorías y áreas por defecto."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    async with get_db(db_path) as db:
        await db.executescript(SCHEMA_SQL)
        cols_cursor = await db.execute("PRAGMA table_info(tareas)")
        cols = {row["name"] for row in await cols_cursor.fetchall()}
        if "cada_dias" not in cols:
            await db.execute("ALTER TABLE tareas ADD COLUMN cada_dias INTEGER")

        ses_cursor = await db.execute("PRAGMA table_info(sesiones)")
        ses_cols = {row["name"] for row in await ses_cursor.fetchall()}
        if "cantidad" not in ses_cols:
            await db.execute("ALTER TABLE sesiones ADD COLUMN cantidad REAL")
        if "unidad" not in ses_cols:
            await db.execute("ALTER TABLE sesiones ADD COLUMN unidad TEXT")
        await db.executemany(
            "INSERT OR IGNORE INTO categorias (nombre, tipo) VALUES (?, ?)",
            INITIAL_CATEGORIES,
        )
        await db.executemany(
            """
            INSERT OR IGNORE INTO areas (nombre, descripcion, horas_semana_meta, prioridad)
            VALUES (?, ?, ?, ?)
            """,
            INITIAL_AREAS,
        )
        await db.commit()
