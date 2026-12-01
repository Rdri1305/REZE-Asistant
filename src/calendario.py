"""Integración con Google Calendar (lectura), clasificación por bloques.yaml y cálculo de huecos."""

import asyncio
from datetime import date, datetime, time, timedelta
import logging
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from src.config import Config
from src import tareas

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]


def _hhmm_to_min(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _min_to_hhmm(minutos: int) -> str:
    h, m = divmod(minutos, 60)
    return f"{h:02d}:{m:02d}"


def cargar_bloques(config: Config) -> dict[str, Any]:
    """Carga bloques.yaml (o bloques.example.yaml si aún no existe el personal)."""
    path = config.bloques_path if config.bloques_path.exists() else config.bloques_example_path
    if not path.exists():
        return {
            "ventana_util": {"inicio": "07:00", "fin": "22:00", "bloque_minimo_min": 30},
            "fijos": [],
            "flexibles": [],
            "duracion_default_min": {},
            "margenes": {},
            "clases_presenciales": [],
            "regreso_universidad_min": 90,
            "regreso_solo_si_hay_transporte": True,
        }
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def clasificar_evento(
    config: Config,
    titulo: str,
    tipo: str,
    margen_antes_min: int = 0,
    margen_despues_min: int = 0,
) -> dict[str, Any]:
    """Guarda en bloques.yaml la clasificación de un evento ('fijo' o 'flexible')."""
    if tipo not in ("fijo", "flexible"):
        raise ValueError("El tipo debe ser 'fijo' o 'flexible'.")
    nombre = titulo.strip()
    if not nombre:
        raise ValueError("El título del evento no puede estar vacío.")

    data = cargar_bloques(config)
    fijos = list(data.get("fijos") or [])
    flexibles = list(data.get("flexibles") or [])

    fijos = [x for x in fijos if x.lower() != nombre.lower()]
    flexibles = [x for x in flexibles if x.lower() != nombre.lower()]

    if tipo == "fijo":
        fijos.append(nombre)
    else:
        flexibles.append(nombre)

    data["fijos"] = fijos
    data["flexibles"] = flexibles

    if margen_antes_min > 0 or margen_despues_min > 0:
        margenes = dict(data.get("margenes") or {})
        margenes[nombre] = {
            "antes_min": int(margen_antes_min),
            "despues_min": int(margen_despues_min),
        }
        data["margenes"] = margenes

    config.bloques_path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return {"titulo": nombre, "tipo": tipo}


def _fetch_google_calendar_sync(config: Config, fecha_iso: str) -> dict[str, Any]:
    if not config.calendar_token_path.exists() and not config.calendar_credentials_path.exists():
        return {"conectado": False, "eventos": [], "motivo": "Sin credentials.json ni token.json"}

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    if config.calendar_token_path.exists():
        creds = Credentials.from_authorized_user_file(str(config.calendar_token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            config.calendar_token_path.write_text(creds.to_json(), encoding="utf-8")
        elif config.calendar_credentials_path.exists():
            flow = InstalledAppFlow.from_client_secrets_file(
                str(config.calendar_credentials_path), SCOPES
            )
            creds = flow.run_local_server(port=0)
            config.calendar_token_path.write_text(creds.to_json(), encoding="utf-8")
        else:
            return {"conectado": False, "eventos": [], "motivo": "Token expirado y sin credentials.json"}

    service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    dia = date.fromisoformat(fecha_iso)
    inicio = datetime.combine(dia, time.min, tzinfo=config.timezone).isoformat()
    fin = datetime.combine(dia + timedelta(days=1), time.min, tzinfo=config.timezone).isoformat()

    resp = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=inicio,
            timeMax=fin,
            singleEvents=True,
            orderBy="startTime",
        )
        .execute()
    )

    eventos = []
    for item in resp.get("items", []):
        start_raw = item.get("start", {}).get("dateTime")
        end_raw = item.get("end", {}).get("dateTime")
        if not start_raw:
            continue
        dt_start = datetime.fromisoformat(start_raw).astimezone(config.timezone)
        dt_end = datetime.fromisoformat(end_raw).astimezone(config.timezone) if end_raw else dt_start
        eventos.append(
            {
                "titulo": (item.get("summary") or "Sin título").strip(),
                "inicio": dt_start.strftime("%H:%M"),
                "fin": dt_end.strftime("%H:%M"),
            }
        )
    return {"conectado": True, "eventos": eventos}


async def obtener_eventos_dia(config: Config, fecha_iso: str) -> dict[str, Any]:
    """Lee eventos del Google Calendar para una fecha YYYY-MM-DD."""
    try:
        return await asyncio.to_thread(_fetch_google_calendar_sync, config, fecha_iso)
    except Exception as exc:
        logger.warning("Error leyendo Google Calendar: %s", exc)
        return {"conectado": False, "eventos": [], "motivo": str(exc)}


def calcular_huecos_libres(
    eventos: list[dict[str, str]],
    bloques_cfg: dict[str, Any],
) -> dict[str, Any]:
    """Calcula huecos libres y bloques flexibles aplicando reglas de bloques.yaml."""
    ventana = bloques_cfg.get("ventana_util") or {}
    win_start = _hhmm_to_min(ventana.get("inicio", "07:00"))
    win_end = _hhmm_to_min(ventana.get("fin", "22:00"))
    min_bloque = int(ventana.get("bloque_minimo_min", 30))

    fijos_set = {x.lower() for x in (bloques_cfg.get("fijos") or [])}
    flex_set = {x.lower() for x in (bloques_cfg.get("flexibles") or [])}
    defaults = {k.lower(): int(v) for k, v in (bloques_cfg.get("duracion_default_min") or {}).items()}
    margenes = {k.lower(): v for k, v in (bloques_cfg.get("margenes") or {}).items()}
    presenciales = {x.lower() for x in (bloques_cfg.get("clases_presenciales") or [])}
    regreso_min = int(bloques_cfg.get("regreso_universidad_min", 90))
    regreso_si_transporte = bool(bloques_cfg.get("regreso_solo_si_hay_transporte", True))

    ocupados: list[tuple[int, int]] = []
    flexibles: list[dict[str, Any]] = []
    desconocidos: list[str] = []

    hay_transporte = any("transporte" in e["titulo"].lower() for e in eventos)
    ultima_clase_presencial_fin: int | None = None

    for ev in eventos:
        titulo = ev["titulo"]
        t_low = titulo.lower()
        s = _hhmm_to_min(ev["inicio"])
        e = _hhmm_to_min(ev["fin"])
        if e <= s:
            e = s + defaults.get(t_low, 30)

        if t_low in flex_set:
            cs, ce = max(s, win_start), min(e, win_end)
            if ce - cs >= min_bloque:
                flexibles.append({"titulo": titulo, "inicio": _min_to_hhmm(cs), "fin": _min_to_hhmm(ce), "min": ce - cs})
            continue

        if t_low not in fijos_set and titulo not in desconocidos:
            desconocidos.append(titulo)

        m_cfg = margenes.get(t_low) or {}
        s_margen = s - int(m_cfg.get("antes_min", 0))
        e_margen = e + int(m_cfg.get("despues_min", 0))
        ocupados.append((s_margen, e_margen))

        if t_low in presenciales:
            if ultima_clase_presencial_fin is None or e > ultima_clase_presencial_fin:
                ultima_clase_presencial_fin = e

    if ultima_clase_presencial_fin is not None and (not regreso_si_transporte or hay_transporte):
        ocupados.append((ultima_clase_presencial_fin, ultima_clase_presencial_fin + regreso_min))

    # Recortar a ventana útil y fusionar intervalos solapados
    recortados = sorted((max(s, win_start), min(e, win_end)) for s, e in ocupados if e > win_start and s < win_end)
    merged: list[list[int]] = []
    for s, e in recortados:
        if not merged or s > merged[-1][1]:
            merged.append([s, e])
        else:
            merged[-1][1] = max(merged[-1][1], e)

    libres: list[dict[str, Any]] = []
    cursor = win_start
    for s, e in merged:
        if s - cursor >= min_bloque:
            libres.append({"inicio": _min_to_hhmm(cursor), "fin": _min_to_hhmm(s), "min": s - cursor})
        cursor = max(cursor, e)
    if win_end - cursor >= min_bloque:
        libres.append({"inicio": _min_to_hhmm(cursor), "fin": _min_to_hhmm(win_end), "min": win_end - cursor})

    return {
        "huecos_libres": libres,
        "bloques_flexibles": flexibles,
        "eventos_desconocidos": desconocidos,
    }


async def planificar_dia(config: Config, fecha_iso: str) -> dict[str, Any]:
    """Combina eventos de Calendar, huecos libres y tareas priorizadas para un día."""
    cal = await obtener_eventos_dia(config, fecha_iso)
    bloques_cfg = cargar_bloques(config)
    analisis = calcular_huecos_libres(cal["eventos"], bloques_cfg)
    pendientes = await tareas.listar_tareas(config.db_path, config.timezone, estado="activas")

    sugerencias: list[dict[str, Any]] = []
    huecos_restantes = [dict(h) for h in analisis["huecos_libres"]]

    for t in pendientes:
        dur = t["duracion_min"] or 60
        asignar = min(dur, 120) if dur > 120 else dur
        for h in huecos_restantes:
            if h["min"] >= 30:
                bloque = min(h["min"], asignar)
                sugerencias.append(
                    {
                        "tarea_id": t["id"],
                        "titulo": t["titulo"],
                        "vencida": t["vencida"],
                        "fecha_limite": t["fecha_limite"],
                        "inicio": h["inicio"],
                        "minutos": bloque,
                        "parcial": bloque < dur,
                    }
                )
                inicio_min = _hhmm_to_min(h["inicio"]) + bloque
                h["inicio"] = _min_to_hhmm(inicio_min)
                h["min"] -= bloque
                break

    return {
        "fecha": fecha_iso,
        "calendar_conectado": cal["conectado"],
        "eventos": cal["eventos"],
        "huecos_libres": analisis["huecos_libres"],
        "bloques_flexibles": analisis["bloques_flexibles"],
        "eventos_desconocidos": analisis["eventos_desconocidos"],
        "tareas_pendientes": pendientes,
        "sugerencias": sugerencias,
    }


async def que_hago_ahora(config: Config, minutos_disponibles: int) -> dict[str, Any]:
    """Devuelve la tarea de mayor prioridad que cabe o puede avanzarse en los minutos dados."""
    if minutos_disponibles <= 0:
        raise ValueError("Los minutos disponibles deben ser mayores a 0.")
    pendientes = await tareas.listar_tareas(config.db_path, config.timezone, estado="activas")
    caben = [t for t in pendientes if (t["duracion_min"] or 30) <= minutos_disponibles]
    return {
        "minutos_disponibles": minutos_disponibles,
        "recomendadas_completas": caben[:3],
        "alternativa_parcial": pendientes[0] if (not caben and pendientes) else None,
    }
