"""Síntesis de voz (TTS) gratuita con edge-tts y conversión opcional RVC (.pth + .index)."""

import asyncio
import logging
from pathlib import Path
import re
import tempfile

import edge_tts

logger = logging.getLogger(__name__)


def limpiar_markdown_para_tts(texto: str) -> str:
    """Elimina símbolos de Markdown, enlaces y emojis para que la voz suene natural."""
    limpio = re.sub(r"[*_`~#>]", "", texto)
    limpio = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", limpio)
    # Quitar emojis Unicode para que edge-tts no los lea en voz alta
    limpio = re.sub(
        r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\uFE0F\u200D]+",
        "",
        limpio,
    )
    limpio = re.sub(r"\s+", " ", limpio).strip()
    return limpio


def _aplicar_rvc_sync(
    input_bytes: bytes,
    model_path: Path,
    index_path: Path | None = None,
) -> bytes:
    """Convierte el audio base usando rvc_python si está instalado."""
    from rvc_python.infer import RVCInference

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_in = Path(tmpdir) / "base.mp3"
        tmp_out = Path(tmpdir) / "rvc.wav"
        tmp_in.write_bytes(input_bytes)

        rvc = RVCInference(device="cpu:0")
        rvc.load_model(str(model_path), index_path=str(index_path) if index_path else "")
        rvc.infer_file(str(tmp_in), str(tmp_out))
        return tmp_out.read_bytes()


async def texto_a_audio_bytes(
    texto: str,
    voice: str = "es-PE-CamilaNeural",
    rvc_enabled: bool = False,
    rvc_model_path: Path | None = None,
    rvc_index_path: Path | None = None,
) -> tuple[bytes, str]:
    """Convierte texto en audio (bytes, nombre_archivo) usando edge-tts y RVC opcional."""
    limpio = limpiar_markdown_para_tts(texto)
    if not limpio:
        raise ValueError("No hay texto para sintetizar.")

    communicate = edge_tts.Communicate(limpio[:1500], voice)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    base_bytes = b"".join(chunks)

    if rvc_enabled and rvc_model_path and rvc_model_path.exists():
        try:
            wav_bytes = await asyncio.to_thread(
                _aplicar_rvc_sync, base_bytes, rvc_model_path, rvc_index_path
            )
            return wav_bytes, "reze.wav"
        except Exception as exc:
            logger.warning("RVC no disponible (%s); usando voz base edge-tts.", exc)

    return base_bytes, "reze.mp3"
