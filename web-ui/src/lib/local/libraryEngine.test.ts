// @vitest-environment node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** The bridge to `sdpm.library_cli`: answers, refusals with reasons, failures and the 500. */
import { beforeEach, describe, expect, it, vi } from "vitest"

import { LIBRARY_CRASH, type LibraryHandler, type LibraryRequest } from "@/test/fakeLibraryEngine"

const library = vi.hoisted(() => ({ handler: (() => ({})) as LibraryHandler, calls: [] as LibraryRequest[] }))
const spawned = vi.hoisted(() => ({ args: [] as string[][] }))
vi.mock("child_process", async () => {
  const { fakeLibrarySpawn } = await import("@/test/fakeLibraryEngine")
  const fake = fakeLibrarySpawn(library)
  const spawn = (cmd: string, args: string[]) => { spawned.args.push(args); return fake(cmd, args) }
  return { spawn, default: { spawn } }
})
vi.mock("@/lib/local/sdpmPaths", () => ({ SDPM_ROOT: "/sdpm-root" }))

import { PythonOpError } from "./pythonOp"
import { LIBRARY_FAILURE_MESSAGE, libraryFailure, libraryTimeout, refuseReservedName, runLibrary } from "./libraryEngine"

beforeEach(() => {
  library.calls.length = 0
  library.handler = () => ({})
  spawned.args.length = 0
})

describe("runLibrary", () => {
  it("sends {op, ...args} to sdpm.library_cli and answers the value", async () => {
    library.handler = () => ({ kind: "org", path: "/p/a.html" })
    const result = await runLibrary("locate", { type: "style", name: "a" })
    expect(result).toEqual({ ok: true, value: { kind: "org", path: "/p/a.html" } })
    expect(library.calls).toEqual([{ op: "locate", type: "style", name: "a" }])
    const args = spawned.args[0]
    expect(args.slice(0, 4)).toEqual(["run", "--directory", expect.stringMatching(/servers[\\/]local$/), "python"])
    expect(args[5]).toContain("from sdpm.library_cli import main")
    expect(args[6]).toBe("/sdpm-root")
  })

  it("answers null as a value (locate finds nothing)", async () => {
    library.handler = () => null
    expect(await runLibrary("locate", { type: "style", name: "zz" })).toEqual({ ok: true, value: null })
  })

  it("returns a refusal with its reasons", async () => {
    library.handler = () => ({ error: { code: "pack_invalid", message: "2 problems", reasons: ["a", 3, "b"] } })
    expect(await runLibrary("org_install", { path: "/tmp/x.zip" })).toEqual({
      ok: false, error: { code: "pack_invalid", message: "2 problems", reasons: ["a", "b"] },
    })
    library.handler = () => ({ error: { code: "hide_refused" } })
    expect(await runLibrary("hide", {})).toEqual({ ok: false, error: { code: "hide_refused", message: "" } })
  })

  it("throws a PythonOpError with the exit code and stderr on a non-zero exit", async () => {
    library.handler = () => LIBRARY_CRASH
    const error = await runLibrary("styles").catch((e: unknown) => e)
    expect(error).toBeInstanceOf(PythonOpError)
    expect((error as PythonOpError).exitCode).toBe(1)
    expect((error as PythonOpError).stderr).toContain("Traceback")
  })

  it("gives templates 120 s, org_install 300 s and the rest 30 s", () => {
    expect(libraryTimeout("templates")).toBe(120_000)
    expect(libraryTimeout("org_install")).toBe(300_000)
    expect(libraryTimeout("styles")).toBe(30_000)
    expect(libraryTimeout("org_view")).toBe(30_000)
  })
})

describe("libraryFailure", () => {
  it("answers 500 and logs the op, exit code and the last 20 stderr lines", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {})
    const stderr = Array.from({ length: 30 }, (_, i) => `line ${i}`).join("\n")
    const res = libraryFailure("styles", new PythonOpError("exit 1", 1, stderr))
    expect(res.status).toBe(500)
    expect(await res.json()).toEqual({ error: LIBRARY_FAILURE_MESSAGE })
    const [format, op, exitCode, , tail] = log.mock.calls[0]
    expect(format).toContain("[library]")
    expect(op).toBe("styles")
    expect(exitCode).toBe(1)
    expect((tail as string).split("\n")).toEqual(Array.from({ length: 20 }, (_, i) => `line ${i + 10}`))
    log.mockRestore()
  })
})

describe("refuseReservedName", () => {
  it("refuses an organisation name in any case with 409 name_reserved", async () => {
    library.handler = () => ({ names: ["Corp-Style"] })
    const res = await refuseReservedName("style", "corp-style")
    expect(res?.status).toBe(409)
    expect(await res?.json()).toEqual({ error: "corp-style is used by your organisation", code: "name_reserved" })
    expect(library.calls).toEqual([{ op: "reserved", type: "style" }])
    expect(await refuseReservedName("style", "mine")).toBeNull()
  })

  it("answers 500 when the library fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    library.handler = () => LIBRARY_CRASH
    expect((await refuseReservedName("template", "x"))?.status).toBe(500)
  })
})
