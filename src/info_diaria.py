"""Clima de Lima (Open-Meteo) y titulares RSS (Perú + Mundo) para el plan matutino."""

import logging
from typing import Any

import feedparser
import httpx

logger = logging.getLogger(__name__)

OPEN_METEO_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=-12.0464&longitude=-77.0428"
    "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
    "&timezone=America%2FLima&forecast_days=1"
)

RSS_FEEDS: list[tuple[str, str]] = [
    ("Perú", "https://rpp.pe/rss"),
    ("Mundo", "https://feeds.bbci.co.uk/mundo/rss.xml"),
]


async def obtener_clima_lima() -> dict[str, Any] | None:
    """Consulta el pronóstico de hoy para Lima en Open-Meteo (sin API key)."""
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(OPEN_METEO_URL)
            resp.raise_for_status()
            daily = resp.json().get("daily", {})
        return {
            "temp_min": daily["temperature_2m_min"][0],
            "temp_max": daily["temperature_2m_max"][0],
            "prob_lluvia": daily["precipitation_probability_max"][0],
        }
    except Exception as exc:
        logger.warning("No se pudo obtener el clima de Lima: %s", exc)
        return None


async def obtener_noticias(por_fuente: int = 2) -> list[dict[str, str]]:
    """Obtiene titulares cortos de RSS (Perú y Mundo)."""
    titulares: list[dict[str, str]] = []
    async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
        for ambito, url in RSS_FEEDS:
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.text)
                for entry in parsed.entries[:por_fuente]:
                    titulo = (entry.get("title") or "").strip()
                    if titulo:
                        titulares.append({"ambito": ambito, "titulo": titulo})
            except Exception as exc:
                logger.warning("No se pudo leer RSS %s (%s): %s", ambito, url, exc)
    return titulares
