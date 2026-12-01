"""Scheduler con catch-up (APScheduler) para resúmenes diarios, semanales, mensuales y recordatorios."""

from datetime import date, datetime, timedelta
import html
import logging
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup

from src.config import Config
from src.db import get_db, now_utc_iso, today_local_iso
from src import backup, calendario, compras, fechas, finanzas, info_diaria, tareas

logger = logging.getLogger(__name__)


async def ya_ejecutado(config: Config, job_id: str, fecha_iso: str) -> bool:
    async with get_db(config.db_path) as db:
        cur = await db.execute(
            "SELECT 1 FROM jobs_ejecutados WHERE job_id = ? AND fecha = ?",
            (job_id, fecha_iso),
        )
        return (await cur.fetchone()) is not None


async def marcar_ejecutado(config: Config, job_id: str, fecha_iso: str) -> None:
    async with get_db(config.db_path) as db:
        await db.execute(
            """
            INSERT OR IGNORE INTO jobs_ejecutados (job_id, fecha, ejecutado_en)
            VALUES (?, ?, ?)
            """,
            (job_id, fecha_iso, now_utc_iso()),
        )
        await db.commit()


_DIAS_ES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_MESES_ES = [
    "", "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic",
]


def _fecha_bonita(fecha_iso: str) -> str:
    d = date.fromisoformat(fecha_iso)
    return f"{_DIAS_ES[d.weekday()]} {d.day} {_MESES_ES[d.month]}"


def _duracion_corta(minutos: int) -> str:
    h, m = divmod(minutos, 60)
    if h and m:
        return f"{h}h {m}m"
    return f"{h}h" if h else f"{m}m"


def formatear_plan_matutino(
    plan: dict[str, Any],
    clima: dict[str, Any] | None,
    noticias: list[dict[str, str]],
    lista_compras: dict[str, Any],
    balance: dict[str, Any],
    fechas_prox: list[dict[str, Any]] | None = None,
) -> str:
    fecha_txt = _fecha_bonita(plan["fecha"])
    lineas = [f"☀️ <b>Plan del día · {fecha_txt}</b>"]

    if clima:
        lineas.append(
            f"🌤️ Lima: {clima['temp_min']:.0f}°–{clima['temp_max']:.0f}°C · lluvia {clima['prob_lluvia']}%"
        )

    if fechas_prox:
        lineas.append("")
        for f in fechas_prox:
            cuando = "HOY" if f["faltan_dias"] == 0 else (
                "mañana" if f["faltan_dias"] == 1 else f"en {f['faltan_dias']} días"
            )
            icono = "🎂" if f["categoria"] == "cumpleanos" else "📌"
            lineas.append(f"{icono} <b>{html.escape(f['titulo'])}</b> ({cuando})")

    lineas.append("")
    if plan["calendar_conectado"] and plan["eventos"]:
        lineas.append("📅 <b>Agenda</b>")
        agenda_lines = [
            f"<code>{ev['inicio']}–{ev['fin']}</code>  {html.escape(ev['titulo'])}"
            for ev in plan["eventos"]
        ]
        lineas.append("<blockquote>" + "\n".join(agenda_lines) + "</blockquote>")
    elif not plan["calendar_conectado"]:
        lineas.append("📅 <i>Google Calendar aún no conectado (mostrando solo tareas).</i>")

    if plan["huecos_libres"]:
        huecos_txt = "  ·  ".join(
            f"<code>{h['inicio']}–{h['fin']}</code> ({_duracion_corta(h['min'])})"
            for h in plan["huecos_libres"]
        )
        lineas.append(f"🟢 <b>Libres:</b> {huecos_txt}")

    lineas.append("")
    if plan["tareas_pendientes"]:
        lineas.append("📝 <b>Tareas prioritarias</b>")
        for t in plan["tareas_pendientes"][:6]:
            pref = "🚨" if t["vencida"] else "▫️"
            vence = f" <i>(vence {t['fecha_limite']})</i>" if t["fecha_limite"] else ""
            lineas.append(f"{pref} <code>#{t['id']}</code> {html.escape(t['titulo'])}{vence}")
    else:
        lineas.append("🎉 <b>Sin tareas pendientes</b>")

    resumen_corto = [
        f"💰 <b>Mes:</b> +S/ {balance['total_ingresos_soles']:.2f}  |  -S/ {balance['total_gastos_soles']:.2f}"
    ]
    if lista_compras["items"]:
        resumen_corto.append(f"🛒 <b>Compras:</b> {len(lista_compras['items'])} pendiente(s)")
    lineas.append("")
    lineas.extend(resumen_corto)

    if noticias:
        news_lines = []
        for n in noticias[:4]:
            titulo = html.escape(n["titulo"])
            if len(titulo) > 95:
                titulo = titulo[:92].rsplit(" ", 1)[0] + "…"
            news_lines.append(f"• <b>{html.escape(n['ambito'])}:</b> {titulo}")
        lineas.append("")
        lineas.append("📰 <b>Titulares de hoy</b>")
        lineas.append("<blockquote>" + "\n".join(news_lines) + "</blockquote>")

    return "\n".join(lineas)


async def enviar_plan_matutino(bot: Bot, config: Config) -> None:
    hoy_iso = today_local_iso(config.timezone)
    if await ya_ejecutado(config, "plan_matutino", hoy_iso):
        return

    inicio_mes = f"{hoy_iso[:7]}-01"
    plan = await calendario.planificar_dia(config, hoy_iso)
    clima = await info_diaria.obtener_clima_lima()
    noticias = await info_diaria.obtener_noticias(por_fuente=2)
    lista_comp = await compras.listar_compras(config.db_path, estado="pendiente")
    balance = await finanzas.consultar_finanzas(config.db_path, inicio_mes, hoy_iso)
    fechas_prox = await fechas.proximas_fechas(config.db_path, config.timezone, fecha_ref=hoy_iso)

    texto = formatear_plan_matutino(plan, clima, noticias, lista_comp, balance, fechas_prox)
    await bot.send_message(chat_id=config.telegram_allowed_user_id, text=texto, parse_mode="HTML")

    for titulo in plan["eventos_desconocidos"]:
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🔒 Fijo", callback_data=f"evento:fijo:{titulo[:40]}"),
                    InlineKeyboardButton("🟢 Flexible", callback_data=f"evento:flex:{titulo[:40]}"),
                ]
            ]
        )
        await bot.send_message(
            chat_id=config.telegram_allowed_user_id,
            text=f"❓ Vi un evento nuevo en tu Calendar: *{titulo}*. ¿Cómo lo clasifico?",
            reply_markup=kb,
            parse_mode="Markdown",
        )

    await marcar_ejecutado(config, "plan_matutino", hoy_iso)


async def enviar_cierre_nocturno(bot: Bot, config: Config) -> None:
    hoy = datetime.now(config.timezone).date()
    hoy_iso = hoy.isoformat()
    if await ya_ejecutado(config, "cierre_nocturno", hoy_iso):
        return

    movs_hoy = await finanzas.listar_transacciones(config.db_path, hoy_iso, hoy_iso, limite=20)
    pendientes = await tareas.listar_tareas(config.db_path, config.timezone, estado="activas")
    manana_iso = (hoy + timedelta(days=1)).isoformat()
    plan_manana = await calendario.planificar_dia(config, manana_iso)

    lineas = [f"🌙 *Cierre del día ({hoy_iso})*"]
    if movs_hoy:
        total_gasto = sum(m["monto_soles"] for m in movs_hoy if m["tipo"] == "gasto")
        total_ing = sum(m["monto_soles"] for m in movs_hoy if m["tipo"] == "ingreso")
        lineas.append(f"💰 Hoy: Gastos S/ {total_gasto:.2f} · Ingresos S/ {total_ing:.2f}")
    else:
        lineas.append("💰 Hoy no registraste gastos ni ingresos. ¿Se te olvidó anotar algo?")

    if plan_manana["eventos"]:
        lineas.append(f"\n📅 *Mañana ({manana_iso}):* {len(plan_manana['eventos'])} evento(s) en Calendar.")
    lineas.append("\n🛌 Recuerda desconectarte a las *22:00* para dormir a las *22:30*.")

    await bot.send_message(chat_id=config.telegram_allowed_user_id, text="\n".join(lineas), parse_mode="Markdown")

    for t in pendientes[:5]:
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Terminada", callback_data=f"tarea:done:{t['id']}"),
                    InlineKeyboardButton("➡️ Mañana", callback_data=f"tarea:tomorrow:{t['id']}"),
                    InlineKeyboardButton("🗑️ Descartar", callback_data=f"tarea:drop:{t['id']}"),
                ]
            ]
        )
        pref = "🚨 " if t["vencida"] else ""
        await bot.send_message(
            chat_id=config.telegram_allowed_user_id,
            text=f"{pref}`#{t['id']}` *{t['titulo']}* — ¿Qué hacemos con esta tarea?",
            reply_markup=kb,
            parse_mode="Markdown",
        )

    await marcar_ejecutado(config, "cierre_nocturno", hoy_iso)


async def enviar_resumen_semanal(bot: Bot, config: Config) -> None:
    hoy_iso = today_local_iso(config.timezone)
    if await ya_ejecutado(config, "resumen_semanal", hoy_iso):
        return

    res = await finanzas.resumen_semanal(config.db_path, config.timezone)
    lineas = [
        f"📊 *Resumen semanal ({res['desde']} al {res['hasta']})*",
        f"• Ingresos: S/ {res['total_ingresos_soles']:.2f}",
        f"• Gastos: S/ {res['total_gastos_soles']:.2f}",
        f"• Balance: S/ {res['balance_soles']:.2f}",
    ]
    if res["gastos_por_categoria"]:
        lineas.append("\n*Por categoría:*")
        for c in res["gastos_por_categoria"]:
            lineas.append(f"  - {c['categoria']}: S/ {c['total_soles']:.2f}")

    await bot.send_message(chat_id=config.telegram_allowed_user_id, text="\n".join(lineas), parse_mode="Markdown")
    await marcar_ejecutado(config, "resumen_semanal", hoy_iso)


async def verificar_cierre_mensual(bot: Bot, config: Config) -> None:
    hoy = datetime.now(config.timezone).date()
    manana = hoy + timedelta(days=1)
    if manana.month == hoy.month:
        return

    hoy_iso = hoy.isoformat()
    if await ya_ejecutado(config, "cierre_mensual", hoy_iso):
        return

    res = await finanzas.cerrar_mes(config.db_path, config.timezone, mes=hoy_iso[:7])
    lineas = [
        f"📆 *Cierre mensual ({res['mes']})*",
        f"• Total ingresos: S/ {res['total_ingresos_soles']:.2f}",
        f"• Total gastos: S/ {res['total_gastos_soles']:.2f}",
        f"• Balance final: S/ {res['balance_soles']:.2f}",
    ]
    if res["gastos_por_categoria"]:
        lineas.append("\n*Gastos por categoría:*")
        for c in res["gastos_por_categoria"]:
            lineas.append(f"  - {c['categoria']}: S/ {c['total_soles']:.2f}")

    await bot.send_message(chat_id=config.telegram_allowed_user_id, text="\n".join(lineas), parse_mode="Markdown")
    await marcar_ejecutado(config, "cierre_mensual", hoy_iso)


async def revisar_recordatorios_pendientes(bot: Bot, config: Config) -> None:
    ahora_iso = datetime.now(config.timezone).strftime("%Y-%m-%dT%H:%M")
    async with get_db(config.db_path) as db:
        cur = await db.execute(
            "SELECT id, mensaje FROM recordatorios WHERE enviado = 0 AND disparar_en <= ?",
            (ahora_iso,),
        )
        rows = await cur.fetchall()
        for r in rows:
            await bot.send_message(
                chat_id=config.telegram_allowed_user_id,
                text=f"⏰ *Recordatorio:* {r['mensaje']}",
                parse_mode="Markdown",
            )
            await db.execute("UPDATE recordatorios SET enviado = 1 WHERE id = ?", (r["id"],))
        if rows:
            await db.commit()


async def ejecutar_catchup(bot: Bot, config: Config) -> None:
    """Reenvía jobs diarios que se hayan perdido si el servidor estuvo apagado."""
    ahora = datetime.now(config.timezone)
    if 7 <= ahora.hour < 18:
        await enviar_plan_matutino(bot, config)
    if ahora.hour >= 21:
        await enviar_cierre_nocturno(bot, config)
    await revisar_recordatorios_pendientes(bot, config)


def crear_scheduler(bot: Bot, config: Config) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=config.timezone)
    scheduler.add_job(
        enviar_plan_matutino,
        CronTrigger(hour=7, minute=0, timezone=config.timezone),
        args=[bot, config],
        misfire_grace_time=3600,
        id="plan_matutino",
    )
    scheduler.add_job(
        enviar_cierre_nocturno,
        CronTrigger(hour=21, minute=0, timezone=config.timezone),
        args=[bot, config],
        misfire_grace_time=3600,
        id="cierre_nocturno",
    )
    scheduler.add_job(
        enviar_resumen_semanal,
        CronTrigger(day_of_week="sun", hour=22, minute=0, timezone=config.timezone),
        args=[bot, config],
        misfire_grace_time=3600,
        id="resumen_semanal",
    )
    scheduler.add_job(
        verificar_cierre_mensual,
        CronTrigger(hour=23, minute=0, timezone=config.timezone),
        args=[bot, config],
        misfire_grace_time=3600,
        id="cierre_mensual",
    )
    scheduler.add_job(
        revisar_recordatorios_pendientes,
        IntervalTrigger(seconds=60),
        args=[bot, config],
        id="revisar_recordatorios",
    )
    scheduler.add_job(
        ejecutar_backup_diario,
        CronTrigger(hour=3, minute=0, timezone=config.timezone),
        args=[bot, config],
        misfire_grace_time=3600,
        id="backup_diario",
    )
    return scheduler


async def ejecutar_backup_diario(bot: Bot, config: Config) -> None:
    if not config.backup_password:
        return
    try:
        await backup.ejecutar_backup(
            config.db_path, config.backup_dir, config.backup_password, config.gdrive_backup_folder_id
        )
    except Exception as exc:
        logger.warning("Falló el backup automático: %s", exc)
        await bot.send_message(
            chat_id=config.telegram_allowed_user_id,
            text=f"⚠️ Falló el backup automático de hoy: {exc}",
        )
