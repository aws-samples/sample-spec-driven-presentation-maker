// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Web UI's `storage` port for the deck surface: the browser's localStorage. It never
 * throws — a read that fails (private mode, no window) answers null, a write that fails
 * (quota) does nothing — so the surface keeps working with what it holds in memory.
 */

import type { SurfaceStorage } from "@/deck-surface"

function store(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage
  } catch {
    return null
  }
}

export const surfaceStorage: SurfaceStorage = {
  get(key) {
    try { return store()?.getItem(key) ?? null } catch { return null }
  },
  set(key, value) {
    try {
      if (value === null) store()?.removeItem(key)
      else store()?.setItem(key, value)
    } catch {
      /* quota exceeded or storage unavailable: the surface keeps it in memory */
    }
  },
}
