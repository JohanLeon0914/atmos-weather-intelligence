# ATMOS · Hoja de grabación

**12:30 objetivo · 15:00 máximo · español**
Abrir SVG en pantalla completa. Dejar listas las pestañas, el editor y las tomas del agente.

| Tiempo | Pantalla | Recordatorio |
| --- | --- | --- |
| 00:00–00:40 | 01 Portada → 08 Metodología | Comparar dos ciudades. Histórico y agente. Codex como apoyo, fases con revisión humana. |
| 00:40–02:50 | Dashboard → 04 Frontend | Bogotá y Bucaramanga. Temperatura, humedad y viento. Gráfico, filtros, página, CSV, móvil y conexión. Mostrar procedencia. |
| 02:50–05:30 | 02 Local → 03 Clima | DRF + Channels. PostgreSQL conserva. Redis coordina. Beat programa, Worker ejecuta. Cache-aside, lock, unicidad, commit, fallback marcado o 503. |
| 05:30–07:30 | Cuatro bloques | Adaptador 25 s · servicio 35 s · modelo 25 s · registro tipado 30 s. |
| 07:30–10:00 | 05 Agente → chat | Promedio → comparación → sin datos → recarga. Modelo propone, backend valida y calcula. Mostrar rango, proveedor, conteo y traza. |
| 10:00–11:30 | 06 Google Cloud | Despliegue temporal. Gateway Basic → Django IAM. Cloud Run escala a cero. SQL y Redis tienen costo fijo. Job por leases. |
| 11:30–12:30 | 07 Pruebas y cierre | 140 backend / 22 frontend / 90 % combinado. 20/20 determinista / 11/20 Groq. Mejorar argumentos y fechas. |

**Si el reloj aprieta** · Recorta la navegación móvil y las esperas. Conserva el caso sin datos, las cifras de evaluación y el estado de nube.

**Antes de capturar** · Revisar rango UTC y proveedor. Preparar evidencia de WebSocket. Cerrar archivos y pestañas con secretos. Mantener la misma sesión al recargar.

[Guía](recording-guide.md) · [Código](code-walkthrough.md) · [Preguntas y contingencias](demo-checklist.md)
