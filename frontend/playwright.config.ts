import { defineConfig } from "@playwright/test";

const deployedUrl = process.env.PLAYWRIGHT_BASE_URL;
export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL: deployedUrl || "http://127.0.0.1:15173",
    headless: true,
    viewport: { width: 1440, height: 1000 },
  },
  webServer: deployedUrl ? undefined : [
    {
      command: "python -m uvicorn backend.app.main:app --port 18000",
      cwd: "..",
      url: "http://127.0.0.1:18000/api/health",
      env: {
        STUDY_INPUT_DIR: "storage/browser-study-fixtures",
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
