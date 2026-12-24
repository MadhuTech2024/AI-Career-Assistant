import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  reporter: "line",
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command: ".\\.venv\\Scripts\\python.exe -c \"from pathlib import Path; Path('e2e.db').unlink(missing_ok=True); from app.database.base import Base; from app.database.session import engine; import app.models; Base.metadata.create_all(engine); import uvicorn; uvicorn.run('app.main:app', host='127.0.0.1', port=8001)\"",
      cwd: "../backend",
      url: "http://127.0.0.1:8001/health",
      reuseExistingServer: true,
      timeout: 120_000,
      env: {
        DATABASE_URL: "sqlite+pysqlite:///./e2e.db",
        JWT_SECRET: "e2e-only-signing-secret-not-for-production-123456",
        JWT_ALGORITHM: "HS256",
        JWT_ACCESS_TOKEN_EXPIRE_MINUTES: "30",
        GEMINI_API_KEY: "",
        CORS_ORIGINS: '["http://127.0.0.1:5173"]',
      },
    },
    {
      command: "npm run dev -- --host 127.0.0.1",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: true,
      timeout: 120_000,
      env: {
        API_PROXY_TARGET: "http://127.0.0.1:8001",
      },
    },
  ],
});
