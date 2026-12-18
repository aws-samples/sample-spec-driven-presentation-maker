// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A fake `local_cli` process for the Local asset route tests: `spawn` returns a child that
 * reads the JSON request from stdin and answers with what `engine.handler` returns, or exits 1
 * when it returns `ENGINE_CRASH`. Every request is recorded in `engine.calls`.
 *
 *   const engine = vi.hoisted(() => ({ handler: (() => ({})) as EngineHandler, calls: [] as EngineRequest[] }))
 *   vi.mock("child_process", async () => {
 *     const { fakeSpawn } = await import("@/test/fakeAssetEngine")
 *     const spawn = fakeSpawn(engine)
 *     return { spawn, default: { spawn } }
 *   })
 */
import { EventEmitter } from "events"
import { vi } from "vitest"

export type EngineRequest = Record<string, unknown> & { op: string }
export type EngineHandler = (request: EngineRequest) => unknown
export const ENGINE_CRASH = Symbol("engine crash")

class FakeEngineChild extends EventEmitter {
  stdout = Object.assign(new EventEmitter(), { setEncoding: () => {} })
  stderr = Object.assign(new EventEmitter(), { setEncoding: () => {} })
  stdin: EventEmitter & { end: (data: string) => void }
  kill = vi.fn()

  constructor(engine: { handler: EngineHandler; calls: EngineRequest[] }) {
    super()
    this.stdin = Object.assign(new EventEmitter(), {
      end: (data: string) => {
        setImmediate(() => {
          const request = JSON.parse(data) as EngineRequest
          engine.calls.push(request)
          let answer: unknown
          try {
            answer = engine.handler(request)
          } catch {
            answer = ENGINE_CRASH
          }
          if (answer === ENGINE_CRASH) {
            this.stderr.emit("data", "Traceback: boom")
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

export function fakeSpawn(engine: { handler: EngineHandler; calls: EngineRequest[] }) {
  return vi.fn(() => new FakeEngineChild(engine))
}
