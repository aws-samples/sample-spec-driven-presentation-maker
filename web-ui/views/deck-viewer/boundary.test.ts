// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
// @vitest-environment node
/**
 * The deck viewer's outer part reaches its host through bridge.js alone (eslint.config.mjs,
 * `deckViewerLayer`). Like the surface's boundary test, this hands ESLint a breach of each kind
 * the two layers share (`REACH`) and expects it refused, and checks the view's own lists hold too.
 */

import { describe, expect, it } from "vitest"
import { ESLint } from "eslint"
import { REACH_CASES } from "@/deck-surface/testing/reachCases"

const eslint = new ESLint({ cwd: process.cwd() })

async function errors(filePath: string, code: string): Promise<string[]> {
  const [result] = await eslint.lintText(code, { filePath })
  return result.messages.filter((m) => m.severity === 2).map((m) => `${m.ruleId}: ${m.message}`)
}

const INSIDE = "views/deck-viewer/Probe.tsx"

describe("the deck viewer's boundary (lint)", () => {
  it.each([
    ...REACH_CASES,
    ["fetch", `export const v = fetch("/api/decks")`, "no-restricted-globals"],
    ["window.parent", `export const v = window.parent`, "no-restricted-properties"],
    ["postMessage", `export function f(w: Window) { w.postMessage({}, "*") }`, "no-restricted-syntax"],
  ])("the view cannot use %s", async (_what, code, rule) => {
    const found = await errors(INSIDE, code)
    expect(found.some((m) => m.startsWith(rule)), found.join("\n")).toBe(true)
  })
})
