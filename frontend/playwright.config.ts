import { defineConfig } from "@playwright/test";

// Smoke test of the production build: `npm run build && npx playwright test`. The API must be running on :8000
// (`.venv/bin/uvicorn backend.api.app:app --port 8000`); `vite preview` proxies /api to it.
export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  expect: { timeout: 60_000 },
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:4173", channel: "chrome", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
  webServer: { command: "npx vite preview --host 127.0.0.1 --port 4173 --strictPort", url: "http://127.0.0.1:4173", reuseExistingServer: true, timeout: 60_000 },
});
