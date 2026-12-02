"""Cliente multi-proveedor (Gemini, Groq y OpenRouter) con function calling para REZE."""

import asyncio
from datetime import datetime
import json
import logging
from typing import Any

from google import genai
from google.genai import types
from openai import AsyncOpenAI

from src.config import Config
from src.db import get_db
from src import areas, calendario, compras, fechas, finanzas, memoria, prestamos, recordatorios, salud, tareas

logger = logging.getLogger(__name__)

MAX_TOOL_TURNS = 5
PROVIDER_TIMEOUT_SEC = 25.0

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "registrar_transaccion",
        "description": "Registra un gasto o ingreso en soles (PEN) en la base de datos.",
        "parameters": {
            "type": "object",
            "properties": {
                "tipo": {
                    "type": "string",
                    "enum": ["gasto", "ingreso"],
                    "description": "Si es un gasto o un ingreso.",
                },
                "monto": {
                    "type": "number",
                    "description": "Monto en soles mayor a 0 (ej. 15.5).",
                },
                "categoria": {
                    "type": "string",
                    "description": (
                        "Categoría de gasto (Comida, Golosinas, Transporte, Universidad, "
                        "Ocio, Servicios, Salud, Otros) o ingreso (Trabajos, Mesada/Apoyo, Otros ingresos)."
                    ),
                },
                "concepto": {
                    "type": "string",
                    "description": "Descripción corta del movimiento (ej. almuerzo, taxi, pago freelance).",
                },
                "fecha": {
                    "type": "string",
                    "description": "Fecha en formato YYYY-MM-DD. Si no se indica, omitir para usar hoy.",
                },
                "razon": {
                    "type": "string",
                    "description": "Razón o motivo opcional del gasto/ingreso.",
                },
                "metodo_pago": {
                    "type": "string",
                    "description": "Método de pago opcional (ej. yape, efectivo, tarjeta).",
                },
            },
            "required": ["tipo", "monto", "categoria", "concepto"],
        },
    },
    {
        "name": "editar_transaccion",
        "description": "Edita un registro financiero existente por su ID.",
        "parameters": {
            "type": "object",
            "properties": {
                "tx_id": {"type": "integer", "description": "ID de la transacción."},
                "monto": {"type": "number", "description": "Nuevo monto en soles."},
                "categoria": {"type": "string", "description": "Nueva categoría."},
                "concepto": {"type": "string", "description": "Nuevo concepto."},
                "fecha": {"type": "string", "description": "Nueva fecha YYYY-MM-DD."},
                "razon": {"type": "string", "description": "Nueva razón."},
                "metodo_pago": {"type": "string", "description": "Nuevo método de pago."},
            },
            "required": ["tx_id"],
        },
    },
    {
        "name": "eliminar_transaccion",
        "description": "Elimina (borrado lógico) una transacción por su ID.",
        "parameters": {
            "type": "object",
            "properties": {
                "tx_id": {"type": "integer", "description": "ID de la transacción a borrar."},
            },
            "required": ["tx_id"],
        },
    },
    {
        "name": "consultar_finanzas",
        "description": "Calcula totales de ingresos, gastos, balance y desglose por categoría en un rango de fechas.",
        "parameters": {
            "type": "object",
            "properties": {
                "desde": {"type": "string", "description": "Fecha inicio YYYY-MM-DD."},
                "hasta": {"type": "string", "description": "Fecha fin YYYY-MM-DD."},
                "categoria": {"type": "string", "description": "Filtrar por categoría (opcional)."},
                "tipo": {
                    "type": "string",
                    "enum": ["gasto", "ingreso"],
                    "description": "Filtrar por gasto o ingreso (opcional).",
                },
            },
            "required": ["desde", "hasta"],
        },
    },
    {
        "name": "listar_transacciones",
        "description": "Lista las transacciones registradas en un rango de fechas (incluye sus IDs).",
        "parameters": {
            "type": "object",
            "properties": {
                "desde": {"type": "string", "description": "Fecha inicio YYYY-MM-DD."},
                "hasta": {"type": "string", "description": "Fecha fin YYYY-MM-DD."},
                "categoria": {"type": "string", "description": "Filtrar por categoría (opcional)."},
                "limite": {"type": "integer", "description": "Cantidad máxima a mostrar (defecto 20)."},
            },
            "required": ["desde", "hasta"],
        },
    },
    {
        "name": "definir_presupuesto",
        "description": "Define o actualiza un presupuesto mensual (en soles) para una categoría de gasto.",
        "parameters": {
            "type": "object",
            "properties": {
                "categoria": {"type": "string", "description": "Categoría de gasto (ej. Ocio, Golosinas)."},
                "limite": {"type": "number", "description": "Tope mensual en soles."},
            },
            "required": ["categoria", "limite"],
        },
    },
    {
        "name": "estado_presupuestos",
        "description": "Muestra cuánto se ha gastado este mes frente a cada presupuesto configurado.",
        "parameters": {
            "type": "object",
            "properties": {
                "mes": {"type": "string", "description": "Mes YYYY-MM (opcional, por defecto mes actual)."},
            },
        },
    },
    {
        "name": "crear_tarea",
        "description": "Crea una tarea (universidad, proyecto o personal), opcionalmente recurrente.",
        "parameters": {
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Título de la tarea."},
                "tipo": {
                    "type": "string",
                    "enum": ["universidad", "proyecto", "personal"],
                    "description": "Ámbito de la tarea.",
                },
                "fecha_limite": {"type": "string", "description": "Fecha límite YYYY-MM-DD (opcional)."},
                "duracion_min": {"type": "integer", "description": "Duración estimada en minutos (opcional)."},
                "es_grupal": {"type": "boolean", "description": "Si es trabajo en grupo."},
                "descripcion": {"type": "string", "description": "Detalle adicional (opcional)."},
                "cada_dias": {"type": "integer", "description": "Si se repite cada N días (opcional)."},
            },
            "required": ["titulo", "tipo"],
        },
    },
    {
        "name": "listar_tareas",
        "description": "Lista tareas ordenadas por prioridad (vencidas, fecha límite, duración, antigüedad).",
        "parameters": {
            "type": "object",
            "properties": {
                "estado": {
                    "type": "string",
                    "enum": ["pendiente", "en_progreso", "completada", "descartada", "activas"],
                    "description": "Filtro de estado (por defecto pendiente).",
                },
                "tipo": {
                    "type": "string",
                    "enum": ["universidad", "proyecto", "personal"],
                    "description": "Filtrar por tipo (opcional).",
                },
            },
        },
    },
    {
        "name": "actualizar_tarea",
        "description": "Actualiza el estado, fecha límite o duración de una tarea por su ID.",
        "parameters": {
            "type": "object",
            "properties": {
                "tarea_id": {"type": "integer", "description": "ID de la tarea."},
                "estado": {
                    "type": "string",
                    "enum": ["pendiente", "en_progreso", "completada", "descartada"],
                },
                "fecha_limite": {"type": "string", "description": "Nueva fecha YYYY-MM-DD."},
                "duracion_min": {"type": "integer", "description": "Nueva duración en minutos."},
                "titulo": {"type": "string", "description": "Nuevo título."},
            },
            "required": ["tarea_id"],
        },
    },
    {
        "name": "eliminar_tarea",
        "description": "Descarta una tarea por su ID. Si está vencida requiere confirmado=true.",
        "parameters": {
            "type": "object",
            "properties": {
                "tarea_id": {"type": "integer", "description": "ID de la tarea."},
                "confirmado": {"type": "boolean", "description": "True solo si el usuario confirmó borrarla."},
            },
            "required": ["tarea_id"],
        },
    },
    {
        "name": "anotar_compra",
        "description": "Agrega un producto a la lista de compras, opcionalmente con precio estimado o recurrencia.",
        "parameters": {
            "type": "object",
            "properties": {
                "producto": {"type": "string", "description": "Nombre del producto."},
                "precio_estimado": {"type": "number", "description": "Precio estimado en soles (opcional)."},
                "categoria": {"type": "string", "description": "Categoría de gasto (opcional)."},
                "nota": {"type": "string", "description": "Marca o tienda (opcional)."},
                "cada_dias": {"type": "integer", "description": "Si se compra cada N días (opcional)."},
                "proxima_fecha": {"type": "string", "description": "Fecha de próximo aviso YYYY-MM-DD (opcional)."},
            },
            "required": ["producto"],
        },
    },
    {
        "name": "listar_compras",
        "description": "Lista los productos pendientes o comprados de la lista de compras con su total estimado.",
        "parameters": {
            "type": "object",
            "properties": {
                "estado": {"type": "string", "enum": ["pendiente", "comprado"]},
            },
        },
    },
    {
        "name": "marcar_comprado",
        "description": "Marca un ítem de la lista de compras como comprado y lo registra como gasto real.",
        "parameters": {
            "type": "object",
            "properties": {
                "compra_id": {"type": "integer", "description": "ID del ítem en lista_compras."},
                "precio_real": {"type": "number", "description": "Precio pagado en soles (opcional si ya tenía estimado)."},
                "registrar_gasto": {"type": "boolean", "description": "Si se registra en transacciones (defecto true)."},
                "categoria": {"type": "string", "description": "Categoría del gasto (opcional)."},
            },
            "required": ["compra_id"],
        },
    },
    {
        "name": "crear_recordatorio",
        "description": "Crea un recordatorio puntual para una fecha y hora exacta.",
        "parameters": {
            "type": "object",
            "properties": {
                "mensaje": {"type": "string", "description": "Qué recordar."},
                "disparar_en": {"type": "string", "description": "Fecha y hora ISO YYYY-MM-DDTHH:MM."},
            },
            "required": ["mensaje", "disparar_en"],
        },
    },
    {
        "name": "listar_recordatorios",
        "description": "Lista los recordatorios puntuales pendientes.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "registrar_prestamo",
        "description": "Registra dinero que el usuario prestó ('me_deben') o dinero que debe ('debo').",
        "parameters": {
            "type": "object",
            "properties": {
                "tipo": {"type": "string", "enum": ["me_deben", "debo"]},
                "persona": {"type": "string", "description": "Nombre de la persona."},
                "monto": {"type": "number", "description": "Monto en soles."},
                "concepto": {"type": "string", "description": "Motivo (opcional)."},
                "fecha_limite": {"type": "string", "description": "Fecha estimada de pago YYYY-MM-DD (opcional)."},
            },
            "required": ["tipo", "persona", "monto"],
        },
    },
    {
        "name": "listar_prestamos",
        "description": "Lista los préstamos o deudas pendientes.",
        "parameters": {
            "type": "object",
            "properties": {"saldado": {"type": "boolean"}},
        },
    },
    {
        "name": "saldar_prestamo",
        "description": "Marca un préstamo o deuda como pagado/cobrado por su ID.",
        "parameters": {
            "type": "object",
            "properties": {"prestamo_id": {"type": "integer"}},
            "required": ["prestamo_id"],
        },
    },
    {
        "name": "guardar_memoria",
        "description": "Guarda un dato importante del usuario a largo plazo en contexto.md.",
        "parameters": {
            "type": "object",
            "properties": {"texto": {"type": "string"}},
            "required": ["texto"],
        },
    },
    {
        "name": "ver_memoria",
        "description": "Lee lo guardado en contexto.md.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "olvidar_memoria",
        "description": "Elimina un dato de contexto.md.",
        "parameters": {
            "type": "object",
            "properties": {"texto": {"type": "string"}},
            "required": ["texto"],
        },
    },
    {
        "name": "actualizar_personalidad",
        "description": "Agrega un rasgo o ajuste de evolución a personalidad.md.",
        "parameters": {
            "type": "object",
            "properties": {"rasgo": {"type": "string"}},
            "required": ["rasgo"],
        },
    },
    {
        "name": "obtener_agenda",
        "description": "Lee eventos de Google Calendar, calcula huecos libres y sugiere tareas para una fecha YYYY-MM-DD.",
        "parameters": {
            "type": "object",
            "properties": {
                "fecha": {"type": "string", "description": "Fecha YYYY-MM-DD (por defecto hoy)."},
            },
        },
    },
    {
        "name": "que_hago_ahora",
        "description": "Recomienda qué tarea hacer según los minutos libres disponibles ahora.",
        "parameters": {
            "type": "object",
            "properties": {
                "minutos_disponibles": {"type": "integer", "description": "Minutos libres."},
            },
            "required": ["minutos_disponibles"],
        },
    },
    {
        "name": "clasificar_evento",
        "description": "Guarda en bloques.yaml si un evento del Calendar es 'fijo' o 'flexible'.",
        "parameters": {
            "type": "object",
            "properties": {
                "titulo": {"type": "string"},
                "tipo": {"type": "string", "enum": ["fijo", "flexible"]},
                "margen_antes_min": {"type": "integer"},
                "margen_despues_min": {"type": "integer"},
            },
            "required": ["titulo", "tipo"],
        },
    },
    {
        "name": "registrar_sesion",
        "description": "Registra tiempo dedicado a un área personal (Manga, Música, Canal, Desarrollo, Maker, Memoria) y opcionalmente métricas de salida.",
        "parameters": {
            "type": "object",
            "properties": {
                "area": {"type": "string", "description": "Nombre del área."},
                "duracion_min": {"type": "integer", "description": "Minutos dedicados."},
                "nota": {"type": "string", "description": "Detalle de lo trabajado (opcional)."},
                "fecha": {"type": "string", "description": "Fecha YYYY-MM-DD (opcional)."},
                "cantidad": {"type": "number", "description": "Cantidad producida (ej. 3 páginas)."},
                "unidad": {"type": "string", "description": "Unidad (ej. páginas, videos, canciones)."},
            },
            "required": ["area", "duracion_min"],
        },
    },
    {
        "name": "progreso_areas",
        "description": "Muestra las horas hechas esta semana vs la meta de cada área personal.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "iniciar_foco",
        "description": "Inicia un temporizador de modo foco en un área personal.",
        "parameters": {
            "type": "object",
            "properties": {
                "area": {"type": "string"},
                "nota": {"type": "string"},
            },
            "required": ["area"],
        },
    },
    {
        "name": "terminar_foco",
        "description": "Finaliza el modo foco activo y registra automáticamente los minutos transcurridos.",
        "parameters": {
            "type": "object",
            "properties": {
                "cantidad": {"type": "number"},
                "unidad": {"type": "string"},
                "nota": {"type": "string"},
            },
        },
    },
    {
        "name": "registrar_medicion",
        "description": "Registra peso, cintura, cuello y calcula % de grasa corporal.",
        "parameters": {
            "type": "object",
            "properties": {
                "peso_kg": {"type": "number"},
                "cintura_cm": {"type": "number"},
                "cuello_cm": {"type": "number"},
                "altura_cm": {"type": "number"},
                "porcentaje_grasa": {"type": "number"},
                "nota": {"type": "string"},
            },
            "required": ["peso_kg"],
        },
    },
    {
        "name": "registrar_sueno",
        "description": "Registra hora de dormir y despertar (HH:MM) y detecta desvelo.",
        "parameters": {
            "type": "object",
            "properties": {
                "hora_dormir": {"type": "string", "description": "HH:MM (24h)."},
                "hora_despertar": {"type": "string", "description": "HH:MM (24h)."},
            },
            "required": ["hora_dormir", "hora_despertar"],
        },
    },
    {
        "name": "agregar_receta",
        "description": "Guarda o actualiza una receta/plato en el catálogo nutricional.",
        "parameters": {
            "type": "object",
            "properties": {
                "nombre": {"type": "string"},
                "categoria": {
                    "type": "string",
                    "enum": ["desayuno", "almuerzo", "cena", "piqueo", "postre", "gustito"],
                },
                "kcal": {"type": "number"},
                "proteina_g": {"type": "number"},
                "es_gustito": {"type": "boolean"},
            },
            "required": ["nombre", "categoria", "kcal"],
        },
    },
    {
        "name": "sugerir_comidas",
        "description": "Sugiere platos del catálogo ajustando porciones a las kcal restantes.",
        "parameters": {
            "type": "object",
            "properties": {
                "categoria": {
                    "type": "string",
                    "enum": ["desayuno", "almuerzo", "cena", "piqueo", "postre", "gustito"],
                },
                "kcal_objetivo": {"type": "number"},
            },
            "required": ["categoria", "kcal_objetivo"],
        },
    },
    {
        "name": "registrar_comida",
        "description": "Registra una comida o gustito del día con sus kcal y macros, devolviendo kcal restantes.",
        "parameters": {
            "type": "object",
            "properties": {
                "momento": {
                    "type": "string",
                    "enum": ["desayuno", "almuerzo", "cena", "piqueo", "gustito"],
                },
                "descripcion": {"type": "string"},
                "kcal": {"type": "number"},
                "proteina_g": {"type": "number"},
                "es_gustito": {"type": "boolean"},
            },
            "required": ["momento", "descripcion", "kcal"],
        },
    },
    {
        "name": "resumen_nutricion_hoy",
        "description": "Muestra las kcal y macros consumidos hoy, la lista de comidas de hoy y cuánto falta.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "listar_comidas",
        "description": "Lista las comidas de una fecha (por defecto hoy) o busca en el historial cuándo se comió algo.",
        "parameters": {
            "type": "object",
            "properties": {
                "fecha": {"type": "string", "description": "Fecha YYYY-MM-DD (opcional; si se omite usa hoy)."},
                "query": {"type": "string", "description": "Palabra clave para buscar cuándo se comió algo (ej. pizza, sopita)."},
                "limite": {"type": "integer", "description": "Máximo de resultados (opcional)."},
            },
        },
    },
    {
        "name": "editar_comida",
        "description": "Edita una comida registrada (por ID) para corregir descripción, momento, kcal o proteína.",
        "parameters": {
            "type": "object",
            "properties": {
                "comida_id": {"type": "integer"},
                "momento": {"type": "string", "enum": ["desayuno", "almuerzo", "cena", "piqueo", "gustito"]},
                "descripcion": {"type": "string"},
                "kcal": {"type": "number"},
                "proteina_g": {"type": "number"},
                "es_gustito": {"type": "boolean"},
            },
            "required": ["comida_id"],
        },
    },
    {
        "name": "eliminar_comida",
        "description": "Elimina lógicamente una comida registrada por su ID.",
        "parameters": {
            "type": "object",
            "properties": {"comida_id": {"type": "integer"}},
            "required": ["comida_id"],
        },
    },
    {
        "name": "estado_gustitos",
        "description": "Cuenta los gustitos (antojos) recientes y días sin gustito.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "agregar_fecha_importante",
        "description": "Guarda un cumpleaños, aniversario o evento anual importante con aviso anticipado.",
        "parameters": {
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Ej. Cumpleaños de mamá."},
                "dia": {"type": "integer"},
                "mes": {"type": "integer"},
                "anio": {"type": "integer"},
                "categoria": {"type": "string", "enum": ["cumpleanos", "aniversario", "evento"]},
            },
            "required": ["titulo", "dia", "mes"],
        },
    },
    {
        "name": "listar_fechas_importantes",
        "description": "Lista todas las fechas importantes guardadas.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "buscar_receta",
        "description": "Busca platos o alimentos en la base de datos por nombre para conocer sus kcal y proteína.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Palabra clave (ej. sopa, pollo, galleta)."}},
            "required": ["query"],
        },
    },
]


_TOOL_GROUPS: dict[str, tuple[tuple[str, ...], set[str]]] = {
    "finanzas": (
        ("gast", "pag", "soles", "s/", "ingres", "plata", "dinero", "yape", "efectivo", "tarjeta",
         "presupuesto", "balance", "prest", "debo", "debe", "cobr", "almuerz", "taxi", "pasaje", "transacci", "eran"),
        {
            "registrar_transaccion", "editar_transaccion", "eliminar_transaccion",
            "consultar_finanzas", "listar_transacciones", "definir_presupuesto",
            "estado_presupuestos", "registrar_prestamo", "listar_prestamos", "saldar_prestamo",
        },
    ),
    "tareas_agenda": (
        ("tarea", "pendiente", "hacer", "informe", "trabajo", "universidad", "proyecto", "termin", "pospon",
         "olvida", "borra", "agenda", "horario", "calendario", "libre", "hoy", "mañana", "recuérdame",
         "recuerdame", "avísame", "avisame", "recordatorio", "cumple", "aniversario", "fecha"),
        {
            "crear_tarea", "listar_tareas", "actualizar_tarea", "eliminar_tarea",
            "crear_recordatorio", "listar_recordatorios", "obtener_agenda", "que_hago_ahora",
            "clasificar_evento", "agregar_fecha_importante", "listar_fechas_importantes",
        },
    ),
    "compras": (
        ("compr", "lista", "filamento", "tienda", "mercado", "producto", "precio"),
        {"anotar_compra", "listar_compras", "marcar_comprado", "registrar_transaccion"},
    ),
    "salud": (
        ("comi", "comí", "desayun", "almorc", "almorz", "cen", "tomé", "tome", "sopita", "sopa",
         "galleta", "kcal", "calor", "prote", "macro", "peso", "cintura", "cuello", "grasa", "medici",
         "dorm", "sueño", "gustito", "pizza", "hamburguesa", "tequeño", "receta", "kefir", "kéfir", "whey",
         "cuando", "cuándo", "comidas", "piqueo"),
        {
            "registrar_medicion", "registrar_sueno", "agregar_receta", "sugerir_comidas",
            "registrar_comida", "resumen_nutricion_hoy", "listar_comidas", "editar_comida",
            "eliminar_comida", "estado_gustitos", "buscar_receta",
        },
    ),
    "areas_memoria": (
        ("foco", "área", "area", "manga", "white noise", "música", "musica", "guitarra", "canal",
         "stream", "desarrollo", "maker", "anki", "recuerda", "memoria", "personalidad", "sesión", "sesion"),
        {
            "registrar_sesion", "progreso_areas", "iniciar_foco", "terminar_foco",
            "guardar_memoria", "ver_memoria", "olvidar_memoria", "actualizar_personalidad",
        },
    ),
}

_CORE_TOOLS = {"listar_tareas", "obtener_agenda", "guardar_memoria", "registrar_transaccion", "registrar_comida"}


def _seleccionar_tools(mensaje: str) -> list[dict[str, Any]]:
    """Devuelve solo las herramientas relevantes al mensaje para ahorrar tokens."""
    txt = mensaje.lower()
    elegidas: set[str] = set()
    for keywords, names in _TOOL_GROUPS.values():
        if any(kw in txt for kw in keywords):
            elegidas.update(names)

    if not elegidas:
        elegidas = set(_CORE_TOOLS)

    return [spec for spec in TOOL_SPECS if spec["name"] in elegidas]


def _gemini_tools(specs: list[dict[str, Any]]) -> types.Tool:
    declarations = [
        types.FunctionDeclaration(
            name=spec["name"],
            description=spec["description"],
            parameters_json_schema=spec["parameters"],
        )
        for spec in specs
    ]
    return types.Tool(function_declarations=declarations)


def _openai_tools(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tools = []
    for spec in specs:
        params = json.loads(json.dumps(spec["parameters"]))
        required = set(params.get("required", []))
        props = params.get("properties", {})
        for name, prop in props.items():
            if name not in required and isinstance(prop.get("type"), str):
                prop["type"] = [prop["type"], "null"]
                if "enum" in prop and None not in prop["enum"]:
                    prop["enum"].append(None)
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": spec["name"],
                    "description": spec["description"],
                    "parameters": params,
                },
            }
        )
    return tools


def _leer_archivo(path, limite: int) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")[:limite].strip()


def _build_system_prompt(config: Config) -> str:
    ahora = datetime.now(config.timezone)
    personalidad = _leer_archivo(config.personality_path, 3000)
    contexto = _leer_archivo(config.context_path, 6000)

    bloque_personalidad = (
        personalidad
        if personalidad
        else "Eres REZE, un asistente personal amigable, cercano y directo que habla en español."
    )
    bloque_contexto = f"\n\nContexto personal del usuario:\n{contexto}" if contexto else ""

    return (
        f"{bloque_personalidad}\n\n"
        f"Fecha y hora local actual ({config.timezone.key}): {ahora.strftime('%Y-%m-%d %H:%M (%A)')}.\n"
        "Moneda única: Soles peruanos (S/).\n\n"
        "Reglas estrictas:\n"
        "1. NUNCA inventes montos de dinero, fechas exactas ni IDs; si falta el monto de un gasto/ingreso, pregunta.\n"
        "2. Para COMIDAS: NO interrogues al usuario pidiendo calorías ni momento del día. "
        "Usa `buscar_receta` primero o estima las kcal y proteína aproximadas de forma realista, "
        "deduce el `momento` según la hora actual (05-11 desayuno, 11-15:30 almuerzo, 15:30-18:30 piqueo, 18:30-23:30 cena), "
        "regístrala de una vez y dile el estimado natural en tu respuesta.\n"
        "3. Habla natural, fluida y cercana (como una persona real, nunca como un formulario de soporte).\n"
        "4. Si un mensaje incluye varios gastos o ingresos, llama a registrar_transaccion por cada uno.\n"
        "5. Para tareas grupales (es_grupal=true), NO crees subtareas; sugiere un breve ejemplo de cómo repartir el trabajo.\n"
        "6. Si una tarea dura más de 2 horas (sugerir_division=true), sugiere dividirla en bloques.\n"
        "7. Nunca elimines una tarea vencida sin confirmación explícita del usuario.\n"
        "8. Mantén las respuestas cortas y limpias (sin sermones largos).\n"
        "9. Videojuegos, suscripciones de entretenimiento y salidas van en la categoría 'Ocio'."
        f"{bloque_contexto}"
    )


async def _cargar_historial_raw(config: Config, limite: int = 10) -> list[tuple[str, str]]:
    async with get_db(config.db_path) as db:
        cursor = await db.execute(
            """
            SELECT rol, texto FROM (
                SELECT id, rol, texto FROM historial_chat ORDER BY id DESC LIMIT ?
            ) ORDER BY id ASC
            """,
            (limite,),
        )
        rows = await cursor.fetchall()
    return [(str(r["rol"]), str(r["texto"])) for r in rows]


async def _ejecutar_herramienta(
    config: Config,
    nombre: str,
    args: dict[str, Any],
    mensaje_original: str,
) -> dict[str, Any]:
    try:
        if nombre == "registrar_transaccion":
            res = await finanzas.registrar_transaccion(
                db_path=config.db_path,
                tz=config.timezone,
                tipo=args["tipo"],
                monto=float(args["monto"]),
                categoria=args["categoria"],
                concepto=args["concepto"],
                fecha=args.get("fecha"),
                razon=args.get("razon"),
                metodo_pago=args.get("metodo_pago"),
                mensaje_original=mensaje_original,
            )
            return {"ok": True, "data": res}

        if nombre == "editar_transaccion":
            res = await finanzas.editar_transaccion(
                db_path=config.db_path,
                tx_id=int(args["tx_id"]),
                monto=float(args["monto"]) if args.get("monto") is not None else None,
                categoria=args.get("categoria"),
                concepto=args.get("concepto"),
                fecha=args.get("fecha"),
                razon=args.get("razon"),
                metodo_pago=args.get("metodo_pago"),
            )
            return {"ok": True, "data": res}

        if nombre == "eliminar_transaccion":
            res = await finanzas.eliminar_transaccion(
                db_path=config.db_path,
                tx_id=int(args["tx_id"]),
            )
            return {"ok": True, "data": res}

        if nombre == "consultar_finanzas":
            res = await finanzas.consultar_finanzas(
                db_path=config.db_path,
                desde=args["desde"],
                hasta=args["hasta"],
                categoria=args.get("categoria"),
                tipo=args.get("tipo"),
            )
            return {"ok": True, "data": res}

        if nombre == "listar_transacciones":
            res = await finanzas.listar_transacciones(
                db_path=config.db_path,
                desde=args["desde"],
                hasta=args["hasta"],
                categoria=args.get("categoria"),
                limite=int(args.get("limite", 20)),
            )
            return {"ok": True, "data": res}

        if nombre == "definir_presupuesto":
            res = await finanzas.definir_presupuesto(
                db_path=config.db_path,
                categoria=args["categoria"],
                limite=float(args["limite"]),
            )
            return {"ok": True, "data": res}

        if nombre == "estado_presupuestos":
            res = await finanzas.estado_presupuestos(
                db_path=config.db_path,
                tz=config.timezone,
                mes=args.get("mes"),
            )
            return {"ok": True, "data": res}

        if nombre == "crear_tarea":
            res = await tareas.crear_tarea(
                db_path=config.db_path,
                tz=config.timezone,
                titulo=args["titulo"],
                tipo=args.get("tipo", "personal"),
                fecha_limite=args.get("fecha_limite"),
                duracion_min=int(args["duracion_min"]) if args.get("duracion_min") is not None else None,
                es_grupal=bool(args.get("es_grupal", False)),
                descripcion=args.get("descripcion"),
                cada_dias=int(args["cada_dias"]) if args.get("cada_dias") is not None else None,
            )
            return {"ok": True, "data": res}

        if nombre == "listar_tareas":
            res = await tareas.listar_tareas(
                db_path=config.db_path,
                tz=config.timezone,
                estado=args.get("estado", "pendiente"),
                tipo=args.get("tipo"),
            )
            return {"ok": True, "data": res}

        if nombre == "actualizar_tarea":
            res = await tareas.actualizar_tarea(
                db_path=config.db_path,
                tz=config.timezone,
                tarea_id=int(args["tarea_id"]),
                estado=args.get("estado"),
                fecha_limite=args.get("fecha_limite"),
                duracion_min=int(args["duracion_min"]) if args.get("duracion_min") is not None else None,
                titulo=args.get("titulo"),
            )
            return {"ok": True, "data": res}

        if nombre == "eliminar_tarea":
            res = await tareas.eliminar_tarea(
                db_path=config.db_path,
                tz=config.timezone,
                tarea_id=int(args["tarea_id"]),
                confirmado=bool(args.get("confirmado", False)),
            )
            return {"ok": True, "data": res}

        if nombre == "anotar_compra":
            res = await compras.anotar_compra(
                db_path=config.db_path,
                tz=config.timezone,
                producto=args["producto"],
                precio_estimado=float(args["precio_estimado"]) if args.get("precio_estimado") is not None else None,
                categoria=args.get("categoria"),
                nota=args.get("nota"),
                cada_dias=int(args["cada_dias"]) if args.get("cada_dias") is not None else None,
                proxima_fecha=args.get("proxima_fecha"),
            )
            return {"ok": True, "data": res}

        if nombre == "listar_compras":
            res = await compras.listar_compras(
                db_path=config.db_path,
                estado=args.get("estado", "pendiente"),
            )
            return {"ok": True, "data": res}

        if nombre == "marcar_comprado":
            res = await compras.marcar_comprado(
                db_path=config.db_path,
                tz=config.timezone,
                compra_id=int(args["compra_id"]),
                precio_real=float(args["precio_real"]) if args.get("precio_real") is not None else None,
                registrar_gasto=bool(args.get("registrar_gasto", True)),
                categoria=args.get("categoria"),
                mensaje_original=mensaje_original,
            )
            return {"ok": True, "data": res}

        if nombre == "crear_recordatorio":
            res = await recordatorios.crear_recordatorio(
                db_path=config.db_path,
                mensaje=args["mensaje"],
                disparar_en=args["disparar_en"],
            )
            return {"ok": True, "data": res}

        if nombre == "listar_recordatorios":
            res = await recordatorios.listar_recordatorios(db_path=config.db_path)
            return {"ok": True, "data": res}

        if nombre == "registrar_prestamo":
            res = await prestamos.registrar_prestamo(
                db_path=config.db_path,
                tz=config.timezone,
                tipo=args["tipo"],
                persona=args["persona"],
                monto=float(args["monto"]),
                concepto=args.get("concepto"),
                fecha_limite=args.get("fecha_limite"),
            )
            return {"ok": True, "data": res}

        if nombre == "listar_prestamos":
            res = await prestamos.listar_prestamos(
                db_path=config.db_path,
                saldado=bool(args.get("saldado", False)),
            )
            return {"ok": True, "data": res}

        if nombre == "saldar_prestamo":
            res = await prestamos.saldar_prestamo(
                db_path=config.db_path,
                prestamo_id=int(args["prestamo_id"]),
            )
            return {"ok": True, "data": res}

        if nombre == "guardar_memoria":
            return {"ok": True, "data": memoria.guardar_memoria(config.context_path, args["texto"])}

        if nombre == "ver_memoria":
            return {"ok": True, "data": memoria.ver_memoria(config.context_path)}

        if nombre == "olvidar_memoria":
            return {"ok": True, "data": memoria.olvidar_memoria(config.context_path, args["texto"])}

        if nombre == "actualizar_personalidad":
            return {
                "ok": True,
                "data": memoria.actualizar_personalidad(config.personality_path, args["rasgo"]),
            }

        if nombre == "obtener_agenda":
            fecha_iso = args.get("fecha") or datetime.now(config.timezone).date().isoformat()
            return {"ok": True, "data": await calendario.planificar_dia(config, fecha_iso)}

        if nombre == "que_hago_ahora":
            return {
                "ok": True,
                "data": await calendario.que_hago_ahora(config, int(args["minutos_disponibles"])),
            }

        if nombre == "clasificar_evento":
            return {
                "ok": True,
                "data": calendario.clasificar_evento(
                    config,
                    args["titulo"],
                    args["tipo"],
                    int(args.get("margen_antes_min") or 0),
                    int(args.get("margen_despues_min") or 0),
                ),
            }

        if nombre == "registrar_sesion":
            return {
                "ok": True,
                "data": await areas.registrar_sesion(
                    db_path=config.db_path,
                    tz=config.timezone,
                    area=args["area"],
                    duracion_min=int(args["duracion_min"]),
                    nota=args.get("nota"),
                    fecha=args.get("fecha"),
                    cantidad=float(args["cantidad"]) if args.get("cantidad") is not None else None,
                    unidad=args.get("unidad"),
                ),
            }

        if nombre == "progreso_areas":
            return {"ok": True, "data": await areas.progreso_areas(config.db_path, config.timezone)}

        if nombre == "iniciar_foco":
            return {
                "ok": True,
                "data": await areas.iniciar_foco(config.db_path, args["area"], args.get("nota")),
            }

        if nombre == "terminar_foco":
            return {
                "ok": True,
                "data": await areas.terminar_foco(
                    db_path=config.db_path,
                    tz=config.timezone,
                    cantidad=float(args["cantidad"]) if args.get("cantidad") is not None else None,
                    unidad=args.get("unidad"),
                    nota=args.get("nota"),
                ),
            }

        if nombre == "registrar_medicion":
            return {
                "ok": True,
                "data": await salud.registrar_medicion(
                    db_path=config.db_path,
                    tz=config.timezone,
                    peso_kg=float(args["peso_kg"]),
                    cintura_cm=float(args["cintura_cm"]) if args.get("cintura_cm") is not None else None,
                    cuello_cm=float(args["cuello_cm"]) if args.get("cuello_cm") is not None else None,
                    altura_cm=float(args["altura_cm"]) if args.get("altura_cm") is not None else None,
                    porcentaje_grasa=(
                        float(args["porcentaje_grasa"]) if args.get("porcentaje_grasa") is not None else None
                    ),
                    nota=args.get("nota"),
                ),
            }

        if nombre == "registrar_sueno":
            return {
                "ok": True,
                "data": await salud.registrar_sueno(
                    db_path=config.db_path,
                    tz=config.timezone,
                    hora_dormir=args["hora_dormir"],
                    hora_despertar=args["hora_despertar"],
                ),
            }

        if nombre == "agregar_receta":
            return {
                "ok": True,
                "data": await salud.agregar_receta(
                    db_path=config.db_path,
                    nombre=args["nombre"],
                    categoria=args["categoria"],
                    kcal=float(args["kcal"]),
                    proteina_g=float(args.get("proteina_g") or 0),
                    es_gustito=bool(args.get("es_gustito", False)),
                ),
            }

        if nombre == "sugerir_comidas":
            return {
                "ok": True,
                "data": await salud.sugerir_comidas(
                    db_path=config.db_path,
                    categoria=args["categoria"],
                    kcal_objetivo=float(args["kcal_objetivo"]),
                ),
            }

        if nombre == "registrar_comida":
            return {
                "ok": True,
                "data": await salud.registrar_comida(
                    db_path=config.db_path,
                    tz=config.timezone,
                    momento=args["momento"],
                    descripcion=args["descripcion"],
                    kcal=float(args["kcal"]),
                    proteina_g=float(args.get("proteina_g") or 0),
                    es_gustito=bool(args.get("es_gustito", False)),
                ),
            }

        if nombre == "resumen_nutricion_hoy":
            return {
                "ok": True,
                "data": await salud.resumen_nutricion_hoy(config.db_path, config.timezone),
            }

        if nombre == "listar_comidas":
            return {
                "ok": True,
                "data": await salud.listar_comidas(
                    db_path=config.db_path,
                    tz=config.timezone,
                    fecha=args.get("fecha"),
                    query=args.get("query"),
                    limite=int(args.get("limite") or 20),
                ),
            }

        if nombre == "editar_comida":
            return {
                "ok": True,
                "data": await salud.editar_comida(
                    db_path=config.db_path,
                    comida_id=int(args["comida_id"]),
                    momento=args.get("momento"),
                    descripcion=args.get("descripcion"),
                    kcal=float(args["kcal"]) if args.get("kcal") is not None else None,
                    proteina_g=float(args["proteina_g"]) if args.get("proteina_g") is not None else None,
                    es_gustito=bool(args["es_gustito"]) if args.get("es_gustito") is not None else None,
                ),
            }

        if nombre == "eliminar_comida":
            return {
                "ok": True,
                "data": await salud.eliminar_comida(
                    db_path=config.db_path,
                    comida_id=int(args["comida_id"]),
                ),
            }

        if nombre == "estado_gustitos":
            return {
                "ok": True,
                "data": await salud.estado_gustitos(config.db_path, config.timezone),
            }

        if nombre == "agregar_fecha_importante":
            return {
                "ok": True,
                "data": await fechas.agregar_fecha_importante(
                    db_path=config.db_path,
                    titulo=args["titulo"],
                    dia=int(args["dia"]),
                    mes=int(args["mes"]),
                    anio=int(args["anio"]) if args.get("anio") is not None else None,
                    categoria=args.get("categoria", "cumpleanos"),
                ),
            }

        if nombre == "listar_fechas_importantes":
            return {
                "ok": True,
                "data": await fechas.listar_fechas_importantes(config.db_path),
            }

        if nombre == "buscar_receta":
            return {
                "ok": True,
                "data": await salud.buscar_receta(config.db_path, args["query"]),
            }

        return {"ok": False, "error": f"Herramienta desconocida: {nombre}"}
    except Exception as exc:
        logger.warning("Error ejecutando herramienta %s: %s", nombre, exc)
        return {"ok": False, "error": str(exc)}


async def _procesar_con_gemini(
    config: Config,
    api_key: str,
    system_prompt: str,
    historial: list[tuple[str, str]],
    mensaje_usuario: str,
) -> str:
    client = genai.Client(api_key=api_key)
    contents = [
        types.Content(
            role="user" if rol == "usuario" else "model",
            parts=[types.Part.from_text(text=texto)],
        )
        for rol, texto in historial
    ]
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=mensaje_usuario)]))

    gen_config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        tools=[_gemini_tools(_seleccionar_tools(mensaje_usuario))],
        temperature=0.2,
    )

    for _ in range(MAX_TOOL_TURNS):
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=config.gemini_model_flash,
                contents=contents,
                config=gen_config,
            ),
            timeout=PROVIDER_TIMEOUT_SEC,
        )

        if not response.function_calls:
            return (response.text or "Listo.").strip()

        candidate = response.candidates[0]
        if candidate.content:
            contents.append(candidate.content)

        function_responses: list[types.Part] = []
        for fc in response.function_calls:
            args = dict(fc.args) if fc.args else {}
            resultado = await _ejecutar_herramienta(config, fc.name, args, mensaje_usuario)
            function_responses.append(
                types.Part.from_function_response(
                    name=fc.name,
                    response={"result": json.loads(json.dumps(resultado, ensure_ascii=False))},
                )
            )
        contents.append(types.Content(role="user", parts=function_responses))

    return "Procesé las acciones, pero llegué al límite de pasos."


async def _procesar_con_openai_compatible(
    config: Config,
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    historial: list[tuple[str, str]],
    mensaje_usuario: str,
) -> str:
    client = AsyncOpenAI(
        base_url=base_url, api_key=api_key, timeout=PROVIDER_TIMEOUT_SEC, max_retries=0
    )
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for rol, texto in historial:
        messages.append({"role": "user" if rol == "usuario" else "assistant", "content": texto})
    messages.append({"role": "user", "content": mensaje_usuario})

    tools = _openai_tools(_seleccionar_tools(mensaje_usuario))

    for _ in range(MAX_TOOL_TURNS):
        resp = await asyncio.wait_for(
            client.chat.completions.create(
                model=model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                temperature=0.2,
            ),
            timeout=PROVIDER_TIMEOUT_SEC,
        )
        msg = resp.choices[0].message

        if not msg.tool_calls:
            return (msg.content or "Listo.").strip()

        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ],
            }
        )

        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments or "{}")
            resultado = await _ejecutar_herramienta(config, tc.function.name, args, mensaje_usuario)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(resultado, ensure_ascii=False),
                }
            )

    return "Procesé las acciones, pero llegué al límite de pasos."


async def procesar_mensaje(config: Config, mensaje_usuario: str) -> str:
    """Intenta responder con Gemini, y si falla o no hay clave, rota a Groq y OpenRouter."""
    system_prompt = _build_system_prompt(config)
    historial = await _cargar_historial_raw(config, limite=6)
    ultimo_error: Exception | None = None

    for idx, key in enumerate(config.gemini_api_keys, start=1):
        try:
            return await _procesar_con_gemini(
                config, key, system_prompt, historial, mensaje_usuario
            )
        except Exception as exc:
            ultimo_error = exc
            logger.warning("Gemini key #%d falló (%s); probando siguiente.", idx, exc)

    if config.groq_api_key:
        groq_models = list(dict.fromkeys([config.groq_model, "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]))
        for g_model in groq_models:
            try:
                return await _procesar_con_openai_compatible(
                    config,
                    base_url="https://api.groq.com/openai/v1",
                    api_key=config.groq_api_key,
                    model=g_model,
                    system_prompt=system_prompt,
                    historial=historial,
                    mensaje_usuario=mensaje_usuario,
                )
            except Exception as exc:
                ultimo_error = exc
                logger.warning("Groq (%s) falló (%s); probando siguiente.", g_model, exc)

    if config.openrouter_api_key:
        try:
            return await _procesar_con_openai_compatible(
                config,
                base_url="https://openrouter.ai/api/v1",
                api_key=config.openrouter_api_key,
                model=config.openrouter_model,
                system_prompt=system_prompt,
                historial=historial,
                mensaje_usuario=mensaje_usuario,
            )
        except Exception as exc:
            ultimo_error = exc
            logger.warning("OpenRouter falló (%s).", exc)

    assert ultimo_error is not None
    raise ultimo_error


async def transcribir_audio(config: Config, audio_bytes: bytes, filename: str = "audio.ogg") -> str:
    """Transcribe una nota de voz usando Groq Whisper o Gemini Flash."""
    if config.groq_api_key:
        try:
            client = AsyncOpenAI(
                base_url="https://api.groq.com/openai/v1",
                api_key=config.groq_api_key,
                timeout=PROVIDER_TIMEOUT_SEC,
            )
            resp = await asyncio.wait_for(
                client.audio.transcriptions.create(
                    model="whisper-large-v3-turbo",
                    file=(filename, audio_bytes),
                    language="es",
                ),
                timeout=PROVIDER_TIMEOUT_SEC,
            )
            texto = (resp.text or "").strip()
            if texto:
                return texto
        except Exception as exc:
            logger.warning("Groq Whisper falló (%s); intentando con Gemini.", exc)

    for key in config.gemini_api_keys:
        try:
            gclient = genai.Client(api_key=key)
            resp = await asyncio.wait_for(
                gclient.aio.models.generate_content(
                    model=config.gemini_model_flash,
                    contents=[
                        types.Part.from_bytes(data=audio_bytes, mime_type="audio/ogg"),
                        "Transcribe exactamente este audio en español, sin añadir comentarios.",
                    ],
                ),
                timeout=PROVIDER_TIMEOUT_SEC,
            )
            texto = (resp.text or "").strip()
            if texto:
                return texto
        except Exception as exc:
            logger.warning("Gemini audio falló (%s).", exc)

    raise RuntimeError("No se pudo transcribir el audio con ningún proveedor.")


async def _resumir_texto_simple(config: Config, prompt: str) -> str | None:
    """Ejecuta una llamada ligera sin herramientas para análisis internos (ej. evolución)."""
    if config.groq_api_key:
        for g_model in list(dict.fromkeys([config.groq_model, "openai/gpt-oss-20b"])):
            try:
                client = AsyncOpenAI(
                    base_url="https://api.groq.com/openai/v1",
                    api_key=config.groq_api_key,
                    timeout=PROVIDER_TIMEOUT_SEC,
                    max_retries=0,
                )
                resp = await asyncio.wait_for(
                    client.chat.completions.create(
                        model=g_model,
                        messages=[{"role": "user", "content": prompt}],
                        temperature=0.2,
                    ),
                    timeout=PROVIDER_TIMEOUT_SEC,
                )
                return (resp.choices[0].message.content or "").strip()
            except Exception as exc:
                logger.warning("Evolución Groq (%s) falló: %s", g_model, exc)

    for key in config.gemini_api_keys:
        try:
            gclient = genai.Client(api_key=key)
            resp = await asyncio.wait_for(
                gclient.aio.models.generate_content(
                    model=config.gemini_model_flash,
                    contents=prompt,
                ),
                timeout=PROVIDER_TIMEOUT_SEC,
            )
            return (resp.text or "").strip()
        except Exception as exc:
            logger.warning("Evolución Gemini falló: %s", exc)
    return None


async def evolucionar_personalidad_si_toca(config: Config, cada_mensajes: int = 8) -> dict[str, Any]:
    """Cada `cada_mensajes` mensajes del usuario, revisa el historial y ajusta `personalidad.md`."""
    async with get_db(config.db_path) as db:
        cur_cnt = await db.execute(
            "SELECT COUNT(*) AS total FROM historial_chat WHERE rol = 'usuario'"
        )
        total_usuario = int((await cur_cnt.fetchone())["total"])

    if total_usuario == 0 or total_usuario % cada_mensajes != 0:
        return {"actualizado": False, "motivo": "no_toca"}

    personalidad_actual = _leer_archivo(config.personality_path, 3000)
    if len(personalidad_actual.split()) >= memoria.MAX_WORDS_PERSONALITY - 30:
        return {"actualizado": False, "motivo": "limite_palabras"}

    ultimos = await _cargar_historial_raw(config, limite=12)
    charla = "\n".join(f"{rol}: {texto}" for rol, texto in ultimos)

    prompt = (
        "Analiza esta conversación reciente entre el usuario y REZE.\n"
        f"Personalidad actual:\n{personalidad_actual}\n\n"
        f"Últimos mensajes:\n{charla}\n\n"
        "Si detectas algún rasgo nuevo sobre cómo prefiere que le hablen (tono, humor, nivel de confianza, "
        "qué le molesta o qué le gusta) que NO esté ya en la personalidad actual, responde SOLO con 1 frase corta "
        "(máximo 15 palabras) para agregar en 'Evolución'. Si no hay nada nuevo, responde exactamente: NADA"
    )

    sugerencia = await _resumir_texto_simple(config, prompt)
    if not sugerencia or sugerencia.upper().startswith("NADA"):
        return {"actualizado": False, "motivo": "sin_cambios"}

    res = memoria.actualizar_personalidad(config.personality_path, sugerencia)
    logger.info("Personalidad evolucionada automáticamente: %s", sugerencia)
    return {**res, "actualizado": True, "rasgo": sugerencia}
