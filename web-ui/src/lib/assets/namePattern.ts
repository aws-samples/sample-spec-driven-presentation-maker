// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Names from a pattern such as `office-{number}` for the selected files, in screen order.
 * Numbers whose name is already used (another file of this import, or a key of the
 * destination) are skipped, so a second import does not repeat `office-1`.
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
): string[] {
  const fill = (n: number, stem: string) =>
    pattern.split(tokens.numberToken).join(String(n)).split(tokens.nameToken).join(stem).trim()
  const numbered = pattern.includes(tokens.numberToken)
  let n = start
  return stems.map((stem) => {
    if (!numbered) return fill(n, stem)
    let name: string
    do {
      name = fill(n, stem)
      n++
    } while (taken.has(name))
    return name
  })
}
