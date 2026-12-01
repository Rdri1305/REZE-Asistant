"""Backups comprimidos y cifrados de SQLite con prueba de restauración y soporte Google Drive."""

import base64
from contextlib import closing
from datetime import datetime
import gzip
import logging
import os
from pathlib import Path
import sqlite3
from typing import Any

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from src.db import get_db, now_utc_iso

logger = logging.getLogger(__name__)

SALT_SIZE = 16


def _derive_fernet_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=200_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def _backup_sqlite_sync(src_db: Path, dst_db: Path) -> None:
    with closing(sqlite3.connect(src_db)) as src_conn, closing(sqlite3.connect(dst_db)) as dst_conn:
        src_conn.backup(dst_conn)


def crear_backup_cifrado_sync(
    db_path: Path,
    backup_dir: Path,
    password: str,
) -> Path:
    """Crea una copia consistente de SQLite, la comprime (gzip) y la cifra con Fernet."""
    if not password:
        raise ValueError("Falta BACKUP_PASSWORD para cifrar el backup.")
    if not db_path.exists():
        raise FileNotFoundError(f"No existe la base de datos: {db_path}")

    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp_db = backup_dir / f"reze_{stamp}.db"
    enc_path = backup_dir / f"reze_{stamp}.db.gz.enc"

    try:
        _backup_sqlite_sync(db_path, tmp_db)
        compressed = gzip.compress(tmp_db.read_bytes())
        salt = os.urandom(SALT_SIZE)
        token = Fernet(_derive_fernet_key(password, salt)).encrypt(compressed)
        enc_path.write_bytes(salt + token)
    finally:
        if tmp_db.exists():
            tmp_db.unlink()

    return enc_path


def restaurar_backup_cifrado_sync(
    enc_path: Path,
    dest_db_path: Path,
    password: str,
) -> dict[str, Any]:
    """Descifra, descomprime y verifica `PRAGMA integrity_check` de un backup."""
    raw = enc_path.read_bytes()
    if len(raw) <= SALT_SIZE:
        raise ValueError("Archivo de backup corrupto o demasiado corto.")

    salt, token = raw[:SALT_SIZE], raw[SALT_SIZE:]
    compressed = Fernet(_derive_fernet_key(password, salt)).decrypt(token)
    db_bytes = gzip.decompress(compressed)

    dest_db_path.parent.mkdir(parents=True, exist_ok=True)
    dest_db_path.write_bytes(db_bytes)

    with closing(sqlite3.connect(dest_db_path)) as conn:
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]

    return {"restaurado": str(dest_db_path), "integrity_check": integrity}


async def ejecutar_backup(
    db_path: Path,
    backup_dir: Path,
    password: str | None,
    gdrive_folder_id: str | None = None,
) -> dict[str, Any]:
    """Ejecuta backup cifrado local (y sube a Google Drive si hay credenciales con scope Drive)."""
    if not password:
        raise ValueError("Configura BACKUP_PASSWORD en .env para habilitar los backups cifrados.")

    enc_path = crear_backup_cifrado_sync(db_path, backup_dir, password)
    tamano = enc_path.stat().st_size
    destino = "local"

    # Si está configurado GDRIVE_BACKUP_FOLDER_ID (o remoto `gdrive:` en rclone), intenta subirlo
    if gdrive_folder_id:
        import shutil
        import subprocess

        rclone_bin = shutil.which("rclone")
        if rclone_bin:
            proc = subprocess.run(
                [rclone_bin, "copy", str(enc_path), f"gdrive:{gdrive_folder_id}"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode == 0:
                destino = "local+gdrive"
            else:
                logger.warning("rclone falló al subir a Drive: %s", proc.stderr)

    # Retener últimos 14 backups locales
    backups = sorted(backup_dir.glob("reze_*.db.gz.enc"), reverse=True)
    for viejo in backups[14:]:
        viejo.unlink(missing_ok=True)

    async with get_db(db_path) as db:
        await db.execute(
            """
            INSERT INTO backups_log (archivo, tamano_bytes, destino, exitoso, error, creado_en)
            VALUES (?, ?, ?, 1, NULL, ?)
            """,
            (enc_path.name, tamano, destino, now_utc_iso()),
        )
        await db.commit()

    return {
        "archivo": enc_path.name,
        "ruta": str(enc_path),
        "tamano_bytes": tamano,
        "destino": destino,
    }
