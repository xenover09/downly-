import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

function readAppVersion(): string {
  try {
    const versionFile = fileURLToPath(new URL("../backend/app/version.py", import.meta.url));
    const source = readFileSync(versionFile, "utf8");
    const match = source.match(/APP_VERSION\s*=\s*["']([^"']+)["']/);
    if (match?.[1]) {
      return match[1];
    }
  } catch {
    // Fall through to the safe default if the backend version file is unavailable.
  }
  return "0.0.0";
}

const appVersion = process.env.VITE_APP_VERSION || readAppVersion();

export default defineConfig({
  plugins: [react()],
  define: {
    "import.meta.env.VITE_APP_VERSION": JSON.stringify(appVersion),
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    globals: true,
    css: true,
  },
});
