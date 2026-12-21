// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Collecting the files of one import: folders, inputs, ZIPs, skipped files and the cap. */
import { strToU8, zipSync } from "fflate"
import { describe, expect, it } from "vitest"

import { testRules } from "@/test/assetRules"
import { collectFiles, rawFilesFromDataTransfer, rawFilesFromInput, type RawFile } from "./collectFiles"

const rules = testRules({ maxAssetBytes: 64 })
const blob = (text = "<svg/>") => new Blob([text])
const raw = (path: string, text?: string): RawFile => ({ file: blob(text), path: path.split("/") })
const zipBlob = (files: Record<string, Uint8Array>) => new Blob([zipSync(files) as BlobPart])

describe("collectFiles", () => {
  it("keeps the top folder and the sub folders of each file", async () => {
    const result = await collectFiles([raw("Brand/logos/dark/Logo.SVG"), raw("single.png")], rules)
    expect(result.files.map(({ fileName, ext, top, folders }) => ({ fileName, ext, top, folders }))).toEqual([
      { fileName: "Logo.SVG", ext: ".svg", top: "Brand", folders: ["logos", "dark"] },
      { fileName: "single.png", ext: ".png", top: null, folders: [] },
    ])
  })

  it("lists files outside the accepted types and sizes as skipped with a reason", async () => {
    const result = await collectFiles([
      raw("kit/readme.txt"),
      raw("kit/empty.svg", ""),
      raw("kit/big.png", "x".repeat(65)),
      raw("kit/noext"),
      raw("kit/ok.jpeg"),
    ], rules)
    expect(result.files.map((f) => f.fileName)).toEqual(["ok.jpeg"])
    expect(result.skipped).toEqual([
      { path: "kit/readme.txt", reason: "unsupported_type" },
      { path: "kit/empty.svg", reason: "too_large" },
      { path: "kit/big.png", reason: "too_large" },
      { path: "kit/noext", reason: "unsupported_type" },
    ])
  })

  it("drops dot files and macOS resource forks silently", async () => {
    const result = await collectFiles([raw("kit/.DS_Store"), raw("kit/.hidden/a.svg"), raw("__MACOSX/kit/._a.svg")], rules)
    expect(result.files).toEqual([])
    expect(result.skipped).toEqual([])
  })

  it("reads a manifest.json directly under the top folder", async () => {
    const manifest = JSON.stringify({ icons: [{ name: "Logo", file: "logo.svg", tags: ["a"] }] })
    const result = await collectFiles([raw("kit/manifest.json", manifest), raw("kit/logo.svg")], testRules())
    expect(result.manifests.get("kit")?.byFile.get("logo.svg")?.tags).toEqual(["a"])
    expect(result.skipped).toEqual([])
  })

  it("stops at maxFilesPerImport, counting the tray, and reports the overflow", async () => {
    const capped = testRules({ maxFilesPerImport: 3 })
    const result = await collectFiles([raw("a.svg"), raw("b.svg"), raw("c.svg"), raw("d.svg")], capped, { already: 1 })
    expect(result.files.map((f) => f.fileName)).toEqual(["a.svg", "b.svg"])
    expect(result.overflow).toBe(2)
  })

  describe("ZIP", () => {
    it("uses the ZIP stem as the folder name", async () => {
      const zip = zipBlob({ "logo.svg": strToU8("<svg/>"), "icons/mark.png": strToU8("png") })
      const result = await collectFiles([{ file: zip, path: ["Brand Kit.zip"] }], rules)
      expect(result.files.map(({ fileName, top, folders }) => ({ fileName, top, folders }))).toEqual([
        { fileName: "logo.svg", top: "Brand Kit", folders: [] },
        { fileName: "mark.png", top: "Brand Kit", folders: ["icons"] },
      ])
      expect(await result.files[0].file.text()).toBe("<svg/>")
    })

    it("reports how many entries each ZIP expanded into", async () => {
      const zip = zipBlob({ "a.svg": strToU8("<svg/>"), "b.svg": strToU8("<svg/>"), "c.pdf": strToU8("x") })
      const seen: number[] = []
      await collectFiles([{ file: zip, path: ["kit.zip"] }], rules, { onZipExpanded: (n) => seen.push(n) })
      expect(seen).toEqual([2])
    })

    it("uses the single top folder inside the ZIP", async () => {
      const zip = zipBlob({ "Corp/a.svg": strToU8("<svg/>"), "Corp/sub/b.svg": strToU8("<svg/>") })
      const result = await collectFiles([{ file: zip, path: ["download.zip"] }], rules)
      expect(result.files.map(({ top, folders }) => ({ top, folders }))).toEqual([
        { top: "Corp", folders: [] },
        { top: "Corp", folders: ["sub"] },
      ])
    })

    it("excludes __MACOSX, dot files, nested ZIPs, oversized and unsupported entries", async () => {
      const zip = zipBlob({
        "kit/a.svg": strToU8("<svg/>"),
        "__MACOSX/kit/._a.svg": strToU8("fork"),
        "kit/.DS_Store": strToU8("ds"),
        "kit/inner.zip": zipSync({ "x.svg": strToU8("<svg/>") }),
        "kit/big.svg": strToU8("x".repeat(100)),
        "kit/notes.txt": strToU8("t"),
        "kit/empty.png": new Uint8Array(0),
      })
      const result = await collectFiles([{ file: zip, path: ["kit.zip"] }], rules)
      expect(result.files.map((f) => f.fileName)).toEqual(["a.svg"])
      expect(result.skipped).toEqual(expect.arrayContaining([
        { path: "kit.zip/kit/inner.zip", reason: "unsupported_type" },
        { path: "kit.zip/kit/big.svg", reason: "too_large" },
        { path: "kit.zip/kit/notes.txt", reason: "unsupported_type" },
        { path: "kit/empty.png", reason: "too_large" },
      ]))
      expect(result.skipped).toHaveLength(4)
    })

    it("reads a manifest.json inside the ZIP", async () => {
      const manifest = JSON.stringify([{ name: "A", file: "a.svg", tags: ["t"], description: "d" }])
      const zip = zipBlob({ "kit/manifest.json": strToU8(manifest), "kit/a.svg": strToU8("<svg/>") })
      const result = await collectFiles([{ file: zip, path: ["kit.zip"] }], testRules())
      expect(result.manifests.get("kit")?.byFile.get("a.svg")).toEqual({ name: "A", tags: ["t"], description: "d" })
    })

    it("skips a broken ZIP", async () => {
      const result = await collectFiles([{ file: blob("not a zip"), path: ["bad.zip"] }], rules)
      expect(result.files).toEqual([])
      expect(result.skipped).toEqual([{ path: "bad.zip", reason: "unsupported_type" }])
    })
  })
})

describe("rawFilesFromInput", () => {
  it("uses webkitRelativePath for folders", () => {
    const inFolder = new File(["<svg/>"], "a.svg")
    Object.defineProperty(inFolder, "webkitRelativePath", { value: "Brand/sub/a.svg" })
    const single = new File(["<svg/>"], "b.svg")
    expect(rawFilesFromInput([inFolder, single]).map((r) => r.path)).toEqual([["Brand", "sub", "a.svg"], ["b.svg"]])
  })
})

describe("rawFilesFromDataTransfer", () => {
  type Entry = { name: string; isFile: boolean; isDirectory: boolean; file?: (ok: (f: File) => void) => void; createReader?: () => unknown }
  const fileEntry = (name: string): Entry => ({
    name, isFile: true, isDirectory: false, file: (ok) => ok(new File(["<svg/>"], name)),
  })
  /** A directory whose reader hands out its children in batches of 2, like Chrome's 100 per call. */
  const dirEntry = (name: string, children: Entry[]): Entry => ({
    name, isFile: false, isDirectory: true,
    createReader: () => {
      let at = 0
      return {
        readEntries: (ok: (batch: Entry[]) => void) => {
          const batch = children.slice(at, at + 2)
          at += 2
          setTimeout(() => ok(batch), 0)
        },
      }
    },
  })

  it("walks dropped folders, calling readEntries until it is empty", async () => {
    const tree = dirEntry("Brand", [fileEntry("a.svg"), fileEntry("b.svg"), fileEntry("c.svg"), dirEntry("sub", [fileEntry("d.svg")])])
    const loose = new File(["x"], "pasted.png")
    const dt = {
      items: [
        { kind: "file", webkitGetAsEntry: () => tree, getAsFile: () => null },
        { kind: "file", webkitGetAsEntry: () => null, getAsFile: () => loose },
        { kind: "string", webkitGetAsEntry: () => null, getAsFile: () => null },
      ],
      files: [],
    } as unknown as DataTransfer
    const raws = await rawFilesFromDataTransfer(dt)
    expect(raws.map((r) => r.path.join("/"))).toEqual(["pasted.png", "Brand/a.svg", "Brand/b.svg", "Brand/c.svg", "Brand/sub/d.svg"])
  })
})
