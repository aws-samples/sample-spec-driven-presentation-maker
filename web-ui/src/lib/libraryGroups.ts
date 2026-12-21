// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The two groups of the Styles and Templates pages: the user's own, and the standard ones
 * (the organisation pack's and the built-in, one group). The APIs order the layers differently
 * (styles user, org, builtin; templates builtin, org, user); the standard group is always the
 * organisation's default, then the organisation's items, then the built-in ones, each keeping
 * the API's order.
 */

interface LayeredItem {
  kind: "builtin" | "org" | "user"
  default?: boolean
}

/** The user's own items, in the API's order. */
export function ownItems<T extends LayeredItem>(items: readonly T[]): T[] {
  return items.filter((item) => item.kind === "user")
}

function standardRank(item: LayeredItem): number {
  if (item.default) return 0
  return item.kind === "org" ? 1 : 2
}

/** The organisation's and the built-in items: the default, then the organisation's, then the built-in. */
export function standardItems<T extends LayeredItem>(items: readonly T[]): T[] {
  return items
    .map((item, index) => ({ item, index }))
    .filter(({ item }) => item.kind !== "user")
    .sort((a, b) => standardRank(a.item) - standardRank(b.item) || a.index - b.index)
    .map(({ item }) => item)
}
