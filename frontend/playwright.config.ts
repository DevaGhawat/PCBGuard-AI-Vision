import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  use: { headless: true, viewport: { width: 1440, height: 1000 } },
  webServer: [
    {
      command: "python -m uvicorn backend.app.main:app",
      cwd: "..",
      url: "http://127.0.0.1:8000/api/health",
      env: {
        DATABASE_URL: "sqlite:///./storage/browser-test.db",
        UPLOAD_DIR: "storage/browser-test-uploads",
      },
    },
    { command: "npm run dev", url: "http://127.0.0.1:5173" },
  ],
});
