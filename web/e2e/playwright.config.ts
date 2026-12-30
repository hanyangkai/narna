import os from "node:os";
import path from "node:path";
import { defineConfig } from "@playwright/test";

// The real API and the production web build, on their own ports with an empty database. Nothing here reaches
// Meta, a carrier, a bank or an AI provider: NANA_SHOP_MODE=mock, and no provider keys are passed on.
const API = Number(process.env.E2E_API_PORT || 8765);
const WEB = Number(process.env.E2E_WEB_PORT || 4765);
const DATA = process.env.E2E_DATA || path.join(os.tmpdir(), `narna-e2e-${API}`);
const PYTHON = process.env.E2E_PYTHON || "python";

export const CASSO_TOKEN = "e2e-casso";

export default defineConfig({
  testDir: ".",
  outputDir: "./.out",
  fullyParallel: true,
  workers: 2,
  timeout: 90_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${WEB}`, locale: "vi-VN", screenshot: "only-on-failure",
    launchOptions: { executablePath: process.env.E2E_CHROMIUM || undefined } },
  projects: [
    { name: "setup", testMatch: "demo.setup.ts" },
    { name: "web", testMatch: "*.spec.ts", dependencies: ["setup"] },
    { name: "fuzz", testMatch: "fuzz.ts" },
  ],
  webServer: [
    {
      command: `rm -rf "${DATA}" && mkdir -p "${DATA}" && ${PYTHON} -m uvicorn app.main:app --port ${API} --log-level warning`,
      cwd: "../backend",
      url: `http://127.0.0.1:${API}/v1/health`,
      timeout: 60_000,
      stderr: process.env.E2E_LOG ? "pipe" : "ignore",
      env: {
        PYTHONPATH: path.resolve("../../src"),
        UAP_DATABASE_URL: `sqlite:///${DATA}/e2e.db`,
        UAP_TENANT_ROOT: path.join(DATA, "tenants"),
        UAP_RATE_LIMIT_PER_MIN: "1000000",
        NARNA_DISABLE_JOB_WORKER: "1",
        NANA_SHOP_MODE: "mock",
        NANA_SHOP_SECRET_KEY: "e2e",
        NANA_CASSO_SECURE_TOKEN: CASSO_TOKEN,
        NANA_USD_VND_RATE: "25000",
        NANA_VIETQR_BANK_ID: "970422",
        NANA_VIETQR_ACCOUNT_NO: "0123456789",
        NANA_VIETQR_ACCOUNT_NAME: "E2E",
        NANA_GEMINI_API_KEY: "", GEMINI_API_KEY: "", GOOGLE_API_KEY: "", UAP_GEMINI_API_KEY: "",
        NANA_OPENROUTER_API_KEY: "", OPENROUTER_API_KEY: "", OPENAI_API_KEY: "", ANTHROPIC_API_KEY: "",
      },
    },
    {
      cwd: "../frontend",
      command: `npx vite preview --host 127.0.0.1 --port ${WEB} --strictPort`,
      url: `http://127.0.0.1:${WEB}/`,
      env: { VITE_PROXY_TARGET: `http://127.0.0.1:${API}` },
    },
  ],
});
