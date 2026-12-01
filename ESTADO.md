# Estado del Proyecto — REZE

> Resumen rápido de lo ya implementado vs. lo que falta por construir.
> Para el detalle completo de reglas, historias y arquitectura, ver [SPEC.md](SPEC.md).

---

## 1. Lo que ya está hecho y funcionando (Fase 1)

### Estructura y seguridad
- Carpeta dedicada `reze/` lista para subir a GitHub.
- [.gitignore](.gitignore) protege datos sensibles (`.env`, `reze.db`, `contexto.md`, `personalidad.md`, `bloques.yaml`, `credentials.json`, `token.json`, `backups/`).
- Plantillas públicas comentadas: [.env.example](.env.example), [contexto.example.md](contexto.example.md), [personalidad.example.md](personalidad.example.md), [README.md](README.md).
- Entorno virtual `.venv` creado en Windows con todas las dependencias de [requirements.txt](requirements.txt) instaladas.

### Base de datos SQLite ([src/db.py](src/db.py) → `reze.db`)
Esquema inicial creado en modo WAL con las tablas:
- `categorias` (precargada con gastos e ingresos iniciales, incluyendo *Ocio* para videojuegos).
- `transacciones` (montos en céntimos y borrado lógico).
- `resumenes_mensuales` (tabla lista para guardar cierres mensuales).
- `tareas`, `areas` (6 áreas precargadas), `sesiones`, `lista_compras`, `mensajes_pendientes`, `historial_chat`.

### Motor de IA y Bot ([src/ia.py](src/ia.py), [src/bot.py](src/bot.py), [src/finanzas.py](src/finanzas.py), [src/config.py](src/config.py), [main.py](main.py))
- **Bot de Telegram** exclusivo para tu `TELEGRAM_ALLOWED_USER_ID` (ignora a otros usuarios).
- **Comandos rápidos:** `/start`, `/ayuda`, `/balance` (calculado directo con SQL, 0 tokens).
- **Finanzas por lenguaje natural:** registrar, editar, borrar lógico, consultar totales y listar movimientos.
- **Multi-proveedor con respaldo automático:** Gemini (soporta múltiples claves en `GEMINI_API_KEYS`) → Groq (`openai/gpt-oss-120b`, probado en vivo desde tu teléfono) → OpenRouter.
- **Memoria de corto plazo:** últimos 10 mensajes en `historial_chat`.
- **Lectura de contexto y personalidad:** si existen `personalidad.md` y `contexto.md`, se inyectan en cada llamada.
- **Cola de fallos:** si los proveedores de IA fallan, el mensaje se guarda en `mensajes_pendientes`.

---

## 2. Lo que falta por hacer

### Fase 2: Tareas, Recordatorios, Compras y Memoria Dinámica — *Implementada (pendiente prueba en vivo)*
- [x] Lógica de prioridades de tareas (vencidas → fecha límite cercana → más cortas → más antiguas), división > 2 h y **tareas recurrentes**.
- [x] **Recordatorios puntuales** (tabla `recordatorios` y herramientas; el envío automático por horario se activa con el scheduler de Fase 3).
- [x] **Préstamos / deudas** ("le presté 20 a Carlos") + **presupuestos por categoría** + `/exportar` CSV.
- [x] Módulo `lista_compras`: anotar productos con precio estimado, recordatorios recurrentes cada *N* días y paso automático a gasto real en `transacciones` al comprarlo.
- [x] Herramientas para `contexto.md` y `personalidad.md` + **compactación de memoria**.
- [x] Tests unitarios con `pytest` para finanzas y prioridades (`3 passed`).
- [x] Nuevos comandos rápidos en Telegram: `/tareas`, `/compras`, `/exportar`, `/memoria`.

### Fase 3: Google Calendar, Voz de Entrada, Noticias, Clima y Automatizaciones — *Implementada (pendiente conectar `credentials.json`)*
- [x] Conexión de lectura con Google Calendar API + clasificador `bloques.yaml` + [bloques.example.yaml](bloques.example.yaml) + huecos libres.
- [x] Transcripción de **notas de voz de Telegram** (Groq `whisper-large-v3-turbo` / Gemini).
- [x] Resumen diario de **noticias por RSS** (Perú + Mundo) y **clima de Lima** (Open-Meteo).
- [x] Funciones deterministas (Python + SQL) para guardar resumen semanal y cierre mensual en `resumenes_mensuales`.
- [x] Scheduler (`APScheduler`) con **catch-up** (`jobs_ejecutados` + `misfire_grace_time`) para `07:00`, `21:00` (con botones táctiles), domingo `22:00`, último día del mes `23:00` y recordatorios cada minuto.
- [x] Nuevo comando `/hoy` + tests con `pytest` (`6 passed`).

### Fase 4: Áreas Personales, Voz de Salida, Backups (5 TB) y Despliegue Linux (v1.5) — *Implementada*
- [x] Sesiones de áreas personales con **modo foco** y **métricas de salida** (páginas, capítulos, videos).
- [x] Respuesta con voz (`edge-tts`, activable con `/voz` o `VOICE_REPLY_ENABLED`; RVC `.pth`/`.index` queda opcional para Ryzen 5).
- [x] Comando `/estado` con monitor del servidor (CPU, RAM, disco, temperatura en Linux, proveedor IA activo, cola y último backup).
- [x] Backup diario automático (03:00) comprimido y cifrado con Fernet/PBKDF2 + prueba de restauración verificada en `pytest` (subida a Google Drive 5 TB vía `rclone` o API cuando conectes `credentials.json`).
- [x] Servicio `systemd` ([deploy/reze.service](deploy/reze.service)), [CONTRIBUTING.md](CONTRIBUTING.md) y [LICENSE](LICENSE) (MIT).
- [x] Tests unitarios completos: `9 passed` (`pytest -v`).

### Fase 5: Salud, Mediciones, Sueño y Nutrición Dinámica (v1.5) — *Implementada*
- [x] Tabla `mediciones` (historial por fecha: peso, cintura, cuello, `% de grasa` US Navy y comparación de progreso) y `registro_sueno` (cálculo de horas y detección de desvelo).
- [x] Catálogo nutricional en 3 tablas (`alimentos`, `recetas`, `receta_ingredientes`) categorizado por momento y tipo, con ajuste de porciones.
- [x] Tabla `registro_comidas`: conteo diario de kcal/macros, readaptación dinámica de cena/piqueos y contador semanal/mensual de **gustitos** (`es_gustito = 1`).
- [x] Comando `/salud` + suite completa de tests: **`12 passed`** (`pytest -v`).
