// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Playwright E2E config — runs the Web UI in Local mode against a stub
 * ACP agent (e2e/stub-agent.mjs), so no AWS and no kiro-cli are needed.
 *
 * Sandbox: decks, agent config, V2's session store and the user config dir (prompts, styles)
 * live under e2e/.tmp (see global-setup.ts).
 */
import { defineConfig } from "@playwright/test"
import path from "path"

const TMP = path.resolve(__dirname, "e2e", ".tmp")
// SDPM_E2E_PORT: another checkout's run can hold the default port meanwhile.
const PORT = Number(process.env.SDPM_E2E_PORT ?? 3199)

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.spec.ts",
  globalSetup: "./e2e/global-setup.ts",
  timeout: 60_000,
  // Single worker: tests share one dev server and one deck sandbox
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
  },
  webServer: {
    // Loopback only: the local API routes (file access, /api/open) have no auth.
    command: `npx next dev --turbopack --hostname 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      NEXT_PUBLIC_MODE: "local",
      SDPM_DECK_ROOT: path.join(TMP, "decks"),
      SDPM_ACP_CONFIG_DIR: path.join(TMP, "config"),
      SDPM_KIRO_SESSIONS_DIR: path.join(TMP, "kiro-sessions"),
      // The user config dir (prompt presets, styles, guides): keeps ~/.config/sdpm untouched.
      XDG_CONFIG_HOME: path.join(TMP, "xdg-config"),
      // The stub agent's prompt / answer lines (compose-async.spec.ts reads them).
      SDPM_STUB_TRACE: path.join(TMP, "stub-trace.jsonl"),
    },
  },
})
