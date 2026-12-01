"""Síntesis de voz (TTS) gratuita con edge-tts para REZE."""

import re

import edge_tts


def limpiar_markdown_para_tts(texto: str) -> str:
    """Elimina símbolos de Markdown y emojis comunes para que la voz suene natural."""
    limpio = re.sub(r"[*_`~#>]", "", texto)
    limpio = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", limpio)
    limpio = re.sub(r"\s+", " ", limpio).strip()
    return limpio


async def texto_a_audio_bytes(texto: str, voice: str = "es-PE-CamilaNeural") -> bytes:
    """Convierte texto en audio MP3 usando edge-tts sin API key."""
    limpio = limpiar_markdown_para_tts(texto)
    if not limpio:
        raise ValueError("No hay texto para sintetizar.")

    communicate = edge_tts.Communicate(limpio[:1500], voice)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)
