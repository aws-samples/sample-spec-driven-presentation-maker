// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The view takes two namespaces of the Web UI's messages and no other (the rest would go into
 * its bundle), and every word it names is there.
 */

import { describe, expect, it } from "vitest"
import en from "../../messages/en.json"
import ja from "../../messages/ja.json"
import { withoutComments } from "@/deck-surface/testing/sources"
import { MESSAGES } from "./messages"
import { viewSources } from "./testing/sources"

const MESSAGES_FILE = viewSources(".ts").find(({ file }) => file === "messages.ts")!.text

function at(bundle: unknown, key: string): unknown {
  return key.split(".").reduce<unknown>((node, part) => (node && typeof node === "object" ? (node as Record<string, unknown>)[part] : undefined), bundle)
}

describe("the view's words", () => {
  it("are the deckSurface and mcpViews namespaces, imported by name", () => {
    const named = [...MESSAGES_FILE.matchAll(/import\s*\{([^}]*)\}\s*from\s*"\.\.\/\.\.\/messages\/(en|ja)\.json"/g)]
      .map((match) => [match[2], match[1].split(",").map((part) => part.trim().split(/\s+as\s+/)[0]).filter(Boolean).sort()])
    expect(named).toEqual([["en", ["deckSurface", "mcpViews"]], ["ja", ["deckSurface", "mcpViews"]]])
    expect(MESSAGES_FILE).not.toMatch(/import\s+\w+\s+from\s*"[^"]*\.json"/)
    expect(Object.keys(MESSAGES.en).sort()).toEqual(["deckSurface", "mcpViews"])
    expect(MESSAGES.en.mcpViews).toBe(en.mcpViews)
    expect(MESSAGES.ja.deckSurface).toBe(ja.deckSurface)
  })

  it("every key the view names is in the English and the Japanese messages", () => {
    const sources = viewSources(".ts", ".tsx").map(({ file, text }) => ({ file, text: withoutComments(text) }))
    const keys = sources.flatMap(({ file, text }) => {
      const namespace = text.match(/useTranslations\("([\w.]+)"\)/)?.[1]
      if (!namespace) return []
      return [...text.matchAll(/(?<![\w.])t\(\s*"([\w.]+)"/g)].map((match) => ({ file, key: `${namespace}.${match[1]}` }))
    })
    // Keys chosen by a condition: t(x ? "a" : "b").
    const chosen = sources.flatMap(({ file, text }) => {
      const namespace = text.match(/useTranslations\("([\w.]+)"\)/)?.[1]
      return namespace
        ? [...text.matchAll(/(?<![\w.])t\(\s*\w+\s*\?\s*"([\w.]+)"\s*:\s*"([\w.]+)"/g)].flatMap((m) => [m[1], m[2]].map((k) => ({ file, key: `${namespace}.${k}` })))
        : []
    })
    const all = [...keys, ...chosen]
    expect(all.length).toBeGreaterThan(20)
    const missing = all.filter(({ key }) => typeof at(en, key) !== "string" || typeof at(ja, key) !== "string")
      .map(({ file, key }) => `${file}: ${key}`)
    expect(missing).toEqual([])
  })

  it("the words ports.ts and App.tsx make from a key are there too", () => {
    for (const key of ["badAnswer", "hostRefusedCall", "hostRefusedMessage", "styleMissing", "couldNotStart", "couldNotLoadDeck",
      "noDeckPassed", "noToolCalls", "followingTrouble", "followingStopped"]) {
      expect(typeof at(en, `mcpViews.deckViewer.${key}`), key).toBe("string")
      expect(typeof at(ja, `mcpViews.deckViewer.${key}`), key).toBe("string")
    }
  })
})
