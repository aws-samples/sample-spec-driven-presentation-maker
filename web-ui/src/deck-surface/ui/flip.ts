// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Moving rows into their new places (FLIP): `measure` where the elements are before a change,
 * `play` after it has been drawn. Each element that moved slides from its old place to its new
 * one in 180 ms; nothing moves when the reader prefers reduced motion.
 *
 * Elements are found by `selector` inside the container (`[data-flip]` by default) and must be
 * the same nodes before and after (React keeps them when their keys stay).
 */

export const FLIP_MS = 180
export const FLIP_EASING = "cubic-bezier(.2,.8,.2,1)"

export type FlipSnapshot = Map<Element, { left: number; top: number }>

export function measure(container: Element, selector = "[data-flip]"): FlipSnapshot {
  const snapshot: FlipSnapshot = new Map()
  for (const element of container.querySelectorAll(selector)) {
    const box = element.getBoundingClientRect()
    snapshot.set(element, { left: box.left, top: box.top })
  }
  return snapshot
}

function reducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches
}

export function play(container: Element, before: FlipSnapshot, selector = "[data-flip]"): void {
  if (reducedMotion()) return
  for (const element of container.querySelectorAll(selector)) {
    const old = before.get(element)
    if (!old || typeof element.animate !== "function") continue
    const box = element.getBoundingClientRect()
    const dx = old.left - box.left
    const dy = old.top - box.top
    if (dx === 0 && dy === 0) continue
    element.animate(
      [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "translate(0, 0)" }],
      { duration: FLIP_MS, easing: FLIP_EASING },
    )
  }
}
