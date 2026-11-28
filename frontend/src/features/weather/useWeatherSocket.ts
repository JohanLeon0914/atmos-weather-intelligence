import { useEffect, useRef, useState } from "react";

export type SocketStatus = "connecting" | "connected" | "reconnecting" | "disconnected" | "unavailable";
type WeatherEvent = {
  type: "weather.observation.created.v1";
  schema_version: 1;
  event_id: string;
  city_id: string;
  observation_id: number;
  observation_timestamp: string;
  event_timestamp: string;
  payload: { temperature_c: number; humidity_percent: number; wind_speed_mps: number; provider: string };
};

function websocketUrl(): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/weather/`;
}

function isWeatherEvent(value: unknown): value is WeatherEvent {
  if (!value || typeof value !== "object") return false;
  const event = value as Partial<WeatherEvent>;
  return event.type === "weather.observation.created.v1" && event.schema_version === 1
    && typeof event.event_id === "string" && typeof event.city_id === "string"
    && Number.isInteger(event.observation_id) && typeof event.observation_timestamp === "string"
    && Number.isFinite(Date.parse(event.observation_timestamp)) && typeof event.event_timestamp === "string"
    && !!event.payload && Number.isFinite(event.payload.temperature_c)
    && Number.isFinite(event.payload.humidity_percent) && Number.isFinite(event.payload.wind_speed_mps)
    && typeof event.payload.provider === "string";
}

export function useWeatherSocket(
  cityIds: string[],
  onEvent: (event: WeatherEvent) => void,
  onReconcile: () => void,
) {
  const [status, setStatus] = useState<SocketStatus>("connecting");
  const callbackRef = useRef({ onEvent, onReconcile });
  const subscribedRef = useRef<string[]>([]);
  const eventsRef = useRef(new Set<string>());
  const observationsRef = useRef(new Set<string>());
  const newestRef = useRef(new Map<string, { id: number; timestamp: number }>());
  const reconcileTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const idsKey = [...new Set(cityIds)].sort().join(",");

  useEffect(() => {
    callbackRef.current = { onEvent, onReconcile };
  }, [onEvent, onReconcile]);

  useEffect(() => {
    const ids = idsKey ? idsKey.split(",") : [];
    if (!ids.length) return;
    let active = true;
    let socket: WebSocket | undefined;
    let retries = 0;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let acknowledged = false;

    const connect = () => {
      if (!active) return;
      setStatus(retries ? "reconnecting" : "connecting");
      acknowledged = false;
      let opened: WebSocket;
      try {
        opened = new WebSocket(websocketUrl());
      } catch {
        scheduleReconnect();
        return;
      }
      socket = opened;
      opened.onopen = () => {
        if (!active || socket !== opened) return;
        opened.send(JSON.stringify({ type: "weather.subscribe.v1", schema_version: 1, city_ids: ids }));
      };
      opened.onmessage = (message) => {
        if (!active || socket !== opened) return;
        try {
          const value: unknown = JSON.parse(String(message.data));
          if (value && typeof value === "object" && "type" in value) {
            const type = (value as { type?: unknown }).type;
            if (type === "weather.subscribed.v1") {
              const ack = value as { schema_version?: unknown; city_ids?: unknown };
              if (ack.schema_version !== 1 || !Array.isArray(ack.city_ids)) return;
              const acknowledgedCities = ack.city_ids.filter((id): id is string => typeof id === "string");
              if (ids.some((id) => !acknowledgedCities.includes(id))) {
                setStatus("unavailable");
                opened.close(4000, "subscription rejected");
                return;
              }
              acknowledged = true;
              retries = 0;
              subscribedRef.current = acknowledgedCities;
              setStatus("connected");
              callbackRef.current.onReconcile();
              return;
            }
            if (type === "weather.error.v1") {
              setStatus("unavailable");
              opened.close(4000, "subscription rejected");
              return;
            }
          }
          if (!isWeatherEvent(value)) return;
          const observationKey = `${value.city_id}:${value.observation_id}`;
          if (!ids.includes(value.city_id) || eventsRef.current.has(value.event_id) || observationsRef.current.has(observationKey)) return;
          const timestamp = new Date(value.observation_timestamp).getTime();
          const newest = newestRef.current.get(value.city_id);
          if (!Number.isFinite(timestamp) || (newest && (timestamp < newest.timestamp || (timestamp === newest.timestamp && value.observation_id <= newest.id)))) return;
          eventsRef.current.add(value.event_id);
          observationsRef.current.add(observationKey);
          newestRef.current.set(value.city_id, { id: value.observation_id, timestamp });
          if (eventsRef.current.size > 500) eventsRef.current.delete(eventsRef.current.values().next().value as string);
          if (observationsRef.current.size > 500) observationsRef.current.delete(observationsRef.current.values().next().value as string);
          callbackRef.current.onEvent(value);
          if (!reconcileTimer.current) {
            reconcileTimer.current = setTimeout(() => {
              reconcileTimer.current = null;
              callbackRef.current.onReconcile();
            }, 500);
          }
        } catch {
          // Ignore malformed or unsupported payloads; REST remains authoritative.
        }
      };
      opened.onerror = () => {
        if (active) setStatus("unavailable");
      };
      opened.onclose = () => {
        if (!active || socket !== opened) return;
        if (acknowledged) subscribedRef.current = [];
        scheduleReconnect();
      };
    };

    const scheduleReconnect = () => {
      if (!active || retryTimer) return;
      if (!navigator.onLine) {
        setStatus("disconnected");
        return;
      }
      retries += 1;
      const capped = Math.min(30_000, 1_000 * 2 ** Math.min(retries - 1, 5));
      const delay = Math.round(capped * (0.75 + Math.random() * 0.25));
      setStatus(retries > 1 ? "reconnecting" : "disconnected");
      retryTimer = setTimeout(() => {
        retryTimer = undefined;
        connect();
      }, delay);
    };

    const onVisible = () => {
      if (document.visibilityState === "visible" && socket?.readyState === WebSocket.OPEN && !acknowledged) {
        socket.send(JSON.stringify({ type: "weather.subscribe.v1", schema_version: 1, city_ids: ids }));
      }
    };
    const onOffline = () => {
      if (retryTimer) clearTimeout(retryTimer);
      retryTimer = undefined;
      setStatus("disconnected");
      socket?.close();
    };
    const onOnline = () => {
      if (retryTimer) clearTimeout(retryTimer);
      retryTimer = undefined;
      if (socket?.readyState !== WebSocket.OPEN) connect();
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    queueMicrotask(connect);
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
      if (retryTimer) clearTimeout(retryTimer);
      if (reconcileTimer.current) clearTimeout(reconcileTimer.current);
      reconcileTimer.current = null;
      if (socket?.readyState === WebSocket.OPEN && subscribedRef.current.length) {
        socket.send(JSON.stringify({ type: "weather.unsubscribe.v1", schema_version: 1, city_ids: subscribedRef.current }));
      }
      socket?.close();
    };
  }, [idsKey]);

  return idsKey ? status : "disconnected";
}
