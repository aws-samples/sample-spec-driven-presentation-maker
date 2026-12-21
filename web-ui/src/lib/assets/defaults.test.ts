// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Initial values of the import dialog's files and the helpers they use. */
import { describe, expect, it } from "vitest"

import { testRules } from "@/test/assetRules"
import type { CollectedFile } from "./collectFiles"
import {
  defaultAliases,
  defaultDescription,
  defaultTags,
  draftImportRows,
  parseManifest,
  proposeSource,
  uniqueName,
  type ParsedManifest,
} from "./defaults"

const rules = testRules()
const nameRe = new RegExp(rules.assetNamePattern)

function collected(fileName: string, top: string | null = null, folders: string[] = []): CollectedFile {
  const dot = fileName.lastIndexOf(".")
  return { file: new Blob(["x"]), fileName, ext: fileName.slice(dot).toLowerCase(), top, folders }
}

describe("defaultTags / defaultDescription", () => {
  it("cuts tags, dedupes them case-insensitively and keeps the first maxTags", () => {
    const long = "t".repeat(60)
    const tags = defaultTags(["Brand", "brand", "  ", long, ...Array.from({ length: 30 }, (_, i) => `tag${i}`)], rules)
    expect(tags[0]).toBe("Brand")
    expect(tags[1]).toBe("t".repeat(40))
    expect(tags).toHaveLength(20)
    expect(new Set(tags.map((t) => t.toLowerCase())).size).toBe(tags.length)
  })

  it("cuts the description to maxDescriptionLength", () => {
    expect(defaultDescription("d".repeat(700), rules)).toHaveLength(500)
    expect(defaultDescription(42, rules)).toBe("")
  })
})

describe("defaultAliases", () => {
  it("drops long and duplicate values, strips control characters and keeps 50 together with the name field", () => {
    const many = Array.from({ length: 51 }, (_, i) => `alias ${i}`)
    const aliases = defaultAliases(["LOGO", "a".repeat(201), "  Brand\u0007 mark ", "brand mark", 7, ...many], "Logo", rules)
    expect(aliases[0]).toBe("Brand mark")
    expect(aliases).not.toContain("LOGO")
    expect(aliases).not.toContain("a".repeat(201))
    expect(aliases).not.toContain("brand mark")
    expect(aliases).toHaveLength(49)
    expect(aliases[48]).toBe("alias 47")
  })

  it("keeps a value of exactly maxAliasLength", () => {
    expect(defaultAliases(["a".repeat(200)], "Logo", rules)).toEqual(["a".repeat(200)])
  })
})

describe("uniqueName", () => {
  it("adds -2, -3 against taken names", () => {
    expect(uniqueName("logo", new Set(["logo", "logo-2"]))).toBe("logo-3")
    expect(uniqueName("logo", new Set())).toBe("logo")
  })

  it("keeps a suffixed name within 64 characters", () => {
    const name = "n".repeat(64)
    const unique = uniqueName(name, new Set([name]))
    expect(unique).toHaveLength(64)
    expect(unique.endsWith("-2")).toBe(true)
    expect(nameRe.test(unique)).toBe(true)
  })

})

describe("parseManifest", () => {
  it.each([
    ["the list form", [{ name: "Logo", file: "logo.svg", tags: ["a"] }]],
    ["the icons form", { icons: [{ name: "Logo", file: "logo.svg", tags: ["a"] }] }],
    ["the assets form", { source: "brand", assets: [{ name: "Logo", file: "./logo.svg", tags: ["a"] }] }],
  ])("reads %s", (_label, data) => {
    const parsed = parseManifest(data)!
    expect(parsed.byFile.get("logo.svg")).toEqual({ name: "Logo", tags: ["a"], description: undefined })
  })

  it("is null for something else", () => {
    expect(parseManifest({ foo: 1 })).toBeNull()
    expect(parseManifest("x")).toBeNull()
  })

  it("reads v2: the key, the aliases (the first one for the name field), kind (item, else the top-level default) and background", () => {
    const parsed = parseManifest({
      format: "sdpm-assets/2",
      source: "brand",
      kind: "icon",
      assets: {
        "main-logo": { file: "./logos/main.svg", aliases: ["Main Logo", 3, "Logo"], tags: ["a"], kind: "logo", background: "dark" },
        mark: { file: "mark.svg", name: "Mark" },
        broken: "not an object",
      },
    })!
    expect(parsed.source).toBe("brand")
    expect(parsed.byFile.get("logos/main.svg")).toEqual({
      key: "main-logo", name: "Main Logo", extraAliases: ["Logo"], tags: ["a"], description: undefined, kind: "logo", background: "dark",
    })
    // v2 `name` is not read.
    expect(parsed.byFile.get("mark.svg")).toMatchObject({ key: "mark", name: undefined, extraAliases: [], kind: "icon", background: undefined })
    expect(parsed.byFile.size).toBe(2)
  })

  it("does not read an object assets without the v2 format", () => {
    expect(parseManifest({ assets: { logo: { file: "logo.svg" } } })).toBeNull()
    expect(parseManifest({ format: "sdpm-assets/3", assets: { logo: { file: "logo.svg" } } })).toBeNull()
  })
})

describe("draftImportRows", () => {
  it("keeps the file name as the display name and adds no folder or stem tags", () => {
    const [row] = draftImportRows([collected("ロゴ最終版.png", "プレゼン素材", ["sub"])], new Map(), rules)
    expect(row).toMatchObject({ displayName: "ロゴ最終版", stem: "ロゴ最終版", top: "プレゼン素材", folders: ["sub"], ownTags: [] })
    expect(row).not.toHaveProperty("fixedKey")
    expect(row).not.toHaveProperty("source")
  })

  it("takes a manifest's name, other aliases, key, tags, description, kind and background", () => {
    const manifest: ParsedManifest = {
      byFile: new Map([["logo.svg", {
        key: "logo-mark", name: "Logo mark", extraAliases: ["logo MARK", "Brand"], tags: ["brand"], description: "d", kind: "logo", background: "dark",
      }]]),
    }
    const [row] = draftImportRows([collected("logo.svg", "kit")], new Map([["kit", manifest]]), rules)
    expect(row).toMatchObject({
      displayName: "Logo mark", extraAliases: ["Brand"], fixedKey: "logo-mark", ownTags: ["brand"], description: "d", kind: "logo", background: "dark",
    })
    const v1: ParsedManifest = { byFile: new Map([["mark.svg", { tags: [] }]]) }
    expect(draftImportRows([collected("mark.svg", "kit")], new Map([["kit", v1]]), rules)[0].fixedKey).toBe("mark")
  })

  it("cuts the name field to maxAliasLength and has no extra aliases without a manifest", () => {
    const [row] = draftImportRows([collected(`${"x".repeat(250)}.png`)], new Map(), rules)
    expect(row.displayName).toHaveLength(200)
    expect(row.extraAliases).toEqual([])
    const [short] = draftImportRows([collected(`${"x".repeat(250)}.png`)], new Map(), testRules({ maxAliasLength: 120 }))
    expect(short.displayName).toHaveLength(120)
  })
})

describe("proposeSource", () => {
  it("proposes a folder name only when it already follows the rule and is free", () => {
    expect(proposeSource("acme-icons", undefined, rules, [])).toBe("acme-icons")
    expect(proposeSource("プレゼン素材", undefined, rules, [])).toBe("")
    expect(proposeSource("Acme Icons", undefined, rules, [])).toBe("")
    expect(proposeSource("aws", undefined, rules, [])).toBe("")
    expect(proposeSource("acme-icons", undefined, rules, ["acme-icons"])).toBe("")
    expect(proposeSource("プレゼン素材", "corp-kit", rules, [])).toBe("corp-kit")
  })
})
