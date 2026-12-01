# SPEC — REZE (asistente personal)

> Documento fuente de verdad del proyecto.
> Estado: **v1.0 aprobada** (Fase 1 completada; Fases 2–3 para v1, Fases 4–5 para v1.5).

---

## 1. Visión y alcance

### 1.1 Problema
Necesito un sistema que me ayude a:
- Organizar las tareas que debo realizar (universidad, proyectos propios, pendientes) y acomodarlas en mi horario real.
- Saber qué tengo próximo y cuánto tiempo libre hay.
- Llevar un registro ordenado de gastos e ingresos, con un resumen mensual.

### 1.2 Usuario
- **Un solo usuario** (yo). Sin multiusuario.
- El código será **open source en GitHub**, así que cualquiera puede desplegar su propia instancia (cada quien con sus claves y su BD).

### 1.3 Qué SÍ hace la v1 (Fases 1–3)
| Módulo | Funcionalidad |
|---|---|
| Canal | Bot de **Telegram** (texto y notas de voz de entrada). Solo responde a mi ID de Telegram. |
| Finanzas | Registrar gastos/ingresos en lenguaje natural, préstamos/deudas, presupuestos por categoría, `/exportar` CSV, resumen semanal y cierre mensual automático. |
| Tareas y recordatorios | Crear, listar, completar, posponer, tareas recurrentes y recordatorios puntuales ("avísame en 2 horas"). |
| Compras | Lista de compras con precio estimado, recordatorios recurrentes y paso automático a gasto al comprar. |
| Calendario | **Leer** Google Calendar para conocer eventos fijos/flexibles y calcular huecos libres. |
| Resúmenes y clima | Plan del día (07:00) con clima de Lima y noticias (Perú + Mundo). Cierre del día (21:00) con botones táctiles y catch-up si el servidor se reinició. |
| Memoria y personalidad | `contexto.md` + `personalidad.md` + compactación automática + últimos 10 mensajes. |
| IA | Multi-proveedor con respaldo automático: **Gemini (`GEMINI_API_KEYS`) → Groq → OpenRouter**, con timeout por proveedor. |

### 1.4 Qué queda para v1.5 y v2+
- **v1.5 (Fases 4–5):** Áreas personales (modo foco + métricas de salida), respuesta con voz (`edge-tts` y RVC `.pth`/`.index` opcional), backups cifrados a Google Drive (5 TB), monitor del servidor i3 (`/estado`), módulo de salud (mediciones, registro de sueño y nutrición dinámica + gustitos).
- **v2+ (Backlog):** App web / dashboard de solo lectura, escribir bloques en Google Calendar, OCR de boletas, correo de la U / Classroom, control de servidores de juegos, gamificación/XP, multiusuario.

### 1.5 Criterio de "listo" (v1)
1. Registro un gasto por Telegram y queda guardado correctamente en **< 5 s**.
2. Pregunto "¿qué tengo hoy?" y recibo eventos del Calendar + tareas priorizadas + huecos libres.
3. Cada mañana a la hora configurada recibo el resumen diario sin pedirlo.
4. El último día del mes recibo el resumen mensual y **los totales cuadran exactamente con la BD**.
5. El bot ignora mensajes de cualquier otro usuario de Telegram.
6. El repo se puede clonar y levantar siguiendo el README, sin claves ni datos personales dentro.

### 1.6 Principios de diseño
- **La IA no calcula, el código sí.** Sumas, balances, huecos y prioridades = código + SQL. La IA solo interpreta, elige herramientas y redacta.
- **Pocas llamadas a la IA.** Respuestas simples (listar, confirmar) se formatean con código cuando sea posible.
- **Ligero.** Debe convivir con servidores de juegos en un i3 con 8–16 GB de RAM.
- **Datos fuera del repo.** Claves en `.env`, BD y `contexto.md` en `.gitignore`.

### 1.7 Supuestos fijos
- Moneda: **soles (PEN)** únicamente.
- Zona horaria: **America/Lima (UTC-5)**, sin horario de verano. Se guarda en UTC, se muestra en hora local.
- Idioma de interacción: español.
- Licencia: **MIT**.

---

## 2. Historias de usuario

Formato: **Entrada → Salida esperada**, seguido de casos borde.

### Finanzas

**HU-F1 — Registrar gasto**
- Entrada: "gasté 15 en almuerzo"
- Salida: `✅ Gasto registrado: S/ 15.00 · Comida · "almuerzo" · hoy`
- Casos borde:
  - Sin monto ("compré pan") → pregunta el monto, no guarda nada.
  - Monto ambiguo ("15 o 20") → pregunta cuál.
  - Fecha relativa ("ayer gasté 30 en taxi") → guarda con la fecha de ayer.
  - Varios gastos en un mensaje ("10 de pasaje y 25 de almuerzo") → registra 2 transacciones y las lista.
  - Categoría no reconocida → usa `Otros` y lo indica.

**HU-F2 — Registrar ingreso**
- Entrada: "me pagaron 200 por un trabajo"
- Salida: `✅ Ingreso registrado: S/ 200.00 · Trabajos · "pago por trabajo" · hoy`

**HU-F3 — Corregir / eliminar el último registro**
- Entrada: "no, eran 18" / "borra el último gasto"
- Salida: confirma el cambio mostrando antes → después.
- Borde: el borrado es lógico (`eliminado = 1`), no se pierde el dato.

**HU-F4 — Consultar balance**
- Entrada: "¿cuánto llevo gastado este mes?" / "¿cuánto gasté en comida?"
- Salida: totales calculados por SQL, con desglose por categoría.

**HU-F5 — Cierre mensual (automático)**
- Disparador: scheduler, último día del mes a las 23:00.
- Proceso: SQL calcula ingresos, gastos, balance y totales por categoría → se guarda en `resumenes_mensuales` → Gemini redacta observaciones y consejos con esos números.
- Salida (Telegram): resumen con totales + análisis.
- Borde: si Gemini falla, se envía el resumen numérico igual y el análisis se reintenta después.

**HU-F6 — Revisión semanal**
- Disparador: domingo por la noche.
- Salida: lista de transacciones de la semana para que yo las verifique.

### Tareas

**HU-T1 — Crear tarea**
- Entrada: "tengo que hacer el informe de física para el viernes, me tomará unas 3 horas"
- Salida: `📝 Tarea creada: Informe de física · vence vie 13/11 · ~3h · Universidad · prioridad calculada`
- Casos borde:
  - Sin fecha límite → se guarda sin fecha (menor prioridad) y lo indica.
  - Sin duración → pregunta o asume 60 min y lo indica.
  - Tarea larga (> 2 h) → propone dividirla en subtareas.
  - Tarea grupal ("trabajo en grupo de historia") → **no crea subtareas**; solo sugiere un ejemplo de cómo podría dividirse el trabajo entre los integrantes. (La estructura detallada de tareas grupales se definirá más adelante.)

**HU-T2 — Listar tareas**
- Entrada: "¿qué tareas tengo?"
- Salida: lista ordenada según las reglas de prioridad (sección 4), marcando las vencidas con 🚨.

**HU-T3 — Completar / posponer / eliminar**
- Entrada: "ya terminé el informe" / "mueve el informe al lunes" / "olvida la tarea X"
- Reglas:
  - Una tarea **vencida mantiene su prioridad alta aunque se cambie la fecha** de entrega.
  - Una tarea vencida **solo se elimina si yo lo indico explícitamente**; el bot pide confirmación.

**HU-T4 — ¿Qué hago ahora?**
- Entrada: "tengo 40 minutos libres, ¿qué hago?"
- Salida: la tarea (o subtarea) de mayor prioridad que quepa en ese tiempo.

### Agenda y resúmenes

**HU-A1 — ¿Qué tengo hoy?**
- Entrada: "¿qué tengo hoy?" / "¿qué tengo mañana?"
- Salida: eventos del Calendar + huecos libres + tareas sugeridas para esos huecos.
- Borde: si Calendar no responde, muestra solo las tareas y avisa.

**HU-A2 — Plan del día (automático, 07:00)**
- Disparador: cada día a las 07:00.
- Salida: pendientes de ayer (si quedaron), eventos del día, huecos libres, tareas prioritarias, vencidas, compras del día, balance del mes, resumen corto de noticias (Perú + Mundo, 3–5 titulares) y un consejo breve.

**HU-A3 — Cierre del día (automático, 21:00)**
- Disparador: cada día a las 21:00.
- Salida: qué se completó, qué quedó pendiente (y si pasa a mañana), gastos/ingresos del día, vistazo rápido a mañana.
- Borde: si no registré ningún gasto ese día, pregunta si fue así o se me olvidó anotar algo.

### Compras y recordatorios

**HU-C1 — Anotar compra futura o recurrente**
- Entrada: "anota comprar filamento PLA a 65 soles" / "recuérdame comprar magnesio cada 30 días"
- Salida: `🛒 Anotado: Filamento PLA (~S/ 65.00)` o `🛒 Recurrente cada 30 días: Magnesio (próximo aviso: YYYY-MM-DD)`.

**HU-C2 — Consultar lista y registrar compra realizada**
- Entrada: "¿qué tengo que comprar?" / "ya compré el filamento a 68"
- Salida: lista de pendientes con el **total estimado**; al marcarlo como comprado, lo tacha y lo registra como **gasto real** en `transacciones` (y reprograma el siguiente aviso si es recurrente).

### Salud, mediciones y nutrición (Fase 5)

**HU-N1 — Registrar mediciones físicas**
- Entrada: "hoy peso 72.5 kg, cintura 80 cm, cuello 37 cm"
- Salida: guarda una nueva fila histórica en `mediciones`, calcula `% de grasa` y compara el progreso contra la medición anterior y la inicial.

**HU-N2 — Plan de comidas y adaptación dinámica**
- Entrada: "desayuné avena con 2 huevos" / "en el almuerzo comí otra cosa: pollo a la brasa con papas"
- Salida: suma kcal/proteína del día, consulta `recetas` + `alimentos` y propone qué preparar para almuerzo/cena/piqueos ajustando porciones al presupuesto calórico restante.

**HU-N3 — Control de gustitos (antojos / comida chatarra)**
- Entrada: "comí pizza" / "¿puedo darme un gustito?"
- Salida: registra `es_gustito = 1`, lleva la cuenta semanal/mensual y avisa cuántos días llevas sin gustitos (recomendando uno si toca y cuadra en el día).

### Memoria

**HU-M1 — Recordar información**
- Entrada: "recuerda que entreno lunes, miércoles y viernes a las 6pm"
- Salida: se agrega a `contexto.md` y confirma.
- Borde: el archivo tiene límite de tamaño; si se excede, avisa para depurarlo.

**HU-M2 — Ver / olvidar memoria**
- Entrada: "¿qué recuerdas de mí?" / "olvida lo del entrenamiento"

### Sistema

**HU-S1 — Seguridad**: mensajes de otros IDs de Telegram se ignoran (y se registran en el log).
**HU-S2 — Fallo de Gemini**: el mensaje se guarda, se avisa "no pude procesarlo, reintentaré" y se reintenta.

---

## 3. Modelo de datos (SQLite)

Convenciones: fechas en UTC formato ISO 8601; montos en **céntimos (INTEGER)** para evitar errores de redondeo (S/ 15.50 → `1550`); borrado lógico con `eliminado`.

### 3.1 `categorias`
| Campo | Tipo | Notas |
|---|---|---|
| id | INTEGER PK | |
| nombre | TEXT UNIQUE | Ver lista inicial abajo |
| tipo | TEXT | `gasto` \| `ingreso` |
| activo | INTEGER | 1/0 |

**Categorías iniciales**
- Gasto: Comida, Golosinas, Transporte, Universidad, **Ocio (incluye videojuegos, juegos, suscripciones de entretenimiento, salidas)**, Servicios, Salud, Otros.
- Ingreso: Trabajos, Mesada/Apoyo, Otros ingresos.
- Se pueden agregar nuevas categorías desde el chat.

### 3.2 `transacciones`
| Campo | Tipo | Notas |
|---|---|---|
| id | INTEGER PK | |
| fecha | TEXT | Fecha de la operación |
| monto_cent | INTEGER | > 0 |
| tipo | TEXT | `gasto` \| `ingreso` |
| categoria_id | INTEGER FK → categorias | |
| concepto | TEXT | "almuerzo", "pago freelance" |
| razon | TEXT NULL | Por qué se hizo el gasto (opcional) |
| metodo_pago | TEXT NULL | efectivo, yape, tarjeta… |
| mensaje_original | TEXT | Texto tal cual lo escribí (auditoría) |
| eliminado | INTEGER | 0/1 |
| creado_en | TEXT | |
| actualizado_en | TEXT | |

### 3.3 `resumenes_mensuales`
| Campo | Tipo | Notas |
|---|---|---|
| mes | TEXT PK | `2026-11` |
| total_ingresos_cent | INTEGER | |
| total_gastos_cent | INTEGER | |
| balance_cent | INTEGER | |
| por_categoria | TEXT (JSON) | `{"Comida": 45000, "Golosinas": 3200}` |
| analisis_ia | TEXT NULL | Texto generado por Gemini |
| generado_en | TEXT | |

### 3.4 `tareas`
| Campo | Tipo | Notas |
|---|---|---|
| id | INTEGER PK | |
| titulo | TEXT | |
| descripcion | TEXT NULL | |
| tipo | TEXT | `universidad` \| `proyecto` \| `personal` |
| es_grupal | INTEGER | 0/1 |
| tarea_padre_id | INTEGER NULL FK → tareas | Para subtareas |
| duracion_min | INTEGER NULL | Estimada |
| fecha_limite | TEXT NULL | |
| fecha_limite_original | TEXT NULL | Se conserva si se cambia la fecha (regla de vencidas) |
| fue_vencida | INTEGER | 0/1 — una vez vencida, queda marcada |
| estado | TEXT | `pendiente` \| `en_progreso` \| `completada` \| `descartada` |
| creado_en | TEXT | Usado para desempate "más antigua" |
| completado_en | TEXT NULL | |

### 3.5 `mensajes_pendientes`
Cola de reintento cuando Gemini falla.
| Campo | Tipo | Notas |
|---|---|---|
| id | INTEGER PK | |
| texto | TEXT | |
| intentos | INTEGER | |
| ultimo_error | TEXT NULL | |
| creado_en | TEXT | |

### 3.6 `areas` (proyectos y metas personales)
Cosas que quiero hacer de forma continua, sin fecha límite. REZE las usa para rellenar tiempo libre.
| Campo | Tipo | Notas |
|---|---|---|
| id | INTEGER PK | |
| nombre | TEXT UNIQUE | Música, Manga, Maker, Canal, Desarrollo, Memoria… |
| descripcion | TEXT | Qué incluye (ver 4.6) |
| horas_semana_meta | REAL | Objetivo semanal |
| prioridad | INTEGER | 1 = más alta (ej. White Noise) |
| activo | INTEGER | 0/1 |

### 3.7 `sesiones`
Registro de tiempo dedicado a un área ("hice 1h de guitarra").
| Campo | Tipo | Notas |
|---|---|---|
| id | INTEGER PK | |
| area_id | INTEGER FK → areas | |
| fecha | TEXT | |
| duracion_min | INTEGER | |
| nota | TEXT NULL | "practiqué escalas pentatónicas" |

### 3.8 `lista_compras`
Cosas por comprar y recordatorios recurrentes.
| Campo | Tipo | Notas |
|---|---|---|
| id | INTEGER PK | |
| producto | TEXT | "Filamento PLA", "Magnesio" |
| precio_estimado_cent | INTEGER NULL | En céntimos |
| categoria_id | INTEGER NULL FK → categorias | Para registrarlo como gasto al comprar |
| nota | TEXT NULL | Marca, tienda o detalle |
| estado | TEXT | `pendiente` \| `comprado` |
| cada_dias | INTEGER NULL | Si es recurrente (ej. 30 días) |
| proxima_fecha | TEXT NULL | Fecha del próximo recordatorio |
| creado_en | TEXT | |

### 3.9 `historial_chat`
Memoria de corto plazo (últimos mensajes de la conversación).
| Campo | Tipo | Notas |
|---|---|---|
| id | INTEGER PK | |
| rol | TEXT | `usuario` \| `reze` |
| texto | TEXT | |
| creado_en | TEXT | |

### 3.10 Fuera de la BD
- **`contexto.md`**: tu memoria personal / inteligencia personalizada (proyectos, gustos, rutinas, datos clave). En `.gitignore`.
- **`personalidad.md`**: carácter, tono y evolución de la personalidad de REZE (se actualiza con tus interacciones). En `.gitignore`.
- **Google Calendar**: fuente de verdad de eventos fijos; no se copia a la BD en v1.
- **`.env`**: `TELEGRAM_TOKEN`, `TELEGRAM_USER_ID`, `GEMINI_API_KEY`, `GEMINI_API_KEY_BACKUP`, credenciales de Google.

---

## 4. Reglas de negocio

### 4.1 Fuente del horario
- **Google Calendar es la fuente de verdad** del horario semanal (ya está cargado ahí). REZE no lo duplica en la BD.
- Cada evento se clasifica por su título usando un archivo de configuración `bloques.yaml`:

| Tipo | Significado | Eventos actuales |
|---|---|---|
| **Fijo** | Ocupado, REZE nunca lo toca | Desayuno, Británico, GYM, Trote, Cuerda, LSK, Almuerzo/Almorzar, Transporte, todas las clases, **Morita twt** (tiempo con mi pareja) |
| **Flexible** | Tiempo libre con uso sugerido; REZE puede proponer tareas ahí | Libre, **Psico** (por ahora libre; a futuro estudio de psicología), Repaso, Edición, Stream |
| **Libre** | Huecos sin ningún evento | Calculados automáticamente |

- Eventos sin hora de fin (Trote, Cuerda, LSK) se asumen de **30 min**.
- **Evento desconocido o ambiguo** (título que no está en `bloques.yaml`): se trata como **fijo** por seguridad y REZE **me pregunta qué es** en el siguiente resumen. Mi respuesta se guarda en `bloques.yaml` para no volver a preguntar.

### 4.2 Márgenes y traslados
Los traslados y preparaciones **no son tiempo libre**; se configuran por actividad en `bloques.yaml` como margen antes/después:

| Actividad | Margen | Detalle |
|---|---|---|
| GYM | 30 min antes | Prepararse + 10 min de traslado (08:30–09:00) |
| Ida a la universidad | Ya incluida en el evento "Transporte" (2 h = 30 min baño + 1 h 30 viaje) | |
| **Regreso de la universidad** | **1 h 30 después** de la última clase presencial | No está en el Calendar; REZE la agrega automáticamente |

### 4.3 Sueño y ventana útil
- Recomendación (7–9 h de sueño para mi edad, despertando a las 06:00): **dormir a las 22:30** (~7 h 30).
- 30 min antes de dormir: desconexión, sin pantallas ni tareas.
- **Ventana planificable: 07:00 – 22:00.** REZE nunca agenda tareas después de las 22:00.
- Días con regreso tarde (viernes ~23:40): se acepta dormir más tarde; el sábado se despierta a las 07:00.
- Rutina matutina (fija, fuera de la ventana): 06:00 despertar · 06:00–06:15 estiramiento · 06:15–06:30 alistarse · 06:30–07:00 desayuno + capítulo de serie.
- En el cierre de las 21:00, REZE me recuerda la hora de dormir.
- Bloque mínimo útil: **30 min**.

### 4.4 Tiempo disponible por semana (recalculado)
- **Martes y jueves son 100% virtuales**: no hay tiempo perdido en transporte.
- **Cena**: rápida y en paralelo mientras trabajas o haces actividades, no bloquea el calendario.
- Los bloques de *Psico, Repaso, Edición y Stream* son **tu tiempo libre/productivo disponible** para asignar a tus proyectos, tareas universitarias y hobbies.

| Día | Ventana y tiempo libre utilizable | Detalle |
|---|---|---|
| **Lunes** | ~1 h 30 min | 11:30–12:00, 13:00–13:30. Noche ocupada con Transporte y Morita twt. |
| **Martes** | **~5 h libres** | **12:00 a 18:00** (restando 13:00–14:00 de almuerzo). Noche con clases virtuales. |
| **Miércoles** | **~9 h 30 min libres** | **11:30 a 22:00** (restando 13:00–14:00 de almuerzo). Día ideal para proyectos largos, edición o stream. |
| **Jueves** | **~2 h 30 min libres** | **12:00 a 15:30** (restando 13:00–14:00 de almuerzo). Tarde y noche con clases virtuales. |
| **Viernes** | ~1 h libre | 11:00–11:30, 12:00–12:30. Tarde y noche en campus presencial + regreso. |
| **Sábado** | **~6 h libres** | 11:00–12:40, y noche libre tras regresar de la U (19:30–22:30). |
| **Domingo** | **~13 h libres** | 07:00 a 22:00 completamente disponible (menos almuerzo). |

> **Total real utilizable: ~38 a 40 horas semanales** disponibles entre semana y fin de semana. Hay tiempo más que suficiente para tus 25 h de metas personales, tareas de la U y descanso.

### 4.5 Prioridad de tareas
1. 🚨 Vencidas (`fue_vencida = 1`), aunque se haya cambiado la fecha.
2. Fecha límite más cercana.
3. Menor duración (las rápidas primero).
4. Más antigua (`creado_en`).

Las **tareas con fecha límite siempre van antes que las áreas personales** (4.7).

### 4.6 Algoritmo de planificación del día
1. Leer eventos del día en Calendar → clasificar en fijo / flexible / desconocido.
2. Agregar márgenes y traslados (4.2); calcular huecos libres dentro de la ventana útil (4.3).
3. Ordenar tareas pendientes según 4.5.
4. Asignar tareas a huecos libres, de la más prioritaria a la menos:
   - Si la tarea dura **> 2 h**, se divide en bloques de mínimo 30 min repartidos en varios días antes de su fecha límite.
   - Si no cabe en ningún hueco antes de su fecha límite → **alerta** en el plan del día.
5. Bloques flexibles: se respeta su uso sugerido, salvo que haya una tarea **vencida o que vence en < 48 h**; en ese caso REZE **propone** usarlo (no lo decide solo).
6. El tiempo libre que sobre se sugiere para áreas personales (4.7).
7. Tareas grupales: REZE solo sugiere un ejemplo de cómo dividir el trabajo.

### 4.7 Áreas personales (relleno del tiempo libre)
| Área | Incluye | Meta semanal | Uso sugerido |
|---|---|---|---|
| **Manga** | Dibujo y animación en tablet, historia de *White Noise* (prioridad) | 5 h | Huecos largos (fin de semana) |
| **Música** | Guitarra eléctrica/acústica, teoría, rítmica, voz con distorsión; piano y violín después | 4 h | Huecos de 30–60 min |
| **Canal** | Streams como Mandarina, edición, cámara Sony RAW, audio | 6 h | Bloques Edición y Stream |
| **Desarrollo** | Software, AWS, LINGO, mods con IA para videojuegos | 4 h | Huecos de 1 h+ |
| **Maker** | Impresión 3D, electrónica, Luger P08, carcasas de servidores, tanque 2:1 | 3 h | Sábado / domingo |
| **Memoria y lectura** | Anki, lectura rápida, palacio de la memoria, lenguaje corporal, perfilación criminal | 3 h | Repaso, Psico, huecos cortos |
| **Entrenamiento** | Fuerza funcional para boxeo, taekwondo, jiu-jitsu, combate filipino | — | Ya cubierto por GYM / Trote / Cuerda (fijos) |

- Cada área tiene una **meta de horas semanales**. REZE sugiere primero las áreas con mayor **déficit** (horas meta − horas registradas en la semana), desempatando por prioridad.
- El detalle personal (rutinas, equipos, objetivos) va en `contexto.md`, no en la BD.

### 4.8 Cierre del día (21:00)
Por **cada tarea planificada y no completada**, REZE pregunta qué hacer:
- ✅ La terminé · ➡️ Pasar a mañana · 📅 Reprogramar a otra fecha · 🗑️ Descartar
- Las **vencidas solo se descartan con confirmación explícita**.
- Si no respondo, la tarea queda pendiente y vuelve a aparecer en el plan de las 07:00.

### 4.9 Cierre mensual
- Último día del mes, 23:00: SQL calcula totales → se guarda en `resumenes_mensuales` → Gemini redacta el análisis.
- El resumen incluye también horas dedicadas por área personal en el mes.

## 5. Contrato con la IA

### 5.1 Cómo funciona (function calling)
1. Escribo un mensaje en Telegram.
2. El backend envía a Gemini: prompt del sistema + `contexto.md` + fecha/hora actual + últimos mensajes + **la lista de herramientas disponibles**.
3. Gemini responde con *qué herramienta usar y con qué parámetros* (ej. `registrar_transaccion(tipo="gasto", monto=15, categoria="Comida", concepto="almuerzo")`).
4. El backend **valida** los parámetros y ejecuta la herramienta (código + SQL). La IA nunca toca la BD directamente.
5. El resultado vuelve a Gemini, que redacta la respuesta final en tono amigable.

> **Parámetros** = los datos que una herramienta necesita para funcionar. Gemini los extrae de lo que escribo. Si falta uno obligatorio, REZE pregunta en vez de inventarlo.

### 5.2 Herramientas
Parámetros con `?` son opcionales.

**Finanzas**
| Herramienta | Parámetros | Devuelve |
|---|---|---|
| `registrar_transaccion` | tipo, monto, categoria, concepto, fecha?, razon?, metodo_pago? | Transacción guardada |
| `editar_transaccion` | id, campos a cambiar | Antes → después |
| `eliminar_transaccion` | id | Confirmación (borrado lógico) |
| `consultar_finanzas` | desde, hasta, categoria?, tipo? | Totales y desglose por categoría (SQL) |
| `listar_transacciones` | desde, hasta, categoria? | Lista de movimientos |

**Tareas**
| Herramienta | Parámetros | Devuelve |
|---|---|---|
| `crear_tarea` | titulo, tipo, fecha_limite?, duracion_min?, es_grupal?, descripcion? | Tarea creada + prioridad |
| `listar_tareas` | estado?, tipo? | Tareas ordenadas por prioridad (4.5) |
| `actualizar_tarea` | id, estado?, fecha_limite?, duracion_min? | Tarea actualizada |
| `eliminar_tarea` | id, confirmado | Requiere `confirmado=true` si está vencida |

**Agenda**
| Herramienta | Parámetros | Devuelve |
|---|---|---|
| `obtener_agenda` | fecha | Eventos, huecos libres y plan sugerido (algoritmo 4.6) |
| `que_hago_ahora` | minutos_disponibles | Mejor tarea o área que cabe en ese tiempo |
| `clasificar_evento` | titulo, tipo, margen_min? | Guarda en `bloques.yaml` lo que le explico de un evento |

**Áreas personales**
| Herramienta | Parámetros | Devuelve |
|---|---|---|
| `registrar_sesion` | area, duracion_min, nota?, fecha? | Sesión guardada + progreso semanal |
| `progreso_areas` | semana? | Horas hechas vs meta por área |

**Memoria y personalidad**
| Herramienta | Parámetros | Devuelve |
|---|---|---|
| `guardar_memoria` | texto | Guarda un dato sobre ti en `contexto.md` |
| `ver_memoria` | — | Contenido de `contexto.md` |
| `olvidar_memoria` | texto | Elimina un dato de `contexto.md` |
| `actualizar_personalidad` | rasgo_o_ajuste | Evoluciona `personalidad.md` (tono, estilo, relación) |

### 5.3 Memoria y contexto
- **Largo plazo (sobre ti):** `contexto.md` (máx. ~2 000 palabras). Se envía en cada llamada.
- **Personalidad (sobre REZE):** `personalidad.md` (máx. ~800 palabras). Define su carácter y evoluciona según cómo hablas con ella.
- **Corto plazo:** últimos **10 mensajes** de la conversación, guardados en la tabla `historial_chat`, para que entienda cosas como "no, eran 18".
- **Datos:** nunca se envía la BD completa; solo lo que devuelve cada herramienta.

### 5.4 Modelos, proveedores y timeouts
| Rol | Cadena de proveedores (en orden de fallback) | Timeout |
|---|---|---|
| Chat, registrar, consultar, resúmenes diarios | **Gemini Flash** (`GEMINI_API_KEYS`) → **Groq** (`openai/gpt-oss-120b`) → **OpenRouter** | 25 s por intento |
| Cierre mensual y consejos profundos | **Gemini Pro** → **Groq** → **OpenRouter** | 35 s por intento |
| Transcripción de notas de voz (entrada) | **Groq Whisper** (`whisper-large-v3-turbo`) o Gemini Flash | 25 s |

- El criterio de **< 5 s** aplica en operación normal (cuando responde el primer proveedor activo); si hay rotación por fallo o timeout, puede tomar unos segundos extra.
- El nombre exacto de cada modelo y clave se configura en `.env` para poder cambiarlo sin tocar código.

### 5.5 Validación y errores
- Cada herramienta valida sus parámetros (tipos, monto > 0, fechas válidas, categoría existente).
- Parámetro inválido o faltante → REZE pregunta. Nunca guarda datos dudosos.
- Todos los proveedores fallan → el mensaje va a `mensajes_pendientes`, aviso "tuve un problema, lo guardé en pendientes" y se reintenta (máx. 3 veces).
- Todo registro devuelve una confirmación visible para que pueda corregirlo al momento.

### 5.6 Personalidad de REZE
- Tono amigable y cercano, en español, respuestas cortas.
- Directo con los números; da consejos breves, sin sermones.
- Puede comentar cómo voy con mis trabajos y áreas, y avisarme si estoy durmiendo tarde o descuidando algo.
## 6. Interfaz (Telegram)

### 6.1 Modo de interacción
- **Lenguaje natural primario:** no es obligatorio aprenderse comandos. Le hablas como a una asistente normal (*"gasté 12 en taxi"*, *"qué me toca hacer?"*, *"anota tarea de lingo para el jueves"*).
- **Comandos rápidos opcionales (atajos):**
  - `/start` o `/ayuda`: mensaje de bienvenida y estado del sistema.
  - `/hoy`: resumen inmediato del plan del día y tareas pendientes.
  - `/tareas`: lista directa de tareas ordenadas por prioridad (con botones inline para marcarlas).
  - `/balance`: resumen rápido de gastos e ingresos del mes actual.
  - `/exportar`: exporta transacciones a CSV.
  - `/memoria`: ver qué tiene guardado en `contexto.md`.
  - `/estado`: estado del servidor, proveedor de IA activo, cola pendiente y último backup.

### 6.2 Botones interactivos (Inline Keyboards)
Para que no tengas que escribir tanto desde el celular, REZE usa botones táctiles de Telegram:
1. **Cierre nocturno (21:00):** Por cada tarea que no se haya terminado, envía un mensaje con 4 botones:
   - `[✅ Terminada]` · `[➡️ Pasar a mañana]` · `[📅 Posponer]` · `[🗑️ Descartar]`
2. **Confirmaciones destructivas:** Al intentar borrar una tarea vencida o un gasto, muestra `[⚠️ Confirmar borrado]` / `[Cancelar]`.
3. **Clasificación de eventos nuevos:** Cuando detecta un evento nuevo en Google Calendar que no conoce:
   - `[🔒 Fijo (ocupado)]` · `[🟢 Libre / Flexible]` · `[🚗 Traslado / Margen]`

### 6.3 Formato visual de los mensajes
- Formato Markdown limpio y consistente:
  - 🚨 para alertas o tareas vencidas.
  - ⏳ para tareas próximas a vencer.
  - 💰 para transacciones de dinero.
  - 📅 para eventos de Google Calendar.
  - 🎯 para progreso de áreas personales.

---

## 7. Arquitectura y Stack Técnico

### 7.1 Componentes del sistema
- **Lenguaje:** Python 3.11+.
- **Bot framework:** `python-telegram-bot` (modo asíncrono con `asyncio`).
- **Base de datos:** `SQLite` con WAL mode (Write-Ahead Logging) para concurrencia limpia y liviana, usando `aiosqlite`.
- **Motor IA:** SDK oficial de Google GenAI (`google-genai`), llamando a Gemini Flash para function calling y Gemini Pro para el cierre mensual.
- **Planificador de eventos (Scheduler):** `APScheduler` para ejecutar jobs en segundo plano:
  - `07:00`: Envío automático del plan del día.
  - `21:00`: Envío del cierre del día y recordatorio de descanso.
  - `Último día del mes 23:00`: Cierre contable mensual y análisis.
  - `Domingos 22:00`: Resumen semanal de verificación.
  - `Cada 24 horas`: Backup automático a la nube.
- **Integración Calendar:** `google-api-python-client` con OAuth2 (lee eventos de Google Calendar).
- **Aprovechamiento de los 5 TB (Google Drive):**
  - Script diario de volcado: la base de datos `reze.db` se respalda, se comprime y se cifra con contraseña (usando `cryptography` o `7z`), y se sube automáticamente a una carpeta dedicada en tu Google Drive usando la API de Drive o `rclone`.

### 7.2 Hardware actual y evolución (i3 → Ryzen 5)
- **Servidor actual (Linux, Intel i3, 8–16 GB RAM):**
  - Consumo base del bot: **~60 a 90 MB de RAM** y **0% CPU** en reposo (convive sin problema con servidores de juegos).
  - La voz por defecto usa `edge-tts` (sin carga local).
- **Evolución futura (AMD Ryzen 5 + más hardware):**
  - Pensado para escalar a un **asistente de casa puntual** más profesional (uso manos libres cuando no estás jugando).
  - Capacidad de sobra para correr conversión de voz neuronal **RVC (`.pth` + `.index`)** en local, modelos locales más pesados o un dashboard web propio.

### 7.3 Seguridad, privacidad y Open Source (GitHub)
- **Regla estricta:** Todo archivo con información delicada, confidencial, credenciales o datos personales **nunca** se sube a GitHub y debe estar listado en `.gitignore`:
  - `.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, `GEMINI_API_KEY`, `GEMINI_API_KEY_BACKUP`, etc.)
  - Credenciales y tokens de Google (`credentials.json`, `token.json`)
  - Base de datos y respaldos (`*.db`, `*.db-wal`, `*.db-shm`, `backups/`)
  - Datos y memoria personal (`contexto.md`, `personalidad.md`, `bloques.yaml`)
- **Plantillas públicas:** En su lugar, el repo incluye versiones comentadas y vacías de ejemplo (`.env.example`, `contexto.example.md`, `personalidad.example.md`, y en Fase 3 `bloques.example.yaml`) junto con `README.md` para que cualquiera pueda clonarlo e instalarlo con sus propios datos.
- El bot ignora y registra en log cualquier mensaje que no provenga de `TELEGRAM_ALLOWED_USER_ID`.

---

## 8. Plan de Entrega (Hoja de Ruta)

### Fase 1: Núcleo del Bot y Finanzas (Días 1–2) — *Completada*
- [x] Configurar proyecto en Python, `requirements.txt`, variables `.env` y control de seguridad por ID de Telegram.
- [x] Crear la base de datos SQLite y tablas iniciales (`transacciones`, `categorias`, `historial_chat`, etc.).
- [x] Conectar IA multi-proveedor (Gemini con rotación de claves + respaldo automático con Groq y OpenRouter).
- [x] Criterio de éxito: Le escribes por Telegram *"gasté 15 en almuerzo"* o *"me pagaron 200"* y te responde confirmando con los datos exactos en la BD.

### Fase 2: Gestor de Tareas, Recordatorios, Compras y Memoria (Días 3–4)
- [ ] Tabla `tareas` (con soporte de **tareas recurrentes** cada N días) y lógica de prioridades (vencidas → fecha límite → duración → antigüedad).
- [ ] Tabla `recordatorios` para **avisos puntuales** ("avísame en 2 horas", "mañana a las 5pm recuérdame X").
- [ ] Tabla `prestamos` para registrar dinero prestado/debido ("le presté 20 a Carlos") con recordatorio de cobro.
- [ ] Presupuestos por categoría (ej. tope mensual en Ocio/Golosinas) + comando `/exportar` CSV.
- [ ] Módulo `lista_compras` (productos con precio estimado, recurrencia y paso automático a gasto al comprar).
- [ ] Herramientas de `contexto.md` y `personalidad.md` + **compactación de memoria** para que el contexto no crezca infinito.
- [ ] Tests unitarios con `pytest` para finanzas y prioridades.
- [ ] Criterio de éxito: Le dices tareas, recordatorios, préstamos y compras en lenguaje informal, y responde con datos exactos.

### Fase 3: Google Calendar, Voz de Entrada, Noticias y Automatizaciones (Días 5–6)
- [ ] Conectar Google Calendar API (lectura) + clasificador `bloques.yaml` (incluyendo `bloques.example.yaml`) + huecos libres.
- [ ] Transcripción de **notas de voz de Telegram** (Groq `whisper-large-v3-turbo` / Gemini) para registrar gastos o tareas hablando.
- [ ] Resumen diario de **noticias (Perú + Mundo, 3–5 titulares RSS)** y **clima de Lima** (Open-Meteo, sin API key).
- [ ] Cierre semanal y mensual determinista (Python + SQL → `resumenes_mensuales`, IA opcional solo para análisis).
- [ ] Scheduler (`APScheduler`) con **catch-up** (`misfire_grace_time` + tabla `jobs_ejecutados`) para que si el servidor se reinicia no se pierda el resumen de las 07:00 ni el cierre de las 21:00.
- [ ] Criterio de éxito: Recibir a las 07:00 tu horario real + clima + noticias + compras sin intervención manual.

### Fase 4: Áreas Personales, Voz de Salida, Backups (5 TB) y Servidor (v1.5)
- [ ] Sesiones de áreas personales con **modo foco** ("empiezo con Manga" → calcula duración al terminar) y **métricas de salida** (páginas, capítulos, videos).
- [ ] Respuesta con voz usando `edge-tts` (y RVC `.pth`/`.index` opcional desactivado por defecto hasta migrar a Ryzen 5).
- [ ] Comando `/estado` con monitor del servidor (CPU, RAM, disco, temperatura, proveedor activo y último backup).
- [ ] Backup diario cifrado a Google Drive (5 TB) con prueba de restauración documentada.
- [ ] Servicio `systemd` para Linux, `CONTRIBUTING.md`, licencia MIT y subida limpia a GitHub.

### Fase 5: Salud, Mediciones, Sueño y Nutrición Dinámica (v1.5)
- [ ] Tabla `mediciones` (historial por fecha: peso, cintura, cuello, `% de grasa` calculado y comparación de progreso) y `registro_sueno` (hora de dormir/despertar).
- [ ] Catálogo nutricional en 3 tablas conectadas:
  - `alimentos`: ingredientes unitarios por 100 g / unidad (papa, lentejas, pollo, huevo, etc.).
  - `recetas`: platos completos categorizados (`desayuno`, `almuerzo`, `cena`, `piqueo`, `postre`, `gustito`).
  - `receta_ingredientes`: qué ingredientes y gramos lleva cada receta (para ajustar porciones o sugerir platos con lo que tienes).
- [ ] Tabla `registro_comidas`: registro diario de kcal/macros, readaptación de cena/piqueos según lo que comiste y contador semanal/mensual de **gustitos** (`es_gustito = 1`).
- [ ] Recordatorio periódico de mediciones y de gustitos cuando llevas varios días limpio.

---

## Decisiones cerradas
- [x] Nombre: **REZE**.
- [x] Canal v1: **Telegram Bot** exclusivo para tu usuario.
- [x] Prioridad: vencidas → fecha límite más cercana → más cortas → más antiguas.
- [x] Montos en céntimos; tareas recuerdan si vencieron.
- [x] Videojuegos → categoría Ocio.
- [x] Resúmenes automáticos: 07:00 (plan del día) y 21:00 (cierre del día interactivo con botones).
- [x] Tareas grupales: solo sugerir ejemplo de división.
- [x] Martes y jueves 100% virtuales; cena rápida en paralelo sin bloquear agenda.
- [x] Tiempo disponible total recalculado: ~38 a 40 h libres/utilizables por semana.
- [x] Google Calendar como fuente de verdad de eventos; clasificación en `bloques.yaml`.
- [x] Morita twt = fijo; Psico = flexible libre por ahora.
- [x] Eventos desconocidos: REZE pregunta con botones y guarda la regla.
- [x] Dormir 22:30, despertar 06:00; ventana planificable 07:00–22:00.
- [x] Traslados y preparación como márgenes de actividad.
- [x] Metas semanales por área (25 h total).
- [x] Backups automáticos cifrados a Google Drive aprovechando los 5 TB.

## Estado actual
- **SPEC.md 100% completado y cerrado.** Listo para iniciar la **Fase 1**.
