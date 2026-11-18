import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  use: { headless: true, viewport: { width: 1440, height: 1000 } },
  webServer: [
    {
      command: "python -m uvicorn backend.app.main:app --port 18000",
      cwd: "..",
      url: "http://127.0.0.1:18000/api/health",
      env: {
        DATABASE_URL: "sqlite:///./storage/browser-test.db",
        UPLOAD_DIR: "storage/browser-test-uploads",
      },
    },
    {
      command: "npm run dev -- --port 15173 --strictPort",
      url: "http://127.0.0.1:15173",
      env: { API_TARGET: "http://127.0.0.1:18000" },
    },
  ],
});
