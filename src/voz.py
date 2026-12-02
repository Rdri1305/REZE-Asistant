"""Síntesis de voz (TTS) gratuita con edge-tts y conversión opcional RVC (.pth + .index)."""

import asyncio
import logging
from pathlib import Path
import re
import sys
import tempfile

import edge_tts

logger = logging.getLogger(__name__)

RVC_SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "rvc_convert.py"


def limpiar_markdown_para_tts(texto: str) -> str:
    """Elimina símbolos de Markdown, enlaces y emojis para que la voz suene natural."""
    limpio = re.sub(r"[*_`~#>]", "", texto)
    limpio = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", limpio)
    limpio = re.sub(
        r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\uFE0F\u200D]+",
        "",
        limpio,
    )
    limpio = re.sub(r"\s+", " ", limpio).strip()
    return limpio


async def _aplicar_rvc_subprocess(
    input_bytes: bytes,
    python_bin: Path,
    model_path: Path,
    index_path: Path | None = None,
    pitch: int = 3,
) -> bytes:
    """Ejecuta deploy/rvc_convert.py en el entorno Python 3.10 aislado."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_in = Path(tmpdir) / "base.mp3"
        tmp_out = Path(tmpdir) / "rvc.wav"
        tmp_in.write_bytes(input_bytes)

        cmd = [str(python_bin), str(RVC_SCRIPT), str(tmp_in), str(tmp_out), str(model_path)]
        cmd.append(str(index_path) if (index_path and index_path.exists()) else "")
        cmd.append(str(pitch))

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=90.0)
        if proc.returncode != 0 or not tmp_out.exists():
            raise RuntimeError(stderr.decode("utf-8", errors="replace").strip() or "Error en RVC")
        return tmp_out.read_bytes()


async def texto_a_audio_bytes(
    texto: str,
    voice: str = "es-MX-DaliaNeural",
    rvc_enabled: bool = False,
    rvc_python_bin: Path | None = None,
    rvc_model_path: Path | None = None,
    rvc_index_path: Path | None = None,
    rvc_pitch: int = 3,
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
        py_bin = rvc_python_bin if (rvc_python_bin and rvc_python_bin.exists()) else Path(sys.executable)
        try:
            wav_bytes = await _aplicar_rvc_subprocess(
                base_bytes, py_bin, rvc_model_path, rvc_index_path, pitch=rvc_pitch
            )
            return wav_bytes, "reze.wav"
        except Exception as exc:
            logger.warning("RVC no disponible (%s); usando voz base edge-tts.", exc)

    return base_bytes, "reze.mp3"
