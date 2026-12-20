// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * One read through a port, made once per `key` when it is wanted, and again on `retry`. What it
 * gave is kept while the part lives (a list of styles is read once while the surface is open).
 * A failure is kept too: nothing reads again by itself until `retry`.
 */

import { useCallback, useEffect, useRef, useState } from "react"

export type Load<T> = { kind: "loading" } | { kind: "ready"; value: T } | { kind: "failed"; message: string }

export const reasonOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

export function useLoad<T>(read: (() => Promise<T>) | undefined, wanted: boolean, key = ""): { load: Load<T> | null; retry(): void } {
  const [state, setState] = useState<{ key: string; load: Load<T> } | null>(null)
  const [round, setRound] = useState(0)
  const started = useRef<string | null>(null)
  const readRef = useRef(read)
  useEffect(() => { readRef.current = read })
  const can = !!read
  const id = `${key}\n${round}`

  useEffect(() => {
    const run = readRef.current
    if (!can || !run || !wanted || started.current === id) return
    started.current = id
    setState({ key, load: { kind: "loading" } })
    run().then(
      (value) => { if (started.current === id) setState({ key, load: { kind: "ready", value } }) },
      (error: unknown) => { if (started.current === id) setState({ key, load: { kind: "failed", message: reasonOf(error) } }) },
    )
  }, [can, wanted, id, key])

  const retry = useCallback(() => setRound((n) => n + 1), [])
  return { load: state && state.key === key ? state.load : null, retry }
}
