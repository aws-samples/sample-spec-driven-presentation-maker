// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Saving tray rows: batches, states, resends, the names lookup and upload recovery (design §8.3). */
import { beforeEach, describe, expect, it, vi } from "vitest"

const service = vi.hoisted(() => ({ registerAssets: vi.fn(), registerAssetsLocal: vi.fn() }))
vi.mock("@/services/assetService", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/services/assetService")>()
  return { ...original, ...service }
})

import { AssetApiError, type AssetView, type RegisterResult, type UploadRequest, type UploadSlot } from "@/services/assetService"
import {
  CHUNK_ROWS,
  RESEND_DELAY_MS,
  chunkRows,
  contentTypeFor,
  defaultApi,
  saveRows,
  type QueueApi,
  type QueueRow,
} from "./importQueue"

let rowId = 0
function row(change: Partial<QueueRow> = {}, size = 10): QueueRow {
  rowId++
  const name = change.name ?? `asset-${rowId}`
  return {
    id: `r${rowId}`,
    file: new File(["x".repeat(size)], "x.svg", { type: "text/plain" }),
    ext: ".svg",
    name,
    displayName: name,
    extraAliases: [],
    source: "my-co",
    tags: [],
    description: "",
    kind: "",
    background: "",
    state: "queued",
    ...change,
  }
}

const asset = (key: string) => ({ key, label: key, source: "my-co" }) as AssetView
const ok = (rows: QueueRow[]): RegisterResult[] => rows.map((r, index) => ({ index, status: "available", asset: asset(r.name) }))

/** A fake Cloud API: upload-url hands out sequential ids; register answers through `answer`. */
function cloudApi(answer: (source: string, rows: QueueRow[], call: number) => Promise<RegisterResult[]> | RegisterResult[] = (_s, rows) => ok(rows)) {
  let next = 0
  let calls = 0
  const log: string[] = []
  /** The uploadIds of each register call, taken when it was made (rows change in place). */
  const sent: (string | undefined)[][] = []
  const api = {
    requestUploadUrls: vi.fn(async (files: UploadRequest[]): Promise<UploadSlot[]> => {
      log.push(`presign:${files.length}`)
      return files.map((f) => ({
        uploadId: (++next).toString(16).padStart(32, "0"),
        ext: f.ext.toLowerCase(),
        presignedUrl: `https://s3/${next}`,
        requiredHeaders: { "Content-Type": f.contentType },
      }))
    }),
    putToS3: vi.fn(async () => {}),
    register: vi.fn(async (source: string, rows: QueueRow[]) => {
      log.push(`register:${rows.length}`)
      sent.push(rows.map((r) => r.uploadId))
      return answer(source, rows, ++calls)
    }),
    assetNames: vi.fn(async () => [] as string[]),
  } satisfies QueueApi
  return { api, log, sent }
}

const noSleep = vi.fn(async () => {})

describe("contentTypeFor", () => {
  it("comes from the extension", () => {
    expect(contentTypeFor(".SVG")).toBe("image/svg+xml")
    expect(contentTypeFor(".jpeg")).toBe("image/jpeg")
    expect(contentTypeFor(".jpg")).toBe("image/jpeg")
    expect(contentTypeFor(".png")).toBe("image/png")
  })
})

describe("defaultApi", () => {
  beforeEach(() => {
    service.registerAssets.mockReset().mockResolvedValue([])
    service.registerAssetsLocal.mockReset().mockResolvedValue([])
  })

  const rows = () => [
    row({ uploadId: "a".repeat(32), kind: "logo", background: "dark" }),
    row({ uploadId: "b".repeat(32) }),
  ]

  it("sends the key, and the name field as the first alias only when it differs from the key", async () => {
    await defaultApi("cloud", "tok").register("my-co", [
      row({ uploadId: "a".repeat(32), name: "asset-1", displayName: "ロゴ最終版" }),
      row({ uploadId: "b".repeat(32), name: "logo", displayName: "logo" }),
      row({ uploadId: "c".repeat(32) }),
    ])
    const [, , items] = service.registerAssets.mock.calls[0]
    expect(items[0]).toMatchObject({ key: "asset-1", aliases: ["ロゴ最終版"] })
    expect(items[1]).toMatchObject({ key: "logo" })
    expect(items[1]).not.toHaveProperty("aliases")
    expect(items[2]).not.toHaveProperty("aliases")
    for (const item of items) {
      expect(item).not.toHaveProperty("name")
      expect(item).not.toHaveProperty("displayName")
    }
  })

  it("keeps a name field equal to the key first when extraAliases follow, and drops later aliases equal to the key", async () => {
    await defaultApi("cloud", "tok").register("my-co", [
      row({ uploadId: "a".repeat(32), name: "logo", displayName: "logo", extraAliases: ["Brand mark", "logo", "Mark"] }),
      row({ uploadId: "b".repeat(32), name: "logo-2", displayName: "Logo", extraAliases: ["logo-2"] }),
      row({ uploadId: "c".repeat(32), name: "mark", displayName: "", extraAliases: ["mark"] }),
    ])
    const [, , items] = service.registerAssets.mock.calls[0]
    expect(items[0].aliases).toEqual(["logo", "Brand mark", "Mark"])
    expect(items[1].aliases).toEqual(["Logo"])
    expect(items[2]).not.toHaveProperty("aliases")
  })

  it("Cloud: sends kind and background only when they are set", async () => {
    await defaultApi("cloud", "tok").register("my-co", rows())
    const [, source, items] = service.registerAssets.mock.calls[0]
    expect(source).toBe("my-co")
    expect(items[0]).toMatchObject({ kind: "logo", background: "dark" })
    expect(items[1]).not.toHaveProperty("kind")
    expect(items[1]).not.toHaveProperty("background")
  })

  it("Local: puts kind and background into the item meta only when they are set", async () => {
    const sent = rows()
    await defaultApi("local", "tok").register("my-co", sent)
    const [, items] = service.registerAssetsLocal.mock.calls[0]
    expect(items[0]).toMatchObject({ key: sent[0].name, kind: "logo", background: "dark" })
    expect(items[0].file).toBeInstanceOf(Blob)
    expect(items[1]).not.toHaveProperty("kind")
    expect(items[1]).not.toHaveProperty("background")
  })
})

describe("chunkRows", () => {
  it("groups by source and cuts at 20 rows and at the byte limit", () => {
    const rows = [
      ...Array.from({ length: 25 }, () => row({ source: "a" }, 1)),
      row({ source: "b" }, 60), row({ source: "b" }, 60), row({ source: "b" }, 60),
    ]
    const chunks = chunkRows(rows, 100)
    expect(chunks.map((c) => [c[0].source, c.length])).toEqual([["a", CHUNK_ROWS], ["a", 5], ["b", 1], ["b", 1], ["b", 1]])
  })
})

describe("saveRows (Cloud)", () => {
  it("goes queued → uploading → checking → available, with contentType from the extension", async () => {
    const { api } = cloudApi()
    const rows = [row({ ext: ".png" })]
    const states: string[] = []
    const summary = await saveRows(rows, { mode: "cloud", api, sleep: noSleep, onUpdate: (r) => states.push(r.state) })
    expect(summary).toEqual({ ok: 1, ng: 0 })
    expect([...new Set(states)]).toEqual(["queued", "uploading", "checking", "available"])
    expect(api.requestUploadUrls).toHaveBeenCalledWith([{ ext: ".png", size: 10, contentType: "image/png" }])
    expect(rows[0].asset?.key).toBe(rows[0].name)
  })

  it("sends the uploadId and ext the upload-url answered", async () => {
    const { api } = cloudApi()
    api.requestUploadUrls.mockImplementationOnce(async () => [
      { uploadId: "f".repeat(32), ext: ".jpg", presignedUrl: "https://s3/x", requiredHeaders: { "If-None-Match": "*" } },
    ])
    const rows = [row({ ext: ".JPG" })]
    await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(api.putToS3).toHaveBeenCalledWith("https://s3/x", rows[0].file, { "If-None-Match": "*" })
    const sent = api.register.mock.calls[0][1][0]
    expect([sent.uploadId, sent.ext]).toEqual(["f".repeat(32), ".jpg"])
  })

  it("presigns 50 rows at a time and registers them before the next presign", async () => {
    const { api, log } = cloudApi()
    const rows = Array.from({ length: 120 }, () => row())
    const summary = await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(summary).toEqual({ ok: 120, ng: 0 })
    expect(log.filter((l) => l.startsWith("presign"))).toEqual(["presign:50", "presign:50", "presign:20"])
    // Each presign is followed by that batch's registrations (20 + 20 + 10, then 20 + 20 + 10, then 20).
    expect(log).toEqual([
      "presign:50", "register:20", "register:20", "register:10",
      "presign:50", "register:20", "register:20", "register:10",
      "presign:20", "register:20",
    ])
  })

  it("rejects a row whose PUT fails as upload_failed and the batch on 429 as quota_exceeded", async () => {
    const { api } = cloudApi()
    api.putToS3.mockRejectedValueOnce(new AssetApiError(403, "upload_failed"))
    const rows = [row(), row()]
    await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(rows.map((r) => [r.state, r.code])).toEqual([["rejected", "upload_failed"], ["available", undefined]])

    const quota = cloudApi()
    quota.api.requestUploadUrls.mockRejectedValueOnce(new AssetApiError(429, "quota_exceeded"))
    const more = [row(), row()]
    await saveRows(more, { mode: "cloud", api: quota.api, sleep: noSleep })
    expect(more.map((r) => r.code)).toEqual(["quota_exceeded", "quota_exceeded"])
    expect(quota.api.register).not.toHaveBeenCalled()
  })

  it("maps per-file upload-url errors to the row", async () => {
    const { api } = cloudApi()
    api.requestUploadUrls.mockImplementationOnce(async () => [{ error: "too_large" }])
    const rows = [row()]
    await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect([rows[0].state, rows[0].code]).toEqual(["rejected", "too_large"])
  })

  it("resends the same batch with the same uploadIds once after 5 s on a 504", async () => {
    const sleep = vi.fn(async () => {})
    const { api, sent } = cloudApi((_s, rows, call) => {
      if (call === 1) throw new AssetApiError(504, null)
      return ok(rows)
    })
    const rows = [row(), row()]
    const summary = await saveRows(rows, { mode: "cloud", api, sleep })
    expect(summary).toEqual({ ok: 2, ng: 0 })
    expect(sleep).toHaveBeenCalledWith(RESEND_DELAY_MS)
    expect(sent).toHaveLength(2)
    expect(sent[1]).toEqual(sent[0])
    expect(api.requestUploadUrls).toHaveBeenCalledTimes(1)
    expect(api.assetNames).not.toHaveBeenCalled()
  })

  it("after a second whole-request failure, marks rows by the names lookup", async () => {
    const { api } = cloudApi(() => { throw new AssetApiError(0, null, "network") })
    api.assetNames.mockResolvedValueOnce(["saved"])
    const rows = [row({ name: "saved" }), row({ name: "lost" })]
    const summary = await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(api.register).toHaveBeenCalledTimes(2)
    expect(api.assetNames).toHaveBeenCalledWith("my-co")
    expect(rows.map((r) => [r.state, r.code])).toEqual([["available", undefined], ["rejected", "storage_error"]])
    expect(rows[0].asset).toBeUndefined()
    expect(summary).toEqual({ ok: 1, ng: 1 })
  })

  it("rejects every row as storage_error when the names lookup fails too", async () => {
    const { api } = cloudApi(() => { throw new TypeError("Failed to fetch") })
    api.assetNames.mockRejectedValueOnce(new AssetApiError(500, "storage_error"))
    const rows = [row(), row()]
    await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(rows.map((r) => r.code)).toEqual(["storage_error", "storage_error"])
  })

  it("does not resend a 4xx batch refusal", async () => {
    const { api } = cloudApi(() => { throw new AssetApiError(400, "source_reserved") })
    const rows = [row()]
    await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(api.register).toHaveBeenCalledTimes(1)
    expect(rows[0].code).toBe("source_reserved")
  })

  it("re-presigns and uploads once on upload_missing, then leaves a second one to the user", async () => {
    const { api, sent } = cloudApi((_s, rows) => rows.map((_r, index) => ({ index, status: "rejected", code: "upload_missing" })))
    const rows = [row()]
    await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(api.requestUploadUrls).toHaveBeenCalledTimes(2)
    expect(sent).toHaveLength(2)
    expect(sent[1][0]).not.toBe(sent[0][0])
    expect(rows[0].uploadId).toBe(sent[1][0])
    expect([rows[0].state, rows[0].code]).toEqual(["rejected", "upload_missing"])
  })

  it("recovers upload_missing on the retry after a recovery", async () => {
    const { api } = cloudApi((_s, rows, call) => call === 1
      ? rows.map((_r, index) => ({ index, status: "rejected" as const, code: "upload_missing" }))
      : ok(rows))
    const rows = [row()]
    expect(await saveRows(rows, { mode: "cloud", api, sleep: noSleep })).toEqual({ ok: 1, ng: 0 })
  })

  it("does not get stuck after two per-item storage_errors (the budget is per save)", async () => {
    // The server removes the staging object after every per-item answer, so each manual retry
    // presigns and uploads again instead of sending a dead uploadId.
    const answers: RegisterResult["status"][] = ["rejected", "rejected", "available"]
    const { api, sent } = cloudApi((_s, rows, call) => rows.map((r, index) => answers[call - 1] === "available"
      ? { index, status: "available" as const, asset: asset(r.name) }
      : { index, status: "rejected" as const, code: "storage_error" }))
    const rows = [row()]
    for (let attempt = 0; attempt < 3; attempt++) {
      await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    }
    expect(rows[0].state).toBe("available")
    expect(api.requestUploadUrls).toHaveBeenCalledTimes(3)
    // One register per save: no upload_missing round trip, a fresh uploadId each time.
    expect(sent).toHaveLength(3)
    expect(new Set(sent.map((ids) => ids[0])).size).toBe(3)
  })

  it("reuses the uploadId on a manual retry after a whole-request failure", async () => {
    let fail = true
    const { api, sent } = cloudApi((_s, rows) => {
      if (fail) throw new AssetApiError(502, null)
      return ok(rows)
    })
    const rows = [row()]
    await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(rows[0].code).toBe("storage_error")
    const kept = rows[0].uploadId
    fail = false
    await saveRows(rows, { mode: "cloud", api, sleep: noSleep })
    expect(rows[0].state).toBe("available")
    expect(rows[0].uploadId).toBe(kept)
    expect(sent.map((ids) => ids[0])).toEqual([kept, kept, kept])
    expect(api.requestUploadUrls).toHaveBeenCalledTimes(1)
  })

  it("leaves available rows alone", async () => {
    const { api } = cloudApi()
    const done = row({ state: "available" })
    expect(await saveRows([done], { mode: "cloud", api, sleep: noSleep })).toEqual({ ok: 0, ng: 0 })
    expect(api.requestUploadUrls).not.toHaveBeenCalled()
  })
})

describe("saveRows (Local)", () => {
  function localApi(answer: (rows: QueueRow[], call: number) => RegisterResult[] = (rows) => ok(rows)) {
    let calls = 0
    const sent: (string | undefined)[][] = []
    let running = 0
    let maxRunning = 0
    const api = {
      requestUploadUrls: vi.fn(async () => { throw new Error("not in Local") }),
      putToS3: vi.fn(async () => { throw new Error("not in Local") }),
      register: vi.fn(async (_source: string, rows: QueueRow[]) => {
        sent.push(rows.map((r) => r.uploadId))
        running++
        maxRunning = Math.max(maxRunning, running)
        await new Promise((resolve) => setTimeout(resolve, 0))
        running--
        return answer(rows, ++calls)
      }),
      assetNames: vi.fn(async () => [] as string[]),
    } satisfies QueueApi
    return { api, sent, maxRunning: () => maxRunning }
  }

  it("sends one chunk at a time, at most 20 rows and 8 MiB, without presigning", async () => {
    const { api, maxRunning } = localApi()
    const rows = [
      ...Array.from({ length: 25 }, () => row({ uploadId: crypto.randomUUID().replace(/-/g, "") })),
      row({ source: "other", uploadId: "e".repeat(32) }, 5 * 1024 * 1024),
      row({ source: "other", uploadId: "d".repeat(32) }, 5 * 1024 * 1024),
    ]
    expect(await saveRows(rows, { mode: "local", api, sleep: noSleep })).toEqual({ ok: 27, ng: 0 })
    expect(api.register.mock.calls.map((c) => c[1].length)).toEqual([20, 5, 1, 1])
    expect(maxRunning()).toBe(1)
    expect(api.requestUploadUrls).not.toHaveBeenCalled()
  })

  it("keeps the row's uploadId across the resend and later saves", async () => {
    const { api, sent } = localApi((rows, call) => {
      if (call <= 2) throw new AssetApiError(500, "storage_error")
      return ok(rows)
    })
    const rows = [row()]
    await saveRows(rows, { mode: "local", api, sleep: noSleep })
    const made = rows[0].uploadId
    expect(made).toMatch(/^[0-9a-f]{32}$/)
    await saveRows(rows, { mode: "local", api, sleep: noSleep })
    expect(sent.map((ids) => ids[0])).toEqual([made, made, made])
    expect(rows[0].state).toBe("available")
  })

  it("maps per-item results in input order", async () => {
    const { api } = localApi((rows) => rows.map((r, index) => index === 1
      ? { index, status: "rejected" as const, code: "svg_active_content" }
      : { index, status: "available" as const, asset: asset(r.name) }))
    const rows = [row({ uploadId: "a".repeat(32) }), row({ uploadId: "b".repeat(32) })]
    await saveRows(rows, { mode: "local", api, sleep: noSleep })
    expect(rows.map((r) => [r.state, r.code])).toEqual([["available", undefined], ["rejected", "svg_active_content"]])
  })
})
