# Guía de grabación de ATMOS

**Objetivo 12:30 · máximo 15:00 · narración en español.** Abre los SVG a pantalla completa para grabar y conserva los archivos draw.io para editar. Los nombres de controles aparecen en inglés, tal como se ven en la aplicación.

Antes de grabar, revisa la [lista de demostración](demo-checklist.md), deja preparados los cuatro bloques de código y ten a mano la [hoja de una página](recording-cheatsheet.md). Si haces tomas del modelo, reserva el tiempo de espera fuera del montaje. En pantalla, identifica los fragmentos históricos o controlados según su origen.

## 00:00–00:40 · Introducción

**En pantalla** · [Portada](01-introduction.svg) durante 10–15 s. Luego [metodología](08-development-methodology.svg).

- Comparar dos ciudades con observaciones guardadas.
- Consultar el histórico y seguir cambios en tiempo real.
- Preguntar por el histórico con herramientas tipadas.
- Codex asistió la implementación. Las decisiones y el avance se revisaron por fase.

**Decisión técnica** · Partir de la consigna y fijar criterios de aceptación y ADRs antes de construir.

**Transición** · «Empiezo con la experiencia que recibe quien usa el dashboard».

## 00:40–02:50 · Dashboard

**En pantalla** · Dashboard local o evidencia identificada del [checklist](demo-checklist.md). Abre [consistencia del frontend](04-frontend-realtime.svg) al final.

- Bogotá y Bucaramanga, tres variables y origen visible.
- Serie histórica, filtros, paginación del servidor y exportación CSV.
- Vista móvil y estado de conexión.
- Cada consulta tiene una identidad. WebSocket señala el cambio y REST reconcilia.

**Decisión técnica** · Invalidar consultas por eventos válidos y recuperar datos con REST.

**Transición** · «Para entender de dónde salen las filas y los eventos, sigamos el flujo en el backend».

## 02:50–05:30 · Arquitectura local y clima

**En pantalla** · [Arquitectura local](02-local-architecture.svg) durante unos 75 s, [flujo meteorológico](03-weather-flow.svg) durante unos 85 s.

- Django concentra dos módulos. DRF maneja REST y Channels maneja las suscripciones en ASGI.
- PostgreSQL conserva el historial. Redis ofrece caché, coordinación, broker y Channel Layer.
- Beat agenda. Un Worker ejecuta el dispatcher y las tareas por ciudad.
- Cache-aside, fecha del proveedor y TTL. Lock por ciudad, relectura y presupuesto.
- Insertar una vez, publicar tras el commit. Ante fallo, fila del mismo proveedor marcada como antigua o 503.

**Decisión técnica** · Mantener la consulta HTTP externa fuera de la transacción de persistencia y bloquear nuevas llamadas a OpenWeather si falla la coordinación o el presupuesto.

**Transición** · «Estas decisiones se pueden ver en cuatro secciones pequeñas del repositorio».

## 05:30–07:30 · Código

**En pantalla** · Cuatro selecciones del [recorrido de código](code-walkthrough.md). Deja cada selección abierta antes de grabar.

- Protocolo y adaptador meteorológico.
- Relectura, persistencia, caché y fallback.
- Unicidad e índice por ciudad y fecha.
- Lista autorizada y validación Pydantic antes de ejecutar.

**Decisión técnica** · Hacer explícitas las garantías en las capas que pueden aplicarlas.

**Transición** · «El agente usa este histórico a través de herramientas con contratos propios».

## 07:30–10:00 · Agente

**En pantalla** · [Arquitectura del agente](05-agent-architecture.svg), tres turnos del [checklist](demo-checklist.md), evidencia del run y recarga del navegador.

- LiteLLM conecta con el modelo de evaluación en Groq. El modelo propone las herramientas.
- Registro fijo, argumentos tipados y cálculo determinista en PostgreSQL.
- Promedio, comparación y abstención. Mostrar proveedor, rango y conteo.
- Recargar y volver a abrir la conversación con la misma sesión.

**Decisión técnica** · Construir la respuesta meteorológica a partir de resultados del backend y guardar trazas saneadas.

**Transición** · «Veamos cómo se conservarían estas responsabilidades al desplegar en Google Cloud».

## 10:00–11:30 · Google Cloud

**En pantalla** · [Arquitectura desplegada](06-google-cloud.svg). Mantén visible que es un entorno temporal de evaluación.

- Gateway público con Basic Authentication. Django exige IAM e ID token del gateway.
- Cloud SQL mediante proxy y socket. Redis por VPC con TLS. Ambos tienen un costo fijo.
- Cloud Run escala a cero y factura por solicitud. Los secretos están en Secret Manager.
- Scheduler invoca el Job cada 30 minutos. El lote refresca ciudades con leases activos.
- Las conexiones WebSocket pueden cerrarse. El cliente se vuelve a suscribir y reconcilia mediante REST.

**Decisión técnica** · Usar servicios de capacidad mínima y ejecuciones finitas según la demanda de la evaluación.

**Transición** · «Cierro con lo que quedó probado localmente y con lo que aún requiere verificación».

## 11:30–12:30 · Pruebas, evaluación y cierre

**En pantalla** · [Pruebas y evaluación](07-testing-evaluation.svg).

- 140 pruebas de backend y 22 de frontend. Cobertura combinada de `weather` y `agents`, 90 %.
- Integración con PostgreSQL, Redis, ASGI y Celery. Navegación y reconexión con Chromium.
- 20/20 con gateway guionizado. 11/20 con Groq en la evaluación real.
- Argumentos y rangos temporales son la mejora prioritaria. La rúbrica penalizó tres llamadas inválidas omitidas y el backend conservaría su validación ante una llamada.
- Entorno temporal en Google Cloud, disponible hasta el 2 de diciembre a las 23:59, hora de Bogotá.

**Decisión técnica** · Mantener resultados, denominadores y fallos visibles para poder distinguir contratos verificados y comportamiento observado del modelo.

**Cierre** · «ATMOS reúne un dashboard, un histórico persistido y un agente que permite revisar de dónde sale cada cifra. Gracias».

## Archivos y exportación

Cada lámina tiene una fuente editable `.drawio` y una versión vectorial `.svg` de 1920 × 1080. Para exportar una copia después de editar, abre el archivo en draw.io, elige **File → Export as → PNG** o **SVG**, fija **Zoom 100 %** y **Border Width 0**, deja **Selection Only** y **Transparent Background** desactivados si aparecen y exporta la página completa. Confirma que el resultado mida 1920 × 1080. Los conectores son objetos editables con extremos y puntos de ruta. Al mover tarjetas, ajusta sus conectores. En la lámina 06, cambia el texto superior de estado solo después de la verificación de Fase 7.2. La [versión imprimible](recording-cheatsheet.pdf) de la hoja cabe en una página A4.

## Evidencia y trazabilidad

- PDF-BE-01 a 05, PDF-RT-01 y PDF-RES-01 · láminas 02–03 y recorrido de código.
- PDF-API-01 y PDF-FE-01 a 04 · dashboard y lámina 04.
- PDF-BONUS-AI-01 a 04 y PDF-BONUS-03 a 06 · láminas 05–07 y checklist.
- PDF-DEL-03 · esta guía y la hoja de grabación. El video y su enlace se generan durante la entrega.
- [Matriz de requisitos](../requirements.md) · [Registro de desarrollo](../development-log.md) · [Despliegue de Google Cloud](../../infra/cloud/phase-7.2.md).

La Fase 7.1 documenta los conteos de regresión y el alcance de cobertura. La Fase 6.3 documenta el 11/20 consolidado, con 3/5 del piloto corregido y 8/15 de la tanda restante. El 20/20 corresponde al mismo dataset con gateway guionizado. El piloto histórico 0/5 se conserva como diagnóstico previo a corregir el entorno de evaluación. Las métricas de evaluación comprueban resultados y evidencia estructurada. La calidad del texto libre queda fuera de esa medición. [Registro de desarrollo](../development-log.md#2026-11-27---phase-63-evaluation-harness-correction).
