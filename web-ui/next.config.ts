// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import fs from "fs"
import path from "path"
import type { NextConfig } from "next"

const isLocal = process.env.NEXT_PUBLIC_MODE === "local"

/**
 * A Content-Security-Policy of the Web UI pages (`web-ui` or `web-ui-report-only` in
 * sdpm/sdpm/engine/html/outer_page_csp.json, also read by infra/lib/web-ui-stack.ts for the
 * AWS stack), with each `{name}` replaced by `values[name]` (an empty value drops the source, a repeated one is kept once).
 * Locally decks are served by this server (`/api/preview`), so `decks` is `'self'`, and the
 * page calls nothing else, so `backends` is empty.
 */
export function outerPagePolicy(entry: "web-ui" | "web-ui-report-only", values: Record<string, string>): string {
  const file = path.join(__dirname, "..", "sdpm", "sdpm", "engine", "html", "outer_page_csp.json")
  const directives = (JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, Record<string, string[]>>)[entry]
  const source = (s: string): string => {
    const key = /^\{(\w+)\}$/.exec(s)?.[1]
    if (key === undefined) return s
    if (!(key in values)) throw new Error(`outer_page_csp.json ${entry}: no value for {${key}}`)
    return values[key]
  }
  return Object.entries(directives)
    .map(([name, sources]) => [name, ...new Set(sources.map(source).filter((s) => s !== ""))].join(" "))
    .join("; ")
}

const local = { decks: "'self'", backends: "" }

/**
 * The local Report-Only policy. `next dev` (React's dev build) calls eval for its debugging
 * aids, so a dev server adds `'unsafe-eval'` to script-src; a production build does not.
 */
export function localReportOnlyPolicy(dev: boolean): string {
  const policy = outerPagePolicy("web-ui-report-only", local)
  return dev ? policy.replace(/(^|; )script-src /, "$1script-src 'unsafe-eval' ") : policy
}

const nextConfig: NextConfig = {
  distDir: "build",
  // The dev-only "N" badge sits in a corner, and every corner holds a control (rail, send button).
  // Build and runtime errors still open the dev overlay.
  devIndicators: false,
  ...(isLocal
    ? {
        // Pages only: /api/preview serves decks and blocks with a CSP of their own. The
        // Report-Only policy blocks nothing; the browser reports a miss in the console.
        headers: async () => [{
          source: "/:path((?!api/).*)",
          headers: [
            { key: "Content-Security-Policy", value: outerPagePolicy("web-ui", local) },
            { key: "Content-Security-Policy-Report-Only", value: localReportOnlyPolicy(process.env.NODE_ENV === "development") },
          ],
        }],
      }
    : { output: "export" as const, trailingSlash: true }),
}

export default nextConfig
