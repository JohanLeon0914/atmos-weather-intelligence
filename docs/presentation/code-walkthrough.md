# Recorrido de código

**Tiempo de explicación 1:55.** El resto de la escena queda para cambiar de pestaña. Anclas verificadas en el árbol de trabajo de Fase 8.1.

| Máx. | Fragmento y líneas | Qué marcar en pantalla | Explicación y decisión |
| --- | --- | --- | --- |
| 25 s | [`backend/weather/providers/openweather.py:78–99`](../../backend/weather/providers/openweather.py#L78-L99) · `OpenWeatherProvider.fetch_current` | Extracción de medidas, conversión a UTC y `NormalizedObservation`. | «Cada adaptador traduce un contrato externo al modelo interno. La estrategia de proveedor se elige por configuración». Pestañas de referencia: [protocolo `WeatherProvider`, 19–22](../../backend/weather/domain.py#L19-L22) y [factoría, 9–20](../../backend/weather/providers/factory.py#L9-L20). |
| 35 s | [`backend/weather/services.py:83–128`](../../backend/weather/services.py#L83-L128) · `WeatherIngestionService.get_current` | Relectura tras lock, ventana mínima, `fetch_current`, `persist`, `_cache` y captura de `ProviderError`. | «Reviso de nuevo si otro proceso ya avanzó. Si el proveedor falla, busco la última fila del mismo proveedor». La lectura inicial y el atajo de caché están en [46–63](../../backend/weather/services.py#L46-L63), el fallback y 503 en [136–152](../../backend/weather/services.py#L136-L152). |
| 25 s | [`backend/weather/models.py:86–98`](../../backend/weather/models.py#L86-L98) · `WeatherData.Meta` | `city + provider + timestamp`, identidad opcional del proveedor e índice `city, -timestamp, -id`. | «PostgreSQL protege la identidad de la observación y puede recorrer el histórico con un orden estable». |
| 30 s | [`backend/agents/tools.py:75–101`](../../backend/agents/tools.py#L75-L101) · `ToolRegistry.execute` | `self._tools.get`, `model_validate` antes de `handler` y validación del resultado. | «El modelo propone una tool. El registro decide si existe y si los argumentos permiten ejecutar la operación». Las reglas de rango están en [`backend/agents/schemas.py:30–42`](../../backend/agents/schemas.py#L30-L42). |

## Referencias si sobran segundos

- [`backend/weather/repositories.py:17–38`](../../backend/weather/repositories.py#L17-L38) · `WeatherRepository.persist`. `get_or_create` y `transaction.on_commit` solo en inserción. El callback puede ejecutarse antes de actualizar la caché.
- [`frontend/src/App.tsx:191–218`](../../frontend/src/App.tsx#L191-L218) · `App`. `invalidateQueries`, UUIDs canónicos en Query Keys y refresco alternativo para el dashboard cuando se pierde la conexión.
- [`frontend/src/features/weather/useWeatherSocket.ts:90–111`](../../frontend/src/features/weather/useWeatherSocket.ts#L90-L111) · `useWeatherSocket`. Deduplicación y control de orden antes de agrupar la reconciliación.
- [`backend/agents/repository.py:90–157`](../../backend/agents/repository.py#L90-L157) · `WeatherQueryRepository.statistic` y `compare`. `AVG` de PostgreSQL y diferencia de promedios redondeados en backend.
- [`backend/weather/management/commands/cloud_refresh.py`](../../backend/weather/management/commands/cloud_refresh.py) · `Command`. Ejecución finita y reutilización de la lógica de refresco. [Plan de despliegue](../../infra/cloud/README.md).
