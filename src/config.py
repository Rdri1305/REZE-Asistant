"""Configuración cargada desde variables de entorno (.env)."""

from dataclasses import dataclass
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Config:
    telegram_bot_token: str
    telegram_allowed_user_id: int
    gemini_api_keys: tuple[str, ...]
    gemini_model_flash: str
    gemini_model_pro: str
    groq_api_key: str | None
    groq_model: str
    openrouter_api_key: str | None
    openrouter_model: str
    timezone: ZoneInfo
    db_path: Path
    context_path: Path
    personality_path: Path
    bloques_path: Path
    bloques_example_path: Path
    calendar_credentials_path: Path
    calendar_token_path: Path
    voice_reply_enabled: bool = False
    edge_tts_voice: str = "es-MX-DaliaNeural"
    rvc_enabled: bool = False
    rvc_python_bin: Path | None = None
    rvc_model_path: Path | None = None
    rvc_index_path: Path | None = None
    rvc_pitch: int = 3
    backup_password: str | None = None
    backup_dir: Path = BASE_DIR / "backups"
    gdrive_backup_folder_id: str | None = None


def load_config() -> Config:
    """Carga y valida las variables de entorno necesarias para iniciar REZE."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    user_id_raw = os.getenv("TELEGRAM_ALLOWED_USER_ID", "").strip()

    if not token or token == "tu_token_de_botfather":
        raise ValueError("Falta configurar TELEGRAM_BOT_TOKEN en el archivo .env")
    if not user_id_raw.isdigit():
        raise ValueError("TELEGRAM_ALLOWED_USER_ID debe ser un número válido en el archivo .env")

    keys_raw = os.getenv("GEMINI_API_KEYS", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    backup_key = os.getenv("GEMINI_API_KEY_BACKUP", "").strip()

    keys: list[str] = []
    for candidate in (keys_raw.split(",") if keys_raw else []) + [gemini_key, backup_key]:
        k = candidate.strip()
        if k and k != "tu_api_key_de_ai_studio" and k not in keys:
            keys.append(k)

    groq_key = os.getenv("GROQ_API_KEY", "").strip() or None
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip() or None

    if not keys and not groq_key and not openrouter_key:
        raise ValueError(
            "Configura al menos un proveedor de IA en .env "
            "(GEMINI_API_KEY, GROQ_API_KEY o OPENROUTER_API_KEY)."
        )

    tz_name = os.getenv("TIMEZONE", "America/Lima").strip()
    db_rel = os.getenv("DB_PATH", "reze.db").strip()
    db_path = Path(db_rel) if Path(db_rel).is_absolute() else BASE_DIR / db_rel

    rvc_python_raw = os.getenv("RVC_PYTHON_BIN", "~/.rvc-venv/bin/python").strip()
    rvc_model_raw = os.getenv("RVC_MODEL_PATH", "").strip()
    rvc_index_raw = os.getenv("RVC_INDEX_PATH", "").strip()

    return Config(
        telegram_bot_token=token,
        telegram_allowed_user_id=int(user_id_raw),
        gemini_api_keys=tuple(keys),
        gemini_model_flash=os.getenv("GEMINI_MODEL_FLASH", "gemini-2.5-flash").strip(),
        gemini_model_pro=os.getenv("GEMINI_MODEL_PRO", "gemini-2.5-pro").strip(),
        groq_api_key=groq_key,
        groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
        openrouter_api_key=openrouter_key,
        openrouter_model=os.getenv(
            "OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"
        ).strip(),
        timezone=ZoneInfo(tz_name),
        db_path=db_path,
        context_path=BASE_DIR / "contexto.md",
        personality_path=BASE_DIR / "personalidad.md",
        bloques_path=BASE_DIR / "bloques.yaml",
        bloques_example_path=BASE_DIR / "bloques.example.yaml",
        calendar_credentials_path=BASE_DIR / "credentials.json",
        calendar_token_path=BASE_DIR / "token.json",
        voice_reply_enabled=os.getenv("VOICE_REPLY_ENABLED", "false").strip().lower() == "true",
        edge_tts_voice=os.getenv("EDGE_TTS_VOICE", "es-MX-DaliaNeural").strip(),
        rvc_enabled=os.getenv("RVC_ENABLED", "false").strip().lower() == "true",
        rvc_python_bin=Path(rvc_python_raw).expanduser() if rvc_python_raw else None,
        rvc_model_path=(BASE_DIR / rvc_model_raw) if rvc_model_raw else None,
        rvc_index_path=(BASE_DIR / rvc_index_raw) if rvc_index_raw else None,
        rvc_pitch=int(os.getenv("RVC_PITCH", "3").strip() or "3"),
        backup_password=os.getenv("BACKUP_PASSWORD", "").strip() or None,
        backup_dir=BASE_DIR / "backups",
        gdrive_backup_folder_id=os.getenv("GDRIVE_BACKUP_FOLDER_ID", "").strip() or None,
    )
