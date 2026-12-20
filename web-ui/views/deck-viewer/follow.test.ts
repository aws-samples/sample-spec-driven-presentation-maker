// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { FIRST, QUIET, RESTING, SLOWEST, createFollow, type Clock, type FollowProblem } from "./follow"

function fakeClock() {
  let now = 0
  let id = 0
  const timers = new Map<number, { at: number; fn: () => void }>()
  const clock: Clock = {
    now: () => now,
    setTimeout: (fn, ms) => { timers.set(++id, { at: now + ms, fn }); return id },
    clearTimeout: (handle) => { timers.delete(handle as number) },
  }
  return {
    clock,
    /** The waits of the timers set now. */
    waits: () => [...timers.values()].map((t) => t.at - now),
    /** Moves the time on, running what falls due on the way. */
    advance(ms: number) {
      const end = now + ms
      for (;;) {
        const due = [...timers.entries()].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0]
        if (!due) break
        timers.delete(due[0])
        now = due[1].at
        due[1].fn()
      }
      now = end
    },
  }
}

const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0))

/** Readings answered by the test, one at a time: `answer(value)` or `fail(error)` the oldest. */
function readings() {
  const asked: { resolve(v: number): void; reject(e: unknown): void }[] = []
  return {
    read: () => new Promise<number>((resolve, reject) => { asked.push({ resolve, reject }) }),
    count: () => asked.length,
    async answer(value: number, index = asked.length - 1) { asked[index].resolve(value); await settle() },
    async fail(error: unknown = new Error("busy"), index = asked.length - 1) { asked[index].reject(error); await settle() },
  }
}

function setup() {
  const time = fakeClock()
  const r = readings()
  const read: number[] = []
  const problems: (FollowProblem | null)[] = []
  const follow = createFollow<number>({
    read: r.read,
    changed: (a, b) => a !== b,
    clock: time.clock,
    onRead: (v) => { read.push(v) },
    onProblem: (p) => { problems.push(p) },
  })
  return { time, r, read, problems, follow }
}

describe("following the deck", () => {
  it("reads once at the start, and again FIRST ms after", async () => {
    const { time, r, read, follow } = setup()
    follow.start()
    follow.start()
    expect(r.count()).toBe(1)
    await r.answer(1)
    expect(read).toEqual([1])
    expect(time.waits()).toEqual([FIRST])
    time.advance(FIRST)
    expect(r.count()).toBe(2)
  })

  it("reads less often while nothing changes, up to SLOWEST, and at FIRST again after a change", async () => {
    const { time, r, read, follow } = setup()
    follow.start()
    await r.answer(1)
    const waits: number[] = []
    for (let i = 0; i < 5; i++) {
      time.advance(time.waits()[0])
      await r.answer(1)
      waits.push(time.waits()[0])
    }
    expect(waits).toEqual([4500, 6750, 10125, SLOWEST, SLOWEST])
    expect(read).toEqual([1])
    time.advance(SLOWEST)
    await r.answer(2)
    expect(read).toEqual([1, 2])
    expect(time.waits()).toEqual([FIRST])
  })

  it("reads every RESTING ms after QUIET with no change", async () => {
    const { time, r, follow } = setup()
    follow.start()
    await r.answer(1)
    while (time.clock.now() <= QUIET) {
      time.advance(time.waits()[0])
      await r.answer(1)
    }
    expect(time.waits()).toEqual([RESTING])
  })

  it("is stale after a failed reading, clears it on the next success, and stops after three in a row", async () => {
    const { time, r, problems, follow } = setup()
    follow.start()
    await r.answer(1)
    time.advance(FIRST)
    await r.fail(new Error("busy"))
    expect(problems.at(-1)?.kind).toBe("stale")
    expect(time.waits()).toHaveLength(1)
    time.advance(time.waits()[0])
    await r.answer(1)
    expect(problems.at(-1)).toBeNull()
    for (let i = 0; i < 3; i++) {
      time.advance(time.waits()[0])
      await r.fail()
    }
    expect(problems.slice(-3).map((p) => p?.kind)).toEqual(["stale", "stale", "stopped"])
    expect(time.waits()).toEqual([])
    const before = r.count()
    follow.comeBack()
    expect(r.count()).toBe(before)
  })

  it("reload starts it again after it stopped", async () => {
    const { time, r, problems, read, follow } = setup()
    follow.start()
    await r.answer(1)
    for (let i = 0; i < 3; i++) {
      time.advance(time.waits()[0])
      await r.fail()
    }
    follow.reload()
    await r.answer(5)
    expect(problems.at(-1)).toBeNull()
    expect(read).toEqual([1, 5])
    expect(time.waits()).toEqual([FIRST])
  })

  it("a first reading that fails is said as failed, and reload reads again", async () => {
    const { time, r, problems, read, follow } = setup()
    const error = new Error("no such deck")
    follow.start()
    await r.fail(error)
    expect(problems).toEqual([{ kind: "failed", error }])
    expect(time.waits()).toEqual([])
    follow.reload()
    await r.answer(3)
    expect(read).toEqual([3])
    expect(problems.at(-1)).toBeNull()
  })

  it("reads nothing while not seen, and at once when seen again, starting over from FIRST", async () => {
    const { time, r, follow } = setup()
    follow.start()
    await r.answer(1)
    time.advance(FIRST)
    await r.answer(1)
    follow.setSeen(false)
    expect(time.waits()).toEqual([])
    time.advance(RESTING)
    expect(r.count()).toBe(2)
    follow.setSeen(true)
    expect(r.count()).toBe(3)
    await r.answer(1)
    expect(time.waits()).toEqual([4500])
  })

  it("reads nothing while held, and goes on at its pace once let go", async () => {
    const { time, r, follow } = setup()
    follow.start()
    await r.answer(1)
    follow.setHeld(true)
    time.advance(FIRST)
    expect(r.count()).toBe(1)
    expect(time.waits()).toEqual([FIRST])
    follow.comeBack()
    expect(r.count()).toBe(1)
    follow.setHeld(false)
    time.advance(FIRST)
    expect(r.count()).toBe(2)
  })

  it("comeBack reads at once and starts over from FIRST", async () => {
    const { time, r, follow } = setup()
    follow.start()
    await r.answer(1)
    time.advance(FIRST)
    await r.answer(1)
    expect(time.waits()).toEqual([4500])
    follow.comeBack()
    expect(r.count()).toBe(3)
    await r.answer(1)
    expect(time.waits()).toEqual([4500])
  })

  it("drops a reading that was under way when reload was asked for", async () => {
    const { time, r, read, follow } = setup()
    follow.start()
    await r.answer(1)
    time.advance(FIRST)
    follow.reload()
    expect(r.count()).toBe(3)
    await r.answer(9, 1)
    expect(read).toEqual([1])
    await r.answer(2, 2)
    expect(read).toEqual([1, 2])
  })

  it("stop ends it, and drops what is under way", async () => {
    const { time, r, read, follow } = setup()
    follow.start()
    await r.answer(1)
    time.advance(FIRST)
    follow.stop()
    await r.answer(2)
    expect(read).toEqual([1])
    expect(time.waits()).toEqual([])
  })
})
