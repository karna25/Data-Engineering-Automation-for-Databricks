/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local single-user app: bind to loopback only. The backend allows CORS from this origin.
// START_POC.cmd sets DBXAUTO_BACKEND_URL when the backend runs on a port other than 8000.
const backend = process.env.DBXAUTO_BACKEND_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": backend },
  },
  preview: { host: "127.0.0.1", port: 5173, strictPort: true, proxy: { "/api": backend } },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    globals: false,
  },
});
