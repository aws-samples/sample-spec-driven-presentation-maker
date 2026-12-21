// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A fake `sdpm.library_cli` process for the Local style, template and organisation-pack route
 * tests: `spawn` returns a child that reads the JSON request from stdin and answers with what
 * `library.handler` returns, or exits 1 with a traceback on stderr when it returns
 * `LIBRARY_CRASH` (or throws). Every library request is recorded in `library.calls`.
 * A process of any other module (the style icon inliner) exits 1, so the stored HTML is shown.
 *
 *   const library = vi.hoisted(() => ({ handler: (() => ({})) as LibraryHandler, calls: [] as LibraryRequest[] }))
 *   vi.mock("child_process", async () => {
 *     const { fakeLibrarySpawn } = await import("@/test/fakeLibraryEngine")
 *     const spawn = fakeLibrarySpawn(library)
 *     return { spawn, default: { spawn } }
 *   })
 */
import { EventEmitter } from "events"
import { vi } from "vitest"

export type LibraryRequest = Record<string, unknown> & { op: string }
export type LibraryHandler = (request: LibraryRequest) => unknown
export const LIBRARY_CRASH = Symbol("library crash")

interface FakeLibrary {
  handler: LibraryHandler
  calls: LibraryRequest[]
}

class FakeLibraryChild extends EventEmitter {
  stdout = Object.assign(new EventEmitter(), { setEncoding: () => {} })
  stderr = Object.assign(new EventEmitter(), { setEncoding: () => {} })
  stdin: EventEmitter & { end: (data: string) => void }
  kill = vi.fn()

  constructor(library: FakeLibrary, isLibrary: boolean) {
    super()
    this.stdin = Object.assign(new EventEmitter(), {
      end: (data: string) => {
        setImmediate(() => {
          if (!isLibrary) {
            this.emit("close", 1)
            return
          }
          const request = JSON.parse(data) as LibraryRequest
          library.calls.push(request)
          let answer: unknown
          try {
            answer = library.handler(request)
          } catch {
            answer = LIBRARY_CRASH
          }
          if (answer === LIBRARY_CRASH) {
            this.stderr.emit("data", "Traceback (most recent call last):\nboom\n")
            this.emit("close", 1)
            return
          }
          this.stdout.emit("data", JSON.stringify(answer))
          this.emit("close", 0)
        })
      },
    })
  }
}

export function fakeLibrarySpawn(library: FakeLibrary) {
  return vi.fn((_cmd: string, args: string[] = []) =>
    new FakeLibraryChild(library, args.some((a) => a.includes("from sdpm.library_cli import main"))))
}
