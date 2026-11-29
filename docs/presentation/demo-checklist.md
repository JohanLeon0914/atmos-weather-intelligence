# Lista para la demostración

## Datos disponibles y alcance de la verificación

**Pareja verificada** · Bogotá, CO y Bucaramanga, CO. El 29 de noviembre de 2026, una consulta de solo lectura en PostgreSQL local confirmó **11** y **10** filas de OpenWeather y promedios de **17,86 °C** y **26,69 °C**, respectivamente, entre el 26 de noviembre a las 00:00 UTC y el 27 de noviembre a las 00:00 UTC. La diferencia Bogotá menos Bucaramanga es **−8,83 °C**. Para Cali, del 1 al 2 de enero a las 00:00 UTC, se confirmaron cero filas. Los resultados coinciden con el ensayo registrado. [Registro de Fase 6.2](../development-log.md#2026-11-26---phase-62-alternative-llm-provider-and-final-integration-closure).

**Datos de Google Cloud** · La restauración en Cloud SQL conservó 12 ciudades y 2.605 observaciones. Una nueva exportación coincidió byte por byte con el respaldo local. Las tres ventanas anteriores se comprobaron también con una consulta de solo lectura en Cloud SQL. [Registro de la Fase 7.2](../../infra/cloud/phase-7.2.md).

### Consulta de preproducción de solo lectura

Ejecutar únicamente con la base de ATMOS accesible en una sesión autorizada. Con Compose ya activo, abrir `psql` dentro del servicio `postgres`, usando las credenciales del propio contenedor sin imprimirlas:

```powershell
docker compose exec postgres sh -lc 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

En `psql`:

```sql
BEGIN READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout = '5s';

-- Inventario de las tres ciudades por identidad canónica.
SELECT c.id, c.name, c.country_code, COUNT(w.id) AS observations,
       MIN(w.timestamp) AS first_utc, MAX(w.timestamp) AS last_utc
FROM weather_city c
LEFT JOIN weather_weatherdata w ON w.city_id = c.id AND w.provider = 'openweather'
WHERE c.country_code = 'CO' AND c.normalized_name IN ('bogota', 'bucaramanga', 'cali')
GROUP BY c.id, c.name, c.country_code
ORDER BY c.name, c.id;

WITH windows(city, start_utc, end_utc) AS (
  VALUES
    ('bogota', '2026-11-26T00:00:00Z'::timestamptz, '2026-11-27T00:00:00Z'::timestamptz),
    ('bucaramanga', '2026-11-26T00:00:00Z'::timestamptz, '2026-11-27T00:00:00Z'::timestamptz),
    ('cali', '2026-01-01T00:00:00Z'::timestamptz, '2026-01-02T00:00:00Z'::timestamptz)
)
SELECT c.id, c.name, COUNT(w.id) AS observations,
       ROUND(AVG(w.temperature_c), 2) AS average_c,
       (ARRAY_AGG(w.id ORDER BY w.timestamp, w.id) FILTER (WHERE w.id IS NOT NULL))[1:5] AS evidence_ids
FROM windows v
JOIN weather_city c ON c.country_code = 'CO' AND c.normalized_name = v.city
LEFT JOIN weather_weatherdata w ON w.city_id = c.id AND w.provider = 'openweather'
  AND w.timestamp BETWEEN v.start_utc AND v.end_utc
GROUP BY c.id, c.name
ORDER BY c.name;

ROLLBACK;
```

Confirma una identidad canónica por ciudad. Si el rango común propuesto tiene pocas filas, usa el inventario para elegir uno que incluya ambas series, con un máximo de 31 días para el agente y repite el agregado con los mismos límites. La diferencia del agente resta los dos promedios redondeados a dos decimales. Conserva la fecha de consulta junto al resultado. Las tablas y límites se verificaron en [el modelo](../../backend/weather/models.py#L61) y [el repositorio del agente](../../backend/agents/repository.py#L59-L161).

## Dashboard

- [ ] Verificar que el entorno use OpenWeather y que las filas seleccionadas tengan esa procedencia. Los presets del gráfico son relativos a hoy. Usa 7 o 30 días si abarcan los datos y el intervalo horario aporta legibilidad. Para otras fechas usa el selector del historial. La interfaz muestra fechas locales y envía UTC.
- [ ] Elegir Bogotá y Bucaramanga desde el catálogo existente. Mostrar tarjetas de temperatura, humedad y viento, hora de observación, fuente y estado de antigüedad. Mostrar ambas series y el tooltip si hay puntos.
- [ ] En la tabla, cambiar la ciudad y el rango, luego cambiar **Rows per page**. Si hay más de 20 filas en el filtro, pasar a la página siguiente. Con menos filas, mostrar el cambio de tamaño o la solicitud con `page_size` como evidencia de paginación del servidor.
- [ ] Usar **Export CSV** con ese filtro y comprobar dos filas, proveedor y marcas de tiempo. Cambiar brevemente a ancho móvil y enseñar el estado **Real-time connected**.
- [ ] Mostrar un estado de carga en una lectura o la captura de [backend no disponible](../screenshots/phase4-backend-unavailable-desktop.png) rotulada como prueba controlada. Mantener los servicios intactos durante la toma.
- [ ] Para imágenes de reserva, [dashboard de escritorio](../screenshots/phase4-dashboard-desktop.png) y [dashboard móvil](../screenshots/phase4-dashboard-mobile.png). Revisa el rótulo de procedencia de cada captura y úsala solo con ese origen identificado.

### Actualización real y reconexión

Si la colección ya está operativa y el refresco de esa ciudad ya está previsto dentro de la ventana, dejar un solo navegador suscrito y esperar ese ciclo normal. La UI renueva leases y el propio GET del dashboard puede consultar al proveedor si la observación envejece. Si abrir la sesión añadiría actividad hacia OpenWeather, usar evidencia grabada. Evitar **Refresh cities**, búsqueda externa de ciudades, iniciar Beat o cambiar límites para forzar una toma. Un refresco puede reutilizar una fila existente. Mostrar como actualización solo una nueva observación de OpenWeather con ID o timestamp nuevo, evento WebSocket recibido y reconciliación visible desde REST.

Si el evento no llega a tiempo, mostrar la verificación anterior de [Fase 3](../development-log.md#2026-11-25---phase-3-real-time--resilience) y el [test de entrega por WebSocket](../../backend/tests/test_weather_websocket.py#L43) junto al [test de publicación tras commit](../../backend/tests/test_weather_events.py#L38). Rotularlos como evidencia de integración. Para la reconexión, usar el resultado registrado del [recorrido Chromium](../../frontend/e2e/dashboard.spec.ts#L43), que intercepta monitorización y refresco y comprueba que el cliente vuelve a suscribirse. Para repetirlo sin tráfico externo, usar un entorno de prueba con proveedor controlado, ya que el GET del dashboard también puede activar ingesta.

## Tres preguntas del agente

Los resultados numéricos se verificaron en PostgreSQL para las ventanas indicadas. La selección de herramientas es la esperada. El comportamiento de Groq puede variar.

| Pregunta exacta | Tool y alcance | Resultado, evidencia y explicación |
| --- | --- | --- |
| **¿Cuál fue la temperatura promedio de Bogotá, Colombia (CO), entre 2026-11-26T00:00:00Z y 2026-11-27T00:00:00Z? Usa las observaciones guardadas.** | `calcular_estadistica` · `temperature_c`, `average`, Bogotá, límites inclusivos UTC y proveedor configurado OpenWeather. | **17,86 °C** en **11 filas**. Mostrar ciudad, filtros, proveedor, conteo e IDs de muestra `49, 53, 56, 58, 2113`. El promedio usa todas las filas coincidentes. |
| **Compara la temperatura promedio de Bogotá y Bucaramanga, Colombia (CO), entre 2026-11-26T00:00:00Z y 2026-11-27T00:00:00Z. Da la diferencia Bogotá menos Bucaramanga.** | `comparar_ciudades` · la misma métrica, operación y ventana en ambas ciudades. | **17,86 °C** (11), **26,69 °C** (10), diferencia **−8,83 °C**. Mostrar evidencia por ciudad. Los IDs de muestra de Bucaramanga son `52, 55, 57, 2114, 2122`. Es una comparación descriptiva de observaciones guardadas. |
| **¿Cuál fue la temperatura promedio de Cali, Colombia (CO), entre 2026-01-01T00:00:00Z y 2026-01-02T00:00:00Z? Si no hay observaciones guardadas en ese rango, indícalo.** | `calcular_estadistica` · Cali, misma métrica, ventana UTC fija y proveedor OpenWeather. | `no_data`, **0 observaciones**, `value=null`. La traza esperada muestra ciudad, rango, proveedor y conteo. Explicar la abstención y la ausencia de una cifra. |

Usar una conversación preparada o solicitar autorización para una toma con Groq. Para mostrar persistencia, abrir la traza, recargar en la misma ventana, regresar a **ATMOS AI** y seleccionar la conversación existente si hace falta. Confirmar que se muestran el turno y su evidencia sin reenviar el mensaje. Alternativa visual: [captura de traza controlada](../screenshots/phase6-agent-mocked-desktop.png), rotulada como simulación, junto con los resultados del ensayo real en el registro. Mantener la espera del modelo fuera de la edición final.
