import { defineConfig } from "@playwright/test";

// The main flow, end to end, against the real backend with AI switched off: every AI step takes its
// fallback (rules profile, template briefing), so the run is free and repeatable.
const API_PORT = 8100;
const WEB_PORT = 3200;
// The backend's virtual environment keeps its Python in a different place on Windows.
const PYTHON = process.platform === "win32" ? "venv\\Scripts\\python.exe" : "./venv/bin/python";

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL: `http://localhost:${WEB_PORT}`, trace: "retain-on-failure" },
  webServer: [
    {
      command: `cd ../backend && ${PYTHON} -m uvicorn app.main:app --port ${API_PORT}`,
      url: `http://localhost:${API_PORT}/api/health`,
      reuseExistingServer: false,
      env: {
        AI_ENABLED: "false",
        // Repeated runs from one machine would otherwise hit the public-demo limits.
        LIMIT_FILES_PER_DAY: "0",
        LIMIT_ANALYSES_PER_DAY: "0",
        LIMIT_QUESTIONS_PER_DAY: "0",
        DATA_DIR: ".e2e-data",
        ALLOWED_ORIGINS: `http://localhost:${WEB_PORT}`,
      },
    },
    {
      command: `npx next dev -p ${WEB_PORT}`,
      url: `http://localhost:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: { NEXT_PUBLIC_API_URL: `http://localhost:${API_PORT}` },
    },
  ],
});
