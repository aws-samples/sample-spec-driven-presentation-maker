// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The local Web UI's pages carry the outer-page policy (`web-ui` in outer_page_csp.json):
 * frame-src limited to this server, so a framed deck or block cannot navigate its frame to
 * another site. Next to it, `web-ui-report-only` as Content-Security-Policy-Report-Only: what
 * the pages may load, reported and not blocked. /api/ responses keep their own CSP. The cloud
 * build is a static export and gets the same policies from CloudFront
 * (infra/test/web-ui-stack.test.ts).
 */
import { afterEach, describe, expect, it, vi } from "vitest"

async function loadConfig(mode: string | undefined) {
  vi.resetModules()
  vi.stubEnv("NEXT_PUBLIC_MODE", mode ?? "")
  return import("../../next.config")
}

const LOCAL_REPORT_ONLY = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
  + "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'none'"

afterEach(() => {
  vi.unstubAllEnvs()
})

describe("next.config outer-page CSP", () => {
  it("renders the shared policy with {decks} replaced", async () => {
    const { outerPagePolicy } = await loadConfig("local")
    expect(outerPagePolicy("web-ui", { decks: "'self'" })).toBe("frame-src 'self'")
    expect(outerPagePolicy("web-ui", { decks: "https://b.s3.r.amazonaws.com" })).toBe("frame-src https://b.s3.r.amazonaws.com")
    expect(() => outerPagePolicy("web-ui", {})).toThrow(/no value for \{decks\}/)
  })

  it("renders the Report-Only load policy; an empty value drops the source", async () => {
    const { outerPagePolicy, localReportOnlyPolicy } = await loadConfig("local")
    const local = LOCAL_REPORT_ONLY
    expect(outerPagePolicy("web-ui-report-only", { decks: "'self'", backends: "" })).toBe(local)
    expect(localReportOnlyPolicy(false)).toBe(local)
    // next dev: React's dev build calls eval.
    expect(localReportOnlyPolicy(true)).toBe(local.replace("script-src 'self'", "script-src 'unsafe-eval' 'self'"))
    expect(outerPagePolicy("web-ui-report-only", { decks: "https://d", backends: "https://api wss://ws" }))
      .toContain("connect-src 'self' https://api wss://ws; frame-src https://d;")
  })

  it("local mode sends it on pages and not on /api/", async () => {
    const { default: config } = await loadConfig("local")
    const rules = await config.headers!()
    expect(rules).toHaveLength(1)
    const [rule] = rules
    expect(rule.headers).toEqual([
      { key: "Content-Security-Policy", value: "frame-src 'self'" },
      // vitest runs with NODE_ENV=test: no 'unsafe-eval'.
      { key: "Content-Security-Policy-Report-Only", value: LOCAL_REPORT_ONLY },
    ])
    // Next matches `source` with path-to-regexp; the capture is everything after the first "/".
    const pattern = new RegExp(`^/${rule.source.match(/^\/:path\((.*)\)$/)![1]}$`)
    for (const page of ["/", "/decks/", "/decks", "/styles/", "/templates/"]) expect(pattern.test(page), page).toBe(true)
    for (const api of ["/api/preview/d/output.html", "/api/agent/chat"]) expect(pattern.test(api), api).toBe(false)
  })

  it("the cloud build is a static export with no headers of its own", async () => {
    const { default: config } = await loadConfig(undefined)
    expect(config.output).toBe("export")
    expect(config.headers).toBeUndefined()
  })
})
