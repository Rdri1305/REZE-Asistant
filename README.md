# REZE — Asistente Personal

Asistente personal modular en Python para organizar finanzas, tareas, horario (Google Calendar), compras y proyectos personales vía Telegram con soporte multi-proveedor de IA.

Ver [SPEC.md](SPEC.md) para la especificación completa y [ESTADO.md](ESTADO.md) para el progreso actual.

## Configuración rápida

### 1. Crear entorno virtual e instalar dependencias
```bash
python -m venv .venv
# En Windows (PowerShell):
.venv\Scripts\Activate.ps1
# En Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configurar `.env`
Copia `.env.example` como `.env` (ignorado por Git) y completa tus claves:

- `TELEGRAM_BOT_TOKEN`: créalo hablando con `@BotFather` en Telegram (`/newbot`).
- `TELEGRAM_ALLOWED_USER_ID`: tu ID numérico de Telegram (consíguelo con `@userinfobot`). El bot ignorará a cualquier otro usuario.
- **Proveedores de IA** *(configura al menos uno; REZE rota automáticamente en este orden si alguno falla)*:
  1. `GEMINI_API_KEYS` (o `GEMINI_API_KEY`): claves de [Google AI Studio](https://aistudio.google.com/) separadas por coma.
  2. `GROQ_API_KEY`: clave gratis de [Groq Console](https://console.groq.com/keys) (ej. modelo `openai/gpt-oss-120b`).
  3. `OPENROUTER_API_KEY`: clave de [OpenRouter](https://openrouter.ai/keys) (soporta modelos `:free`).

### 3. Personalizar memoria y personalidad *(opcional)*
Copia las plantillas de ejemplo (los archivos reales están en `.gitignore` para no subir tus datos a GitHub):
```bash
cp personalidad.example.md personalidad.md
cp contexto.example.md contexto.md
```

### 4. Ejecutar
```bash
python main.py
```

Al iniciar por primera vez se creará automáticamente la base de datos SQLite (`reze.db`) con las categorías y áreas iniciales.
