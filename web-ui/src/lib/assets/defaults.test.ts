// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Initial names, sources, tags and descriptions of tray rows (design §8.3 "初期値"). */
import { describe, expect, it } from "vitest"

import { testRules } from "@/test/assetRules"
import type { CollectedFile } from "./collectFiles"
import {
  assignUniqueNames,
  defaultDescription,
  defaultTags,
  draftRows,
  parseManifest,
  slugifyName,
  slugifySource,
  sourceFromFolder,
  uniqueName,
  type ParsedManifest,
} from "./defaults"

const rules = testRules()
const nameRe = new RegExp(rules.assetNamePattern)
const sourceRe = new RegExp(rules.sourceNamePattern)

function collected(fileName: string, top: string | null = null, folders: string[] = []): CollectedFile {
  const dot = fileName.lastIndexOf(".")
  return { file: new Blob(["x"]), fileName, ext: fileName.slice(dot).toLowerCase(), top, folders }
}

describe("slugifyName", () => {
  it.each([
    ["Company Logo", "company-logo"],
    ["ＡＢＣ_logo", "abc_logo"],
    ["--Hello__World--", "hello__world"],
    ["a  b...c", "a-b-c"],
    ["ロゴ", ""],
  ])("%s → %s", (stem, slug) => {
    expect(slugifyName(stem)).toBe(slug)
  })

  it("does not end with '-' when the 65th character is cut after a '-'", () => {
    const stem = `${"a".repeat(63)} b`
    const slug = slugifyName(stem)
    expect(slug).toBe("a".repeat(63))
    expect(nameRe.test(slug)).toBe(true)
  })

  it("cuts to 64 characters", () => {
    expect(slugifyName("x".repeat(100))).toHaveLength(64)
  })
})

describe("slugifySource", () => {
  it("turns '_' into '-' as well", () => {
    expect(slugifySource("My_Brand Assets")).toBe("my-brand-assets")
  })

  it("does not end with '-' when the 33rd character is cut after a '-'", () => {
    const slug = slugifySource(`${"b".repeat(31)} c`)
    expect(slug).toBe("b".repeat(31))
    expect(sourceRe.test(slug)).toBe(true)
  })
})

describe("sourceFromFolder", () => {
  it.each([
    ["Brand", "brand"],
    ["AWS", ""],
    ["items", ""],
    ["日本語", ""],
  ])("%s → %j", (folder, source) => {
    expect(sourceFromFolder(folder, rules)).toBe(source)
  })

  it("leaves a Local external source name empty (it is in reservedSources)", () => {
    expect(sourceFromFolder("Team Icons", testRules({ reservedSources: ["team-icons"] }))).toBe("")
  })
})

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

describe("uniqueName / assignUniqueNames", () => {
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

  it("numbers names against the tray and the existing names, per source", () => {
    const rows = [
      { name: "logo", source: "a" },
      { name: "logo", source: "a" },
      { name: "logo", source: "b" },
    ]
    assignUniqueNames(rows, { a: ["logo"] })
    expect(rows.map((r) => r.name)).toEqual(["logo-2", "logo-3", "logo"])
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

  it("reads v2: the key, the display name, kind (item, else the top-level default) and background", () => {
    const parsed = parseManifest({
      format: "sdpm-assets/2",
      source: "brand",
      kind: "icon",
      assets: {
        "main-logo": { file: "./logos/main.svg", name: "Main Logo", tags: ["a"], kind: "logo", background: "dark" },
        mark: { file: "mark.svg" },
        broken: "not an object",
      },
    })!
    expect(parsed.source).toBe("brand")
    expect(parsed.byFile.get("logos/main.svg")).toEqual({
      key: "main-logo", name: "Main Logo", tags: ["a"], description: undefined, kind: "logo", background: "dark",
    })
    expect(parsed.byFile.get("mark.svg")).toMatchObject({ key: "mark", kind: "icon", background: undefined })
    expect(parsed.byFile.size).toBe(2)
  })

  it("does not read an object assets without the v2 format", () => {
    expect(parseManifest({ assets: { logo: { file: "logo.svg" } } })).toBeNull()
    expect(parseManifest({ format: "sdpm-assets/3", assets: { logo: { file: "logo.svg" } } })).toBeNull()
  })
})

describe("draftRows", () => {
  it("uses the top folder as source and the sub folders as tags", () => {
    const [row] = draftRows([collected("Company Logo.SVG", "Brand Kit", ["Logos", "Dark"])], new Map(), { rules })
    expect(row).toMatchObject({ name: "company-logo", source: "brand-kit", tags: ["Logos", "Dark"], ext: ".svg" })
    expect(row.staleRef).toBeUndefined()
  })

  it("gives single files the last used source, else my-assets", () => {
    expect(draftRows([collected("a.png")], new Map(), { rules, lastSource: "mine" })[0].source).toBe("mine")
    expect(draftRows([collected("a.png")], new Map(), { rules })[0].source).toBe("my-assets")
  })

  it("names a file without a usable stem asset-<n> and keeps the stem as the first tag", () => {
    const counter = { next: 1 }
    const rows = draftRows([collected("ロゴ.png", "brand", ["色"]), collected("図.png")], new Map(), { rules, counter })
    expect(rows[0]).toMatchObject({ name: "asset-1", tags: ["ロゴ", "色"] })
    expect(rows[1]).toMatchObject({ name: "asset-2", tags: ["図"] })
    expect(counter.next).toBe(3)
  })

  it("uses a manifest's tags, description, display name and source", () => {
    const manifest: ParsedManifest = parseManifest({
      source: "Corp Icons",
      icons: [
        { name: "Main Logo", file: "logos/Main_Logo.svg", tags: ["brand"], description: "d".repeat(600) },
        { name: "mark", file: "mark.svg", tags: [] },
      ],
    })!
    const rows = draftRows(
      [collected("Main_Logo.svg", "kit", ["logos"]), collected("mark.svg", "kit")],
      new Map([["kit", manifest]]),
      { rules },
    )
    expect(rows[0]).toMatchObject({ name: "main_logo", source: "corp-icons", tags: ["Main Logo", "logos", "brand"] })
    expect(rows[0].description).toHaveLength(500)
    // The stem is not a valid name, so assets:<source>/Main_Logo stops resolving.
    expect(rows[0].staleRef).toBe("Main_Logo")
    // Same stem and display name: no extra tag, no note.
    expect(rows[1]).toMatchObject({ name: "mark", tags: [] })
    expect(rows[1].staleRef).toBeUndefined()
  })

  it("starts from a v2 entry's reference key and keeps its kind and background when the rules list them", () => {
    const manifest = parseManifest({
      format: "sdpm-assets/2",
      assets: {
        "main-logo": { file: "Main Logo.svg", name: "Main Logo", kind: "logo", background: "light" },
        Arch_Lambda: { file: "lambda.svg", kind: "sticker", background: "grey" },
        mark: { file: "mark.svg", background: "both" },
      },
    })!
    const rows = draftRows(
      [collected("Main Logo.svg", "kit"), collected("lambda.svg", "kit"), collected("mark.svg", "kit")],
      new Map([["kit", manifest]]),
      { rules },
    )
    // The key (not the stem "Main Logo") is the name; it is valid, so nothing stops resolving.
    expect(rows[0]).toMatchObject({ name: "main-logo", kind: "logo", background: "light", tags: ["Main Logo"] })
    expect(rows[0].staleRef).toBeUndefined()
    // A key the slug changes: assets:kit/Arch_Lambda stops resolving. Unknown values start unset.
    expect(rows[1]).toMatchObject({ name: "arch_lambda", kind: "", background: "", staleRef: "Arch_Lambda" })
    expect(rows[2]).toMatchObject({ name: "mark", background: "both" })
  })

  it("starts kind and background unset without a manifest", () => {
    const [row] = draftRows([collected("dark-logo.svg", "kit")], new Map(), { rules })
    expect(row).toMatchObject({ name: "dark-logo", kind: "", background: "" })
  })

  it("never produces too many or too long default tags", () => {
    const folders = Array.from({ length: 25 }, (_, i) => `folder-${i}-${"x".repeat(50)}`)
    const [row] = draftRows([collected("a.svg", "kit", folders)], new Map(), { rules })
    expect(row.tags).toHaveLength(20)
    expect(row.tags.every((t) => t.length <= 40)).toBe(true)
  })
})
