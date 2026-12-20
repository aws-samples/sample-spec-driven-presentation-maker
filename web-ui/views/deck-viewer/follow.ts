// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Following the deck while the agent writes it: the first reading, then reading again by
 * itself, with today's view's rules (deck-viewer.html, "following"). It reads every FIRST ms
 * after a change and less and less often without one, up to SLOWEST; after QUIET with no
 * change it reads every RESTING ms, so a slide made again half an hour later still shows up.
 * It does not read while the view cannot be seen or while it is held (a mark being dragged);
 * the reader coming back reads at once and starts over from FIRST. A reading that fails is
 * `stale` until STRIKES of them in a row, which end the following (`stopped`); `reload`
 * starts it again. Whether a reading changed anything is the caller's rule (`changed`).
 */

export const FIRST = 3000
export const SLOWEST = 15000
export const QUIET = 600000
export const RESTING = 60000
export const STRIKES = 3

export interface Clock {
  now(): number
  setTimeout(fn: () => void, ms: number): unknown
  clearTimeout(handle: unknown): void
}

/** `failed`: the first reading failed (nothing is shown yet). `stale` / `stopped`: a later one. */
export type FollowProblem = { kind: "failed" | "stale" | "stopped"; error: unknown }

export interface FollowOptions<T> {
  read(): Promise<T>
  changed(a: T, b: T): boolean
  clock: Clock
  /** The first reading, and every later one that `changed`. */
  onRead(value: T): void
  /** A failure, or null when a reading succeeded after one. */
  onProblem(problem: FollowProblem | null): void
}

export interface Follow {
  /** The first reading; once. */
  start(): void
  /** Read now and follow again, also after `stopped` or a failed first reading. */
  reload(): void
  /** The reader is back: read now and start over from FIRST (not once stopped). */
  comeBack(): void
  setSeen(seen: boolean): void
  setHeld(held: boolean): void
  stop(): void
}

export function createFollow<T>({ read, changed, clock, onRead, onProblem }: FollowOptions<T>): Follow {
  let started = false
  let last: { value: T } | null = null
  let following = false
  let wait = FIRST
  let lastChange = 0
  let strikes = 0
  let seen = true
  let held = false
  let timer: unknown = null
  let reads = 0
  let problem = false

  function clear() {
    if (timer !== null) clock.clearTimeout(timer)
    timer = null
  }

  function schedule() {
    clear()
    if (following && seen) timer = clock.setTimeout(tick, wait)
  }

  function tick() {
    timer = null
    if (!following || !seen) return
    // Held: the reading waits for the next turn, at the same pace.
    if (held) { schedule(); return }
    readNow()
  }

  function readNow() {
    clear()
    const mine = ++reads
    read().then((value) => {
      if (mine !== reads) return // a reload was asked for meanwhile: it carries on from there
      strikes = 0
      if (problem) { problem = false; onProblem(null) }
      const before = last
      last = { value }
      following = true
      if (!before || changed(before.value, value)) {
        wait = FIRST
        lastChange = clock.now()
        onRead(value)
      } else if (clock.now() - lastChange > QUIET) {
        wait = RESTING
      } else {
        wait = Math.min(SLOWEST, Math.round(wait * 1.5))
      }
      schedule()
    }, (error: unknown) => {
      if (mine !== reads) return
      problem = true
      if (!last) { following = false; onProblem({ kind: "failed", error }); return }
      strikes += 1
      if (strikes < STRIKES) { onProblem({ kind: "stale", error }); schedule(); return }
      following = false
      onProblem({ kind: "stopped", error })
    })
  }

  function restart() {
    wait = FIRST
    strikes = 0
    lastChange = clock.now()
  }

  function comeBack() {
    if (!following || !seen) return
    restart()
    // Held: the reading waits for its turn rather than landing under the reader's hand.
    if (held) schedule()
    else readNow()
  }

  return {
    start() {
      if (started) return
      started = true
      restart()
      readNow()
    },
    reload() {
      if (!started) return
      restart()
      if (last) following = true
      readNow()
    },
    comeBack,
    setSeen(now) {
      const was = seen
      seen = now
      if (!now) clear()
      else if (!was) comeBack()
    },
    setHeld(now) { held = now },
    stop() {
      following = false
      reads += 1
      clear()
    },
  }
}
