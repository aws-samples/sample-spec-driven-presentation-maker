// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * partKey — what tells one compose part from another, so the drawing can pair a part of the
 * slide before a change with the same part after it: the first `id` attribute in the part's
 * SVG (`id:<value>`, LibreOffice gives most shapes one), else the FNV-1a 32-bit hash of the
 * SVG itself (`hash:<base 36>`). The same part is the same string, so the hash finds it too.
 */

const FIRST_ID = /\sid\s*=\s*["']([^"']+)["']/

/** FNV-1a, 32 bit, over UTF-16 code units; base 36. */
function fnv1a(text: string): string {
  let hash = 0x811c9dc5
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i)
    hash = Math.imul(hash, 0x01000193)
  }
  return (hash >>> 0).toString(36)
}

export function partKey(svg: string): string {
  const id = FIRST_ID.exec(svg)?.[1]
  return id ? `id:${id}` : `hash:${fnv1a(svg)}`
}
