// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Hidden built-ins: the built-in and organisation styles and templates a user chose not to see.
 *
 * The rules live in `sdpm/sdpm/knowledge/hidden.py` (the cloud API and the local routes, via
 * `sdpm.library_cli`, both apply them): only a built-in or organisation item can be hidden, and
 * the last item a user can still see cannot be. A hidden item is left out of every picker and of
 * the agent's lists; the Styles and Templates pages show it on request.
 */

export type HiddenKind = "styles" | "templates"

export interface HideableItem {
  name: string
  kind: "builtin" | "org" | "user"
  hidden?: boolean
}

/** Whether the UI should offer to hide `item`: a visible standard item that is not the last one shown. */
export function canHide(items: HideableItem[], item: HideableItem): boolean {
  if (item.kind === "user" || item.hidden) return false
  return items.filter(i => !i.hidden).length > 1
}

/** The items a picker offers: everything the user has not hidden. */
export function visibleOnly<T extends { hidden?: boolean }>(items: T[]): T[] {
  return items.filter(i => !i.hidden)
}
