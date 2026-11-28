import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";

class TestResizeObserver implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});
vi.stubGlobal("ResizeObserver", TestResizeObserver);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
