# Bitácora Técnica y Contexto — Proyecto REZE

> Archivo de contexto y registro histórico para continuar el diseño o desarrollo con otra IA (ej. Gemini) sin perder el hilo de lo construido, decisiones tomadas y problemas ya resueltos.

---

## 1. Resumen del proyecto
- **Nombre:** REZE (Asistente Personal vía Telegram).
- **Repo público:** `https://github.com/Rdri1305/REZE-Asistant` (licencia MIT).
- **Principio central:** **La IA no calcula; el código Python + SQLite sí.** Sumas en céntimos, prioridades de tareas, huecos de Google Calendar, `%` de grasa, calorías restantes y cierres mensuales son 100% deterministas. La IA solo clasifica intenciones, elige herramientas (*function calling*) y redacta respuestas con la personalidad de Reze.
- **Hardware:**
  - **Actual:** PC/laptop secundaria con Linux (`mandarinas-domain`, Intel i3, ~89 MB RAM en reposo, corriendo `systemd` 24/7 junto a servidores de juegos).
  - **Futuro planeado:** AMD Ryzen 5 (para correr IA local vía Ollama y conversión de voz RVC con holgura).

---

## 2. Lo que ya está programado y probado (`16 passed` en `pytest`)

| Fase | Módulos y archivos | Estado |
|---|---|---|
| **Fase 1** | `main.py`, `src/config.py`, `src/db.py`, `src/finanzas.py`, `src/ia.py`, `src/bot.py` | ✅ Completada. Bot exclusivo para `TELEGRAM_ALLOWED_USER_ID`, finanzas en céntimos, borrado lógico, multi-proveedor IA (Gemini → Groq → OpenRouter). |
| **Fase 2** | `src/tareas.py`, `src/compras.py`, `src/recordatorios.py`, `src/prestamos.py`, `src/memoria.py` | ✅ Completada. Tareas (prioridad: vencidas → fecha límite → más cortas → más antiguas; recurrentes), lista de compras recurrente con paso a gasto, préstamos, presupuestos, `/exportar` CSV, memoria en `contexto.md` y compactación de `historial_chat`. |
| **Fase 3** | `src/calendario.py`, `src/info_diaria.py`, `src/scheduler.py`, `bloques.example.yaml`, `conectar_calendar.py` | ✅ Completada. Lectura de Google Calendar, huecos libres con márgenes (30m antes GYM, 90m regreso U), clima de Lima (Open-Meteo), RSS noticias (Perú + Mundo), notas de voz de entrada (Groq `whisper-large-v3-turbo`), `APScheduler` con *catch-up* (`jobs_ejecutados`) y botones táctiles a las 21:00. |
| **Fase 4** | `src/areas.py`, `src/voz.py`, `src/sistema.py`, `src/backup.py`, `deploy/reze.service`, `deploy/rvc_convert.py` | ✅ Completada. Áreas personales con modo foco (`/areas`), voz de salida (`edge-tts` + puente RVC opcional en Python 3.10), `/estado` (CPU/RAM/disco/temp), backups comprimidos y cifrados (`Fernet` + `PBKDF2`, prueba de restauración OK), subida opcional por `rclone` a Drive 5 TB. |
| **Fase 5** | `src/salud.py`, `src/fechas.py` | ✅ Completada. Mediciones (`% grasa` US Navy + deltas), registro de sueño y desvelo, catálogo precargado (`alimentos` + `recetas` desde `nutricion.md`), contador de **gustitos**, fechas importantes/cumpleaños con aviso anticipado y evolución automática de `personalidad.md` cada 8 mensajes. |

---

## 3. Tropiezos técnicos encontrados y cómo se resolvieron

1. **Google Cloud Prepay `402 RESOURCE_EXHAUSTED`:**
   - El proyecto en AI Studio tenía facturación *Cloud Prepay* con saldo `PEN 0.00` (aun teniendo S/ 34.52 de créditos mensuales promocionales de Google Developer Program, prepago exige saldo cargado > $0).
   - **Solución:** Se dejó `GEMINI_API_KEY=` vacío temporalmente y se agregó soporte multi-proveedor con **Groq** y **OpenRouter**.
2. **Modelo de Groq `llama-3.3-70b-versatile` `404 Not Found`:**
   - Ya no estaba disponible en la cuenta; se consultó `/models` de Groq y se cambió a `openai/gpt-oss-120b` con fallback a `openai/gpt-oss-20b` y `qwen/qwen3.8-27b`.
3. **Groq `400 Tool call validation failed`:**
   - Algunos modelos envían `null` en parámetros opcionales.
   - **Solución:** `_openai_tools()` en `src/ia.py` transforma automáticamente propiedades no requeridas a `["tipo", "null"]`.
4. **Groq `429 Rate limit (ITPM: 7,000 tokens/min)` y `TimeoutError` de 25 s:**
   - Enviar las ~38 herramientas juntas consumía ~6,604 tokens por petición, y `AsyncOpenAI` traía `max_retries=2` durmiendo 25+ segundos al recibir `429`.
   - **Solución:** `max_retries=0` + **enrutamiento ligero de herramientas (`_seleccionar_tools`)** que envía solo el grupo relevante al mensaje (~1,200–1,800 tokens) + historial reducido a 6 mensajes.
5. **Bug de fin de mes en `cerrar_mes` (`2026-11-31`):**
   - Hardcodear `-31` fallaba en meses de 28/29/30 días.
   - **Solución:** `calendar.monthrange(anio, num_mes)[1]`.
6. **Bloqueo de archivo `reze.db` en Windows al limpiar backup temporal:**
   - `with sqlite3.connect(...)` no cierra la conexión en Python.
   - **Solución:** `contextlib.closing(sqlite3.connect(...))`.
7. **OAuth de Google Calendar bloqueando arranque en segundo plano:**
   - `run_local_server` detenía el bot hasta autorizar en navegador.
   - **Solución:** Se extrajo `conectar_calendar.py` para generar `token.json` aparte.
8. **Doble instancia en Linux (`409 Conflict`):**
   - Corría un `python main.py` manual junto al servicio `systemd`.
   - **Solución:** `pkill -f "main.py"; sudo systemctl restart reze`.
9. **Voz de salida (`edge-tts` + RVC):**
   - `reply_voice` sin nombre de archivo descartaba MP3 → cambiado a `reply_audio(..., filename="reze.mp3")`.
   - `edge-tts` leía emojis en voz alta (*"cara feliz con ojos sonrientes"*) → regex en `limpiar_markdown_para_tts()` elimina emojis Unicode.
   - `rvc-python` no instala en Python 3.14 (`fairseq==0.12.2` / `numpy<=1.25.3`) → micro-entorno aparte `~/.rvc-venv` en Python 3.10 vía `uv` llamado por subproceso (`deploy/rvc_convert.py`), instalando `setuptools<80` (por `pkg_resources`) y parcheando `torch.load(..., weights_only=False)` para PyTorch 2.6+.
   - Modelo RVC en inglés (`RezeENCSM`) sonaba metálico en español con `index_rate=0.6` y `pitch=3` → suavizado a `index_rate=0.2`, `protect=0.5`, `pitch=0` y voz base `es-MX-DaliaNeural`.
10. **REZE interrogando al usuario en comidas y adivinando `LSK`:**
    - Las tablas `alimentos`/`recetas` estaban vacías y `LSK` no tenía detalle en `contexto.md`.
    - **Solución:** Precarga de recetas/alimentos desde `nutricion.md`, regla de estimar calorías/momento sin interrogar, y rutina real de `entrenamiento.md` cargada en `contexto.md` (renombrando `LSK` a `Leon`).

---

## 4. Ideas pendientes / Backlog (para seguir diseñando)
- **Atajos deterministas (regex/plantillas)** antes de la IA para gastos simples (`"gasté X en Y"`) y comidas con gramos exactos (regla de tres en Python = 0 tokens).
- **IA local en Ryzen 5 (Ollama):** conectar `AsyncOpenAI(base_url="http://localhost:11434/v1")` cuando migre de hardware.
- **Dashboard web v2 (solo lectura)** sobre `reze.db` + escritura opcional en sub-calendario `REZE` de Google Calendar + OCR de boletas.
- **Otros módulos v2+:** correo U / Classroom, métricas de stock Maker (filamento 3D), gamificación/XP.
