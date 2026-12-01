"""Punto de entrada principal de REZE."""

import asyncio
import logging
import sys

from src.bot import build_application
from src.config import load_config
from src.db import init_db

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("reze")


def main() -> None:
    try:
        config = load_config()
    except ValueError as exc:
        logger.error("Error de configuración: %s", exc)
        sys.exit(1)

    asyncio.run(init_db(config.db_path))
    logger.info("Base de datos inicializada en %s", config.db_path)

    app = build_application(config)
    logger.info("REZE iniciado. Esperando mensajes de Telegram...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
