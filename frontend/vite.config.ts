import { defineConfig, loadEnv } from "vite";
import type { Plugin } from "vite";
import react from "@vitejs/plugin-react";

function bundleSizeReport(): Plugin {
  return {
    name: "atmos-bundle-size-report",
    apply: "build",
    generateBundle(_options, bundle) {
      const sizes = new Map<string, number>();
      for (const output of Object.values(bundle)) {
        if (output.type !== "chunk") continue;
        for (const [id, module] of Object.entries(output.modules)) {
          const normalized = id.replaceAll("\\", "/");
          const match = normalized.match(/\/node_modules\/(?:\.pnpm\/[^/]+\/node_modules\/)?((?:@[^/]+\/)?[^/]+)/);
          const name = match?.[1] ?? "application";
          sizes.set(name, (sizes.get(name) ?? 0) + module.renderedLength);
        }
      }
      const largest = [...sizes.entries()].sort((left, right) => right[1] - left[1]).slice(0, 15);
      console.info("ATMOS bundle modules (rendered JS bytes, aggregated by package):");
      for (const [name, size] of largest) console.info(`  ${name}: ${size}`);
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    plugins: [react(), ...(process.env.ANALYZE_BUNDLE === "1" ? [bundleSizeReport()] : [])],
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        "/health": {
          target: env.VITE_PROXY_TARGET || "http://localhost:8000",
          changeOrigin: true,
        },
        "/api": {
          target: env.VITE_PROXY_TARGET || "http://localhost:8000",
          changeOrigin: true,
        },
        "/ws": {
          target: env.VITE_PROXY_TARGET || "http://localhost:8000",
          changeOrigin: true,
          ws: true,
        },
      },
    },
    test: {
      environment: "jsdom",
      css: true,
      setupFiles: "./src/test/setup.ts",
      exclude: ["e2e/**", "**/node_modules/**", "**/dist/**"],
    },
  };
});

