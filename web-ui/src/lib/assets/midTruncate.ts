// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Middle ellipsis for tile names, as Finder does: camera and screenshot names differ at the
 * end, so the end stays visible. Widths count Latin characters as 1 and any other as 2.
 */
const width = (c: string): number => (/[\u0000-\u024f]/.test(c) ? 1 : 2)

export function midTruncate(text: string, max = 22, tail = 9): string {
  const chars = [...text]
  if (chars.reduce((sum, c) => sum + width(c), 0) <= max) return text
  const end: string[] = []
  let endWidth = 0
  for (let i = chars.length - 1; i >= 0 && endWidth + width(chars[i]) <= tail; i--) {
    end.unshift(chars[i])
    endWidth += width(chars[i])
  }
  const head: string[] = []
  let headWidth = 0
  for (const c of chars) {
    if (headWidth + width(c) > max - tail - 1) break
    head.push(c)
    headWidth += width(c)
  }
  return `${head.join("").trimEnd()}…${end.join("").trimStart()}`
}
