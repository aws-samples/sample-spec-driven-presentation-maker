// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Names from a pattern such as `office-{number}` for the selected files, in screen order.
 * Numbers whose name is already used (another file of this import, or a key of the
 * destination) are skipped, so a second import does not repeat `office-1`. Every name is cut to
 * `maxLength` (the display name limit), as the name field cuts what is typed.
 */

export interface PatternTokens {
  /** The number token as the user sees it (`{number}` / `{番号}`). */
  numberToken: string
  /** The original-name token (`{name}` / `{元の名前}`). */
  nameToken: string
}

export function patternNames(
  pattern: string,
  start: number,
  stems: readonly string[],
  tokens: PatternTokens,
  taken: ReadonlySet<string>,
  maxLength: number,
): string[] {
  const fill = (n: number, stem: string) =>
    pattern.split(tokens.numberToken).join(String(n)).split(tokens.nameToken).join(stem).trim().slice(0, maxLength).trim()
  const numbered = pattern.includes(tokens.numberToken)
  let n = start
  return stems.map((stem) => {
    if (!numbered) return fill(n, stem)
    let name: string
    // A cut can drop the number, so the search is bounded: at most every taken name is skipped.
    let tries = 0
    do {
      name = fill(n, stem)
      n++
    } while (taken.has(name) && ++tries <= taken.size)
    return name
  })
}
