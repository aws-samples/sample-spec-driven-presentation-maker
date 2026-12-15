// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The local Web UI's pages carry the shared outer-page policy (shared/outer_page_csp.json):
 * frame-src limited to this server, so a framed deck or block cannot navigate its frame to
 * another site. /api/ responses keep their own CSP. The cloud build is a static export and
 * gets the same policy from CloudFront (infra/test/web-ui-stack.test.ts).
 */
import { afterEach, describe, expect, it, vi } from "vitest"

async function loadConfig(mode: string | undefined) {
  vi.resetModules()
  vi.stubEnv("NEXT_PUBLIC_MODE", mode ?? "")
  return import("../../next.config")
}

afterEach(() => {
  vi.unstubAllEnvs()
})

describe("next.config outer-page CSP", () => {
  it("renders the shared policy with {decks} replaced", async () => {
    const { outerPagePolicy } = await loadConfig("local")
    expect(outerPagePolicy("'self'")).toBe("frame-src 'self'")
    expect(outerPagePolicy("https://b.s3.r.amazonaws.com")).toBe("frame-src https://b.s3.r.amazonaws.com")
  })

  it("local mode sends it on pages and not on /api/", async () => {
    const { default: config } = await loadConfig("local")
    const rules = await config.headers!()
    expect(rules).toHaveLength(1)
    const [rule] = rules
    expect(rule.headers).toEqual([{ key: "Content-Security-Policy", value: "frame-src 'self'" }])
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
