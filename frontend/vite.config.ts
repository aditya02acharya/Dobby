import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: { tsconfigPaths: true },
  build: {
    // The content security policy allows fonts and images from our own address only, not from data URLs.
    assetsInlineLimit: 0,
    target: "es2023",
  },
  server: {
    host: "127.0.0.1",
    // Host stays as the browser sent it, because the API compares it with Origin.
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/setup.ts"],
    restoreMocks: true,
  },
});
