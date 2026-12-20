// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A breach of each kind in `REACH` (eslint.config.mjs): what reaches outside a document beside
 * storage, fetch and the other windows. Both boundary tests, the surface's and the deck
 * viewer's, hand these to ESLint, as `[what, code, the rule that refuses it]`.
 */

export const REACH_CASES: [what: string, code: string, rule: string][] = [
  ["navigator.sendBeacon", `export const v = navigator.sendBeacon("https://example.com", "x")`, "no-restricted-properties"],
  ["EventSource", `export const v = new EventSource("https://example.com")`, "no-restricted-globals"],
  ["Worker", `export const v = new Worker("w.js")`, "no-restricted-globals"],
  ["SharedWorker", `export const v = new SharedWorker("w.js")`, "no-restricted-globals"],
  ["BroadcastChannel", `export const v = new BroadcastChannel("c")`, "no-restricted-globals"],
  ["window.BroadcastChannel", `export const v = new window.BroadcastChannel("c")`, "no-restricted-properties"],
  ["window.frames", `export const v = window.frames[0]`, "no-restricted-properties"],
  ["a bare frameElement", `export const v = frameElement`, "no-restricted-globals"],
  ["self.frameElement", `export const v = self.frameElement`, "no-restricted-properties"],
  ["a bare postMessage", `export function f() { postMessage({}, "*") }`, "no-restricted-globals"],
]
