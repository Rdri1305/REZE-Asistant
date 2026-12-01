"""Gestión de memoria a largo plazo (contexto.md), personalidad y compactación de historial."""

from pathlib import Path
from typing import Any

from src.config import Config
from src.db import get_db

MAX_WORDS_CONTEXT = 2000
MAX_WORDS_PERSONALITY = 800


def _append_under_section(path: Path, section_header: str, line: str, default_content: str) -> int:
    if not path.exists():
        content = default_content
    else:
        content = path.read_text(encoding="utf-8")

    if section_header in content:
        content = content.rstrip() + f"\n- {line}\n"
    else:
        content = content.rstrip() + f"\n\n{section_header}\n- {line}\n"

    path.write_text(content, encoding="utf-8")
    return len(content.split())


def guardar_memoria(context_path: Path, texto: str) -> dict[str, Any]:
    """Agrega un dato a contexto.md y avisa si se acerca al límite de palabras."""
    dato = texto.strip()
    if not dato:
        raise ValueError("El texto a recordar no puede estar vacío.")

    words = _append_under_section(
        context_path,
        "## Notas guardadas por REZE",
        dato,
        "# Contexto personal\n\n## Notas guardadas por REZE\n",
    )
    return {
        "guardado": dato,
        "palabras_totales": words,
        "aviso_limite": words > MAX_WORDS_CONTEXT,
    }


def ver_memoria(context_path: Path) -> dict[str, Any]:
    """Devuelve el contenido actual de contexto.md."""
    if not context_path.exists():
        return {"contenido": "", "palabras": 0}
    text = context_path.read_text(encoding="utf-8").strip()
    return {"contenido": text, "palabras": len(text.split())}


def olvidar_memoria(context_path: Path, texto: str) -> dict[str, Any]:
    """Elimina líneas de contexto.md que coincidan con el texto indicado."""
    objetivo = texto.strip().lower()
    if not objetivo:
        raise ValueError("Indica qué dato deseas olvidar.")
    if not context_path.exists():
        return {"eliminadas": 0}

    lineas = context_path.read_text(encoding="utf-8").splitlines()
    nuevas: list[str] = []
    eliminadas = 0
    for linea in lineas:
        if objetivo in linea.lower() and not linea.lstrip().startswith("#"):
            eliminadas += 1
        else:
            nuevas.append(linea)

    context_path.write_text("\n".join(nuevas).rstrip() + "\n", encoding="utf-8")
    return {"eliminadas": eliminadas}


def actualizar_personalidad(personality_path: Path, rasgo: str) -> dict[str, Any]:
    """Agrega un ajuste de evolución a personalidad.md."""
    texto = rasgo.strip()
    if not texto:
        raise ValueError("El rasgo o ajuste no puede estar vacío.")

    words = _append_under_section(
        personality_path,
        "## Evolución",
        texto,
        "Eres REZE, una asistente personal cercana, directa y amigable.\n\n## Evolución\n",
    )
    return {
        "actualizado": texto,
        "palabras_totales": words,
        "aviso_limite": words > MAX_WORDS_PERSONALITY,
    }


async def compactar_historial(config: Config, umbral: int = 30, mantener: int = 10) -> int:
    """Si historial_chat supera `umbral` filas, elimina las más antiguas y conserva las últimas `mantener`."""
    async with get_db(config.db_path) as db:
        cur = await db.execute("SELECT COUNT(*) AS total FROM historial_chat")
        row = await cur.fetchone()
        total = int(row["total"]) if row else 0
        if total <= umbral:
            return 0

        await db.execute(
            """
            DELETE FROM historial_chat
            WHERE id NOT IN (
                SELECT id FROM historial_chat ORDER BY id DESC LIMIT ?
            )
            """,
            (mantener,),
        )
        await db.commit()
    return total - mantener
