// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import fs from "fs"
import path from "path"
import type { NextConfig } from "next"

const isLocal = process.env.NEXT_PUBLIC_MODE === "local"

/**
 * The Content-Security-Policy of the Web UI pages (`web-ui` in
 * sdpm/sdpm/engine/html/outer_page_csp.json, also read by infra/lib/web-ui-stack.ts for the
 * AWS stack), with `{decks}` replaced by where decks are served from. Locally that is this
 * server (`/api/preview`), so `'self'`.
 */
export function outerPagePolicy(decks: string): string {
  const file = path.join(__dirname, "..", "sdpm", "sdpm", "engine", "html", "outer_page_csp.json")
  const { "web-ui": directives } = JSON.parse(fs.readFileSync(file, "utf-8")) as { "web-ui": Record<string, string[]> }
  return Object.entries(directives)
    .map(([name, sources]) => [name, ...sources.map((s) => (s === "{decks}" ? decks : s))].join(" "))
    .join("; ")
}

const nextConfig: NextConfig = {
  distDir: "build",
  // The dev-only "N" badge sits in a corner, and every corner holds a control (rail, send button).
  // Build and runtime errors still open the dev overlay.
  devIndicators: false,
  ...(isLocal
    ? {
        // Pages only: /api/preview serves decks and blocks with a CSP of their own.
        headers: async () => [{
          source: "/:path((?!api/).*)",
          headers: [{ key: "Content-Security-Policy", value: outerPagePolicy("'self'") }],
        }],
      }
    : { output: "export" as const, trailingSlash: true }),
}

export default nextConfig
