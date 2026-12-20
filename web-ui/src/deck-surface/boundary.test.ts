// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
// @vitest-environment node
/**
 * The deck surface's boundary is kept by lint (eslint.config.mjs, `deckSurfaceLayer`). A rule
 * that matches no file, or that a later block replaced, fails nothing and nobody notices; so
 * this test hands ESLint a breach of each kind and expects it to be refused, and a few
 * imports that must stay allowed.
 */

import { describe, expect, it } from "vitest"
import { ESLint } from "eslint"
import { REACH_CASES } from "./testing/reachCases"

const eslint = new ESLint({ cwd: process.cwd() })

async function errors(filePath: string, code: string): Promise<string[]> {
  const [result] = await eslint.lintText(code, { filePath })
  return result.messages.filter((m) => m.severity === 2).map((m) => `${m.ruleId}: ${m.message}`)
}

const INSIDE = "src/deck-surface/comments/Probe.tsx"
const OUTSIDE = "src/components/deck/Probe.tsx"
const IMPORTS = "@typescript-eslint/no-restricted-imports"

describe("the deck surface's boundary (lint)", () => {
  it.each([
    ["a service", `import { createReview } from "@/services/deckService"\nexport const f = createReview`],
    ["a hook of the Web UI", `import { useIsMobile } from "@/hooks/UseMobile"\nexport const f = useIsMobile`],
    ["a lib of the Web UI", `import { previewIdentity } from "@/lib/preview"\nexport const f = previewIdentity`],
    ["a component of the Web UI", `import { AppShell } from "@/components/AppShell"\nexport const f = AppShell`],
    ["a relative path out of the surface", `import { previewIdentity } from "../../lib/preview"\nexport const f = previewIdentity`],
    ["a relative path up inside the surface", `import type { DeckPorts } from "../ports"\nexport type P = DeckPorts`],
    ["a path that starts beside the file and climbs out", `import { previewIdentity } from "./../../lib/preview"\nexport const f = previewIdentity`],
    ["a path that starts in the surface and climbs out", `import { previewIdentity } from "@/deck-surface/../lib/preview"\nexport const f = previewIdentity`],
    ["a toast", `import { toast } from "sonner"\nexport const f = toast`],
    ["a portal", `import { createPortal } from "react-dom"\nexport const f = createPortal`],
    ["a package the surface does not carry", `import { motion } from "motion/react"\nexport const f = motion`],
  ])("the surface cannot import %s", async (_what, code) => {
    const found = await errors(INSIDE, code)
    expect(found.some((m) => m.startsWith(IMPORTS)), found.join("\n")).toBe(true)
  })

  it("the surface imports React, next-intl, its icons, its own files and its neighbours", async () => {
    const code = [
      `import { useState } from "react"`,
      `import { useTranslations } from "next-intl"`,
      `import { X } from "lucide-react"`,
      `import TextareaAutosize from "react-textarea-autosize"`,
      `import type { DeckPorts } from "@/deck-surface/ports"`,
      `import { placeCard } from "./placement"`,
      `export const all = [useState, useTranslations, X, TextareaAutosize, placeCard] as const`,
      `export type P = DeckPorts`,
    ].join("\n")
    expect(await errors(INSIDE, code)).toEqual([])
  })

  it.each([
    ["localStorage", `export const v = localStorage.getItem("k")`, "no-restricted-globals"],
    ["window.localStorage", `export const v = window.localStorage.getItem("k")`, "no-restricted-properties"],
    ["sessionStorage", `export const v = sessionStorage.getItem("k")`, "no-restricted-globals"],
    ["indexedDB", `export const v = indexedDB.open("k")`, "no-restricted-globals"],
    ["fetch", `export const v = fetch("/api/decks")`, "no-restricted-globals"],
    ["XMLHttpRequest", `export const v = new XMLHttpRequest()`, "no-restricted-globals"],
    ["WebSocket", `export const v = new WebSocket("wss://example.com")`, "no-restricted-globals"],
    ["window.open", `export const v = window.open("https://example.com")`, "no-restricted-properties"],
    ["document.cookie", `export const v = document.cookie`, "no-restricted-properties"],
    ["navigator.clipboard", `export const v = navigator.clipboard.writeText("x")`, "no-restricted-properties"],
    ["window.parent", `export const v = window.parent`, "no-restricted-properties"],
    ["window.top", `export const v = window.top`, "no-restricted-properties"],
    ["window.opener", `export const v = window.opener`, "no-restricted-properties"],
    ["a bare parent", `export const v = parent.location`, "no-restricted-globals"],
    ["postMessage", `export function f(w: Window) { w.postMessage({}, "*") }`, "no-restricted-syntax"],
    ["a message listener", `export function f() { window.addEventListener("message", () => {}) }`, "no-restricted-syntax"],
    ["onmessage", `export function f() { window.onmessage = () => {} }`, "no-restricted-syntax"],
    ["onMessage on an element", `export const P = () => <div onMessage={() => {}} />`, "no-restricted-syntax"],
    ["dangerouslySetInnerHTML", `export const P = () => <div dangerouslySetInnerHTML={{ __html: "" }} />`, "no-restricted-syntax"],
    ["innerHTML", `export function f(el: HTMLElement) { el.innerHTML = "" }`, "no-restricted-syntax"],
    ["insertAdjacentHTML", `export function f(el: HTMLElement) { el.insertAdjacentHTML("beforeend", "") }`, "no-restricted-syntax"],
    ["an iframe", `export const P = () => <iframe title="x" />`, "no-restricted-syntax"],
    ["words written in the markup", `export const P = () => <p>Send the comments</p>`, "react/jsx-no-literals"],
    ["a lazy import", `export async function f() { return await import("@/lib/preview") }`, "no-restricted-syntax"],
    ["a bare open", `export const v = open("https://x")`, "no-restricted-globals"],
    ["words in an aria-label", `export const P = () => <button aria-label="Close" />`, "no-restricted-syntax"],
    ["words in an alt", `export const P = () => <img alt="x" />`, "no-restricted-syntax"],
    ["words in a title written in braces", `export const P = () => <p title={\`Close\`} />`, "no-restricted-syntax"],
    ["words written in braces", `export const P = () => <p>{"Hello"}</p>`, "no-restricted-syntax"],
    ...REACH_CASES,
  ])("the surface cannot use %s", async (_what, code, rule) => {
    const found = await errors(INSIDE, code)
    expect(found.some((m) => m.startsWith(rule)), found.join("\n")).toBe(true)
  })

  it("a separator in braces and words from the messages are allowed", async () => {
    const code = [
      `import { useTranslations } from "next-intl"`,
      `export function P() {`,
      `  const t = useTranslations("deckSurface")`,
      `  return <button aria-label={t("x")}><span>{"·"}</span></button>`,
      `}`,
    ].join("\n")
    expect(await errors(INSIDE, code)).toEqual([])
  })

  it("a frame's messages are heard through SandboxFrame's onMessage", async () => {
    const code = [
      `import { SandboxFrame } from "@/deck-surface/ui/SandboxFrame"`,
      `export const P = () => <SandboxFrame sandbox="" src="a.html" title="" onMessage={() => {}} />`,
    ].join("\n")
    expect(await errors(INSIDE, code)).toEqual([])
  })

  it("a test of the surface and its test ports are not held to the surface's rules", async () => {
    const code = `import { renderWithIntl } from "@/test/renderWithIntl"\nexport const v = [renderWithIntl, localStorage.getItem("k")]`
    expect(await errors("src/deck-surface/comments/Probe.test.tsx", code)).toEqual([])
    expect(await errors("src/deck-surface/testing/probe.ts", code)).toEqual([])
  })

  it.each([
    ["a page or a component", OUTSIDE],
    ["the Local server code, whose own layer rules replace the general block", "src/lib/local/chat.ts"],
    ["an API route", "src/app/api/decks/probe/route.ts"],
  ])("%s cannot import a file inside the surface", async (_what, filePath) => {
    const found = await errors(filePath, `import { loadDrafts } from "@/deck-surface/comments/drafts"\nexport const f = loadDrafts`)
    expect(found.some((m) => m.startsWith(IMPORTS)), found.join("\n")).toBe(true)
    const relative = await errors(filePath, `import { loadDrafts } from "../../deck-surface/comments/drafts"\nexport const f = loadDrafts`)
    expect(relative.some((m) => m.startsWith(IMPORTS)), relative.join("\n")).toBe(true)
  })

  it("what is outside enters through the index, and server code through comments/limits", async () => {
    const code = [
      `import { ReviewProvider } from "@/deck-surface"`,
      `import { MAX_COMMENTS } from "@/deck-surface/comments/limits"`,
      `export const all = [ReviewProvider, MAX_COMMENTS] as const`,
    ].join("\n")
    expect(await errors(OUTSIDE, code)).toEqual([])
    expect(await errors("src/lib/review/probe.ts", code)).toEqual([])
  })
}, 120_000)
