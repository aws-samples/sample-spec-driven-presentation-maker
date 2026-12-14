// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Hidden built-ins: the styles and templates a user chose not to see.
 *
 * The same rules as `sdpm/sdpm/knowledge/hidden.py` (the cloud API applies those; the
 * local API routes apply these): only a built-in can be hidden, and the last item a user
 * can still see cannot be. A hidden item is left out of every picker and of the agent's
 * lists; the Styles and Templates pages show it on request.
 */

export type HiddenKind = "styles" | "templates"

export interface HideableItem {
  name: string
  source: "builtin" | "user"
  hidden?: boolean
}

/** Why `name` cannot be hidden, or null when it can. `items` is every item of one kind. */
export function hideError(items: HideableItem[], hiddenNames: string[], name: string): string | null {
  const hidden = new Set(hiddenNames)
  const target = items.find(i => i.name === name)
  if (!target || target.source !== "builtin") return "Only a built-in can be hidden"
  if (hidden.has(name)) return null
  const visible = items.filter(i => !(i.source === "builtin" && hidden.has(i.name)))
  if (visible.length === 1 && visible[0].name === name) return "The last visible one cannot be hidden"
  return null
}

/** `hiddenNames` with `name` added (`hidden`) or removed, order kept. */
export function updatedHidden(hiddenNames: string[], name: string, hidden: boolean): string[] {
  const names = hiddenNames.filter(n => n !== name)
  return hidden ? [...names, name] : names
}

/** Whether the UI should offer to hide `item`: a visible built-in that is not the last one shown. */
export function canHide(items: HideableItem[], item: HideableItem): boolean {
  if (item.source !== "builtin" || item.hidden) return false
  return items.filter(i => !i.hidden).length > 1
}

/** The items a picker offers: everything the user has not hidden. */
export function visibleOnly<T extends { hidden?: boolean }>(items: T[]): T[] {
  return items.filter(i => !i.hidden)
}
