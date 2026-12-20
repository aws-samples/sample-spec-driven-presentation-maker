// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Where the surface keeps drafts and settings: the `storage` port when the outer part passes
 * one, a Map of its own when it does not (kept while the surface is drawn, no longer).
 *
 * The port promises not to throw. If it does, the surface says so once on the console and
 * keeps everything in memory from then on.
 */

import type { SurfaceStorage } from "@/deck-surface/ports"

/** A storage that lives as long as its holder. */
export function memoryStorage(): SurfaceStorage {
  const values = new Map<string, string>()
  return {
    get: (key) => values.get(key) ?? null,
    set: (key, value) => {
      if (value === null) values.delete(key)
      else values.set(key, value)
    },
  }
}

/** `storage` (memory when there is none) that falls back to memory the first time it throws. */
export function guardedStorage(storage: SurfaceStorage | undefined): SurfaceStorage {
  const memory = memoryStorage()
  let port = storage ?? null
  const failed = (error: unknown) => {
    console.error("The surface's storage port threw; keeping drafts and settings in memory.", error)
    port = null
  }
  return {
    get: (key) => {
      if (port) {
        // A port that has nothing (it may not keep what it is given) is backed by memory.
        try { return port.get(key) ?? memory.get(key) } catch (error) { failed(error) }
      }
      return memory.get(key)
    },
    set: (key, value) => {
      // Memory mirrors every write, so nothing written is lost when the port fails later.
      memory.set(key, value)
      if (port) {
        try { port.set(key, value) } catch (error) { failed(error) }
      }
    },
  }
}
