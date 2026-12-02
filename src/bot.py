"""Bot de Telegram para REZE."""

from datetime import datetime, timedelta
import asyncio
import io
import logging

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from src.config import Config
from src.db import get_db, now_utc_iso, today_local_iso
from src import areas, backup, calendario, compras, fechas, finanzas, ia, info_diaria, memoria, salud, scheduler, sistema, tareas, voz

logger = logging.getLogger(__name__)


def _es_usuario_autorizado(update: Update, config: Config) -> bool:
    user = update.effective_user
    if not user:
        return False
    if user.id != config.telegram_allowed_user_id:
        logger.warning(
            "Acceso ignorado de usuario no autorizado: id=%s username=%s",
            user.id,
            user.username,
        )
        return False
    return True


async def _guardar_chat(config: Config, rol: str, texto: str) -> None:
    async with get_db(config.db_path) as db:
        await db.execute(
            "INSERT INTO historial_chat (rol, texto, creado_en) VALUES (?, ?, ?)",
            (rol, texto, now_utc_iso()),
        )
        await db.commit()


async def _guardar_pendiente(config: Config, texto: str, error: str) -> None:
    async with get_db(config.db_path) as db:
        await db.execute(
            """
            INSERT INTO mensajes_pendientes (texto, intentos, ultimo_error, creado_en)
            VALUES (?, 0, ?, ?)
            """,
            (texto, error, now_utc_iso()),
        )
        await db.commit()


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    await update.message.reply_text(
        "Hola 👋 Soy **REZE**.\n\n"
        "Puedes hablarme normal para finanzas, tareas, compras, recordatorios, préstamos o memoria:\n"
        "• _\"gasté 15 en almuerzo\"_\n"
        "• _\"tengo informe de física para el viernes, 3 horas\"_\n"
        "• _\"anota comprar filamento PLA a 65 soles\"_\n"
        "• _\"le presté 20 a Carlos\"_\n\n"
        "Comandos rápidos:\n"
        "/hoy — Plan del día (Calendar + tareas + clima)\n"
        "/balance — Balance del mes\n"
        "/presupuesto — Estado de presupuestos\n"
        "/tareas — Tareas priorizadas\n"
        "/compras — Lista de compras\n"
        "/areas — Progreso semanal de áreas\n"
        "/salud — Nutrición de hoy y gustitos\n"
        "/exportar — Exportar gastos a CSV\n"
        "/memoria — Ver qué recuerdo de ti\n"
        "/voz — Activar/desactivar respuesta con voz\n"
        "/backup — Crear backup cifrado ahora\n"
        "/estado — Estado del servidor e IA\n"
        "/help o /ayuda — Ver esta guía",
        parse_mode="Markdown",
    )


async def cmd_balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    hoy = datetime.now(config.timezone).date()
    inicio_mes = hoy.replace(day=1).isoformat()
    res = await finanzas.consultar_finanzas(config.db_path, inicio_mes, hoy.isoformat())

    lineas = [
        f"💰 *Balance del mes ({hoy.strftime('%Y-%m')})*",
        f"• Ingresos: S/ {res['total_ingresos_soles']:.2f}",
        f"• Gastos: S/ {res['total_gastos_soles']:.2f}",
        f"• Balance: S/ {res['balance_soles']:.2f}",
    ]
    if res["gastos_por_categoria"]:
        lineas.append("\n*Gastos por categoría:*")
        for item in res["gastos_por_categoria"]:
            lineas.append(f"  - {item['categoria']}: S/ {item['total_soles']:.2f} ({item['cantidad']})")

    await update.message.reply_text("\n".join(lineas), parse_mode="Markdown")


async def cmd_tareas(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    lista = await tareas.listar_tareas(config.db_path, config.timezone, estado="activas")
    if not lista:
        await update.message.reply_text("🎉 No tienes tareas pendientes.")
        return

    lineas = ["📝 *Tareas pendientes (por prioridad):*"]
    for t in lista:
        prefijo = "🚨" if t["vencida"] else "•"
        fecha = f" · vence {t['fecha_limite']}" if t["fecha_limite"] else ""
        dur = f" · ~{t['duracion_min']} min" if t["duracion_min"] else ""
        lineas.append(f"{prefijo} `#{t['id']}` {t['titulo']}{fecha}{dur}")

    await update.message.reply_text("\n".join(lineas), parse_mode="Markdown")


async def cmd_compras(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    res = await compras.listar_compras(config.db_path, estado="pendiente")
    if not res["items"]:
        await update.message.reply_text("🛒 Tu lista de compras está vacía.")
        return

    lineas = ["🛒 *Lista de compras:*"]
    for item in res["items"]:
        precio = f" (~S/ {item['precio_estimado_soles']:.2f})" if item["precio_estimado_soles"] else ""
        rec = f" · cada {item['cada_dias']}d" if item["cada_dias"] else ""
        lineas.append(f"• `#{item['id']}` {item['producto']}{precio}{rec}")
    if res["total_estimado_soles"]:
        lineas.append(f"\n*Total estimado:* S/ {res['total_estimado_soles']:.2f}")

    await update.message.reply_text("\n".join(lineas), parse_mode="Markdown")


async def cmd_exportar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    csv_text = await finanzas.exportar_csv(config.db_path)
    archivo = io.BytesIO(csv_text.encode("utf-8-sig"))
    archivo.name = f"reze_finanzas_{datetime.now(config.timezone).date().isoformat()}.csv"
    await update.message.reply_document(document=archivo, caption="📊 Exportación de transacciones (CSV).")


async def cmd_memoria(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    res = memoria.ver_memoria(config.context_path)
    if not res["contenido"]:
        await update.message.reply_text("🧠 Todavía no tengo notas en `contexto.md`.")
        return
    await update.message.reply_text(f"🧠 *Memoria ({res['palabras']} palabras):*\n\n{res['contenido'][:3800]}")


async def cmd_presupuesto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    lista = await finanzas.estado_presupuestos(config.db_path, config.timezone)
    if not lista:
        await update.message.reply_text(
            "📊 No tienes presupuestos configurados. Ej: _\"pon presupuesto de 100 en Ocio\"_.",
            parse_mode="Markdown",
        )
        return

    lineas = ["📊 *Presupuestos del mes:*"]
    for p in lista:
        alerta = " ⚠️" if p["alerta"] else ""
        lineas.append(
            f"• {p['categoria']}: S/ {p['gastado_soles']:.2f} / S/ {p['limite_soles']:.2f} ({p['porcentaje']}%){alerta}"
        )
    await update.message.reply_text("\n".join(lineas), parse_mode="Markdown")


async def cmd_desconocido(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return
    await update.message.reply_text("❓ No reconozco ese comando. Escribe /help para ver todas las opciones.")


async def cmd_hoy(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    hoy_iso = today_local_iso(config.timezone)
    inicio_mes = f"{hoy_iso[:7]}-01"
    plan = await calendario.planificar_dia(config, hoy_iso)
    clima = await info_diaria.obtener_clima_lima()
    noticias = await info_diaria.obtener_noticias(por_fuente=2)
    lista_comp = await compras.listar_compras(config.db_path, estado="pendiente")
    balance = await finanzas.consultar_finanzas(config.db_path, inicio_mes, hoy_iso)
    fechas_prox = await fechas.proximas_fechas(config.db_path, config.timezone, fecha_ref=hoy_iso)

    texto = scheduler.formatear_plan_matutino(plan, clima, noticias, lista_comp, balance, fechas_prox)
    await update.message.reply_text(texto, parse_mode="HTML")


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    audio_obj = update.message.voice or update.message.audio
    if not audio_obj:
        return

    try:
        tg_file = await audio_obj.get_file()
        audio_bytes = bytes(await tg_file.download_as_bytearray())
        texto = await ia.transcribir_audio(config, audio_bytes, filename="nota.ogg")
        respuesta = await ia.procesar_mensaje(config, texto)
        await _guardar_chat(config, "usuario", f"[Audio] {texto}")
        await _guardar_chat(config, "reze", respuesta)
        await memoria.compactar_historial(config)
        asyncio.create_task(ia.evolucionar_personalidad_si_toca(config))
        await update.message.reply_text(f"🎙️ _\"{texto}\"_\n\n{respuesta}", parse_mode="Markdown")
    except Exception as exc:
        logger.exception("Error procesando nota de voz: %s", exc)
        await update.message.reply_text("⚠️ No pude procesar la nota de voz en este momento.")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    query = update.callback_query
    if not query or not _es_usuario_autorizado(update, config):
        return
    await query.answer()

    data = query.data or ""
    partes = data.split(":", 2)
    if len(partes) != 3:
        return

    entidad, accion, valor = partes
    try:
        if entidad == "tarea":
            tarea_id = int(valor)
            if accion == "done":
                res = await tareas.actualizar_tarea(config.db_path, config.timezone, tarea_id, estado="completada")
                extra = f" (siguiente programada para {res['siguiente_fecha']})" if res.get("siguiente_fecha") else ""
                await query.edit_message_text(f"✅ Tarea `#{tarea_id}` completada{extra}.", parse_mode="Markdown")
            elif accion == "tomorrow":
                manana = (datetime.now(config.timezone).date() + timedelta(days=1)).isoformat()
                await tareas.actualizar_tarea(config.db_path, config.timezone, tarea_id, fecha_limite=manana)
                await query.edit_message_text(f"➡️ Tarea `#{tarea_id}` movida a mañana ({manana}).", parse_mode="Markdown")
            elif accion == "drop":
                res = await tareas.eliminar_tarea(config.db_path, config.timezone, tarea_id, confirmado=True)
                await query.edit_message_text(f"🗑️ Tarea `#{tarea_id}` descartada ({res['titulo']}).", parse_mode="Markdown")
        elif entidad == "evento":
            tipo = "fijo" if accion == "fijo" else "flexible"
            calendario.clasificar_evento(config, valor, tipo)
            await query.edit_message_text(f"📅 Evento *{valor}* guardado como *{tipo}*.", parse_mode="Markdown")
    except Exception as exc:
        logger.warning("Error en callback %s: %s", data, exc)
        await query.edit_message_text(f"⚠️ No pude completar la acción: {exc}")


async def _enviar_respuesta(update: Update, context: ContextTypes.DEFAULT_TYPE, texto: str) -> None:
    config: Config = context.bot_data["config"]
    if not update.message:
        return
    await update.message.reply_text(texto)
    voz_activa = context.bot_data.get("voice_reply_enabled", config.voice_reply_enabled)
    if voz_activa:
        try:
            audio_bytes, fname = await voz.texto_a_audio_bytes(
                texto,
                config.edge_tts_voice,
                rvc_enabled=config.rvc_enabled,
                rvc_python_bin=config.rvc_python_bin,
                rvc_model_path=config.rvc_model_path,
                rvc_index_path=config.rvc_index_path,
                rvc_pitch=config.rvc_pitch,
            )
            buf = io.BytesIO(audio_bytes)
            buf.name = fname
            await update.message.reply_audio(audio=buf, filename=fname, title="REZE")
        except Exception as exc:
            logger.exception("No se pudo generar respuesta de voz: %s", exc)


async def cmd_areas(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    prog = await areas.progreso_areas(config.db_path, config.timezone)
    lineas = [f"🎯 *Áreas personales ({prog['desde']} al {prog['hasta']})*"]
    for a in prog["areas"]:
        lineas.append(
            f"• *{a['area']}*: {a['horas_hechas']}h / {a['meta_horas']}h "
            f"(falta {a['deficit_horas']}h)"
        )
    await update.message.reply_text("\n".join(lineas), parse_mode="Markdown")


async def cmd_estado(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    est = await sistema.obtener_estado_sistema(config)
    temp_txt = f" · {est['temp_c']}°C" if est["temp_c"] is not None else ""
    bk = est["ultimo_backup"]
    bk_txt = f"{bk['archivo']} ({bk['creado_en']})" if bk else "Ninguno aún"
    voz_txt = "Activada" if context.bot_data.get("voice_reply_enabled", est["voz_salida_activa"]) else "Desactivada"

    await update.message.reply_text(
        f"🖥️ *Estado de REZE*\n"
        f"• CPU: {est['cpu_pct']}%{temp_txt}\n"
        f"• RAM: {est['ram_usada_gb']} / {est['ram_total_gb']} GB ({est['ram_pct']}%)\n"
        f"• Disco libre: {est['disco_libre_gb']} GB ({100 - est['disco_pct']:.1f}% libre)\n"
        f"• IA: {', '.join(est['proveedores_ia'])}\n"
        f"• Cola pendiente: {est['mensajes_pendientes']}\n"
        f"• Voz de salida: {voz_txt}\n"
        f"• Último backup: {bk_txt}",
        parse_mode="Markdown",
    )


async def cmd_voz(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    actual = context.bot_data.get("voice_reply_enabled", config.voice_reply_enabled)
    nuevo = not actual
    context.bot_data["voice_reply_enabled"] = nuevo
    estado_txt = "activadas 🔊" if nuevo else "desactivadas 🔇"
    await update.message.reply_text(f"Respuestas con voz {estado_txt}.")


async def cmd_backup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    try:
        res = await backup.ejecutar_backup(
            config.db_path, config.backup_dir, config.backup_password, config.gdrive_backup_folder_id
        )
        await update.message.reply_text(
            f"🔐 Backup cifrado creado: `{res['archivo']}` ({res['tamano_bytes']} bytes).",
            parse_mode="Markdown",
        )
    except Exception as exc:
        await update.message.reply_text(f"⚠️ No pude crear el backup: {exc}")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message or not update.message.text:
        return

    texto = update.message.text.strip()
    if not texto:
        return

    try:
        respuesta = await ia.procesar_mensaje(config, texto)
        await _guardar_chat(config, "usuario", texto)
        await _guardar_chat(config, "reze", respuesta)
        await memoria.compactar_historial(config)
        asyncio.create_task(ia.evolucionar_personalidad_si_toca(config))
        await _enviar_respuesta(update, context, respuesta)
    except Exception as exc:
        logger.exception("Error procesando mensaje con IA: %s", exc)
        await _guardar_pendiente(config, texto, str(exc))
        await update.message.reply_text(
            "⚠️ Tuve un problema al conectar con el modelo de IA. "
            "Guardé tu mensaje en pendientes para no perderlo."
        )


async def _post_init(app: Application) -> None:
    config: Config = app.bot_data["config"]
    sched = scheduler.crear_scheduler(app.bot, config)
    sched.start()
    app.bot_data["scheduler"] = sched
    try:
        await scheduler.ejecutar_catchup(app.bot, config)
    except Exception as exc:
        logger.warning("Error en catch-up de scheduler: %s", exc)


async def _post_shutdown(app: Application) -> None:
    sched = app.bot_data.get("scheduler")
    if sched:
        sched.shutdown(wait=False)


async def cmd_salud(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    config: Config = context.bot_data["config"]
    if not _es_usuario_autorizado(update, config) or not update.message:
        return

    nut = await salud.resumen_nutricion_hoy(config.db_path, config.timezone)
    gust = await salud.estado_gustitos(config.db_path, config.timezone)
    dias_txt = f"{gust['dias_sin_gustito']} día(s)" if gust["dias_sin_gustito"] is not None else "sin registros aún"
    comidas = nut.get("comidas", [])
    if comidas:
        detalle = "\n".join(
            f"  • [{c['hora'] or '--:--'}] {c['momento']}: {c['descripcion']} ({c['kcal']:.0f} kcal, {c['proteina_g']}g P)"
            for c in comidas
        )
        bloque_comidas = f"\n\n🍽 <b>Comidas de hoy ({len(comidas)}):</b>\n{detalle}"
    else:
        bloque_comidas = "\n\n🍽 Sin comidas registradas hoy."

    await update.message.reply_text(
        f"🥗 <b>Salud y nutrición ({nut['fecha']})</b>\n"
        f"• Calorías hoy: <code>{nut['total_kcal']:.0f} kcal</code> (quedan {nut['restante_kcal']:.0f} kcal)\n"
        f"• Macros: P {nut['proteina_g']}g · C {nut['carbos_g']}g · G {nut['grasas_g']}g\n"
        f"• Días sin gustito: {dias_txt} (7d: {gust['gustitos_ultimos_7_dias']} · 30d: {gust['gustitos_ultimos_30_dias']})"
        f"{bloque_comidas}",
        parse_mode="HTML",
    )


def build_application(config: Config) -> Application:
    """Construye la aplicación de Telegram con sus handlers y scheduler."""
    app = (
        Application.builder()
        .token(config.telegram_bot_token)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    app.bot_data["config"] = config

    app.add_handler(CommandHandler(["start", "ayuda", "help"], cmd_start))
    app.add_handler(CommandHandler("hoy", cmd_hoy))
    app.add_handler(CommandHandler("balance", cmd_balance))
    app.add_handler(CommandHandler(["presupuesto", "presupuestos"], cmd_presupuesto))
    app.add_handler(CommandHandler("tareas", cmd_tareas))
    app.add_handler(CommandHandler("compras", cmd_compras))
    app.add_handler(CommandHandler("areas", cmd_areas))
    app.add_handler(CommandHandler("salud", cmd_salud))
    app.add_handler(CommandHandler("exportar", cmd_exportar))
    app.add_handler(CommandHandler("memoria", cmd_memoria))
    app.add_handler(CommandHandler("estado", cmd_estado))
    app.add_handler(CommandHandler("voz", cmd_voz))
    app.add_handler(CommandHandler("backup", cmd_backup))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, handle_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.COMMAND, cmd_desconocido))

    return app
