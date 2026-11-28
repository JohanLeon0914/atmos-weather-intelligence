import { act, renderHook } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useWeatherSocket } from "./useWeatherSocket";

class FakeWebSocket {
  static OPEN = 1;
  static instances: FakeWebSocket[] = [];
  readyState = 0;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;
  constructor(readonly url: string) { FakeWebSocket.instances.push(this); }
  send(message: string) { this.sent.push(message); }
  close() { this.readyState = 3; this.onclose?.(); }
  open() { this.readyState = FakeWebSocket.OPEN; this.onopen?.(); }
  receive(value: unknown) { this.onmessage?.({ data: JSON.stringify(value) }); }
}

const cityId = "00000000-0000-4000-8000-000000000001";
const event = (id: number, timestamp: string, eventId = `event-${id}`) => ({
  type: "weather.observation.created.v1", schema_version: 1, event_id: eventId,
  city_id: cityId, observation_id: id, observation_timestamp: timestamp,
  event_timestamp: timestamp, payload: { temperature_c: 18, humidity_percent: 60, wind_speed_mps: 2, provider: "demo" },
});

describe("weather WebSocket lifecycle", () => {
  beforeEach(() => {
    FakeWebSocket.instances = [];
    vi.stubGlobal("WebSocket", FakeWebSocket);
  });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("subscribes after open, validates and deduplicates events, then unsubscribes on cleanup", async () => {
    const onEvent = vi.fn();
    const onReconcile = vi.fn();
    const hook = renderHook(() => useWeatherSocket([cityId], onEvent, onReconcile), { wrapper: StrictMode });
    await act(async () => { await Promise.resolve(); });
    expect(FakeWebSocket.instances).toHaveLength(1);
    const socket = FakeWebSocket.instances[0];
    expect(socket.url).toContain("/ws/weather/");
    act(() => socket.open());
    expect(JSON.parse(socket.sent[0])).toEqual({ type: "weather.subscribe.v1", schema_version: 1, city_ids: [cityId] });
    act(() => socket.receive({ type: "weather.subscribed.v1", schema_version: 1, city_ids: [cityId], event_timestamp: new Date().toISOString() }));
    expect(hook.result.current).toBe("connected");
    expect(onReconcile).toHaveBeenCalledTimes(1);
    act(() => socket.receive(event(10, "2026-11-26T10:00:00Z")));
    act(() => socket.receive(event(10, "2026-11-26T10:00:00Z")));
    act(() => socket.receive(event(9, "2026-11-26T09:00:00Z")));
    expect(onEvent).toHaveBeenCalledTimes(1);
    expect(onEvent).toHaveBeenCalledWith(expect.objectContaining({ observation_id: 10 }));
    hook.unmount();
    expect(JSON.parse(socket.sent.at(-1) ?? "{}")).toEqual({ type: "weather.unsubscribe.v1", schema_version: 1, city_ids: [cityId] });
    expect(socket.readyState).toBe(3);
  });

  it("reconnects with a bounded delay and resubscribes before REST reconciliation", async () => {
    vi.useFakeTimers();
    vi.spyOn(Math, "random").mockReturnValue(0.99);
    const onReconcile = vi.fn();
    const hook = renderHook(() => useWeatherSocket([cityId], vi.fn(), onReconcile));
    await act(async () => { await Promise.resolve(); });
    const first = FakeWebSocket.instances[0];
    act(() => first.open());
    act(() => first.receive({ type: "weather.subscribed.v1", schema_version: 1, city_ids: [cityId] }));
    act(() => first.close());
    expect(hook.result.current).toBe("disconnected");
    act(() => vi.advanceTimersByTime(1000));
    expect(FakeWebSocket.instances).toHaveLength(2);
    const second = FakeWebSocket.instances[1];
    act(() => second.open());
    expect(JSON.parse(second.sent[0])).toEqual({ type: "weather.subscribe.v1", schema_version: 1, city_ids: [cityId] });
    act(() => second.receive({ type: "weather.subscribed.v1", schema_version: 1, city_ids: [cityId] }));
    expect(hook.result.current).toBe("connected");
    expect(onReconcile).toHaveBeenCalledTimes(2);
  });

  it("pauses retries while offline and reconnects immediately when connectivity returns", async () => {
    const online = vi.spyOn(navigator, "onLine", "get");
    online.mockReturnValue(true);
    const hook = renderHook(() => useWeatherSocket([cityId], vi.fn(), vi.fn()));
    await act(async () => { await Promise.resolve(); });
    const first = FakeWebSocket.instances[0];
    act(() => first.open());
    act(() => first.receive({ type: "weather.subscribed.v1", schema_version: 1, city_ids: [cityId] }));

    online.mockReturnValue(false);
    act(() => window.dispatchEvent(new Event("offline")));
    expect(hook.result.current).toBe("disconnected");
    expect(first.readyState).toBe(3);
    online.mockReturnValue(true);
    act(() => window.dispatchEvent(new Event("online")));
    expect(FakeWebSocket.instances).toHaveLength(2);
    act(() => FakeWebSocket.instances[1].open());
    expect(JSON.parse(FakeWebSocket.instances[1].sent[0])).toEqual({ type: "weather.subscribe.v1", schema_version: 1, city_ids: [cityId] });
    hook.unmount();
    online.mockRestore();
  });
});
