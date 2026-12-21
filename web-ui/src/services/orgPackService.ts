// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Organisation pack service.
 *
 * `fetchOrgPack`: the pack, its defaults and its themes, in both modes. Cloud:
 * `GET ${apiBaseUrl}org-pack` with the Cognito ID token; Local: `GET /api/org-pack`, which also
 * says where this machine reads the pack from (`local`). Installing and removing a pack is
 * Local only (Cloud deploys it with the SdpmOrg stack).
 */

import { IS_LOCAL } from "@/lib/mode"
import { getApiBaseUrl } from "@/services/deckService"
import type { OrgThemesView } from "@/lib/colorTheme"

/** Where this machine reads its pack from (Local only). */
export interface LocalOrgPack {
  /** `sdpm.knowledge.orgpack.local.Mode`: "folder" is `org_dir`, "unmarked" a default folder without the install marker. */
  mode: "installed" | "folder" | "unmarked" | "none"
  location: string
  installedAt: string | null
  problems: string[]
  notices: string[]
}

/** The answer of `GET /org-pack`. */
export interface OrgPackView extends OrgThemesView {
  pack: { name: string; version: string | null; description: string | null } | null
  defaults: { style: string | null; template: string | null; theme: string | null }
  themes: { hidden: string[]; items: unknown[] }
  /** Local only. */
  local?: LocalOrgPack
}

/** What `POST /api/org-pack` answers when the pack is installed. */
export interface OrgPackInstalled {
  pack: { name: string; version: string | null }
  /** The same pack was installed already. */
  same: boolean
  counts: Record<string, number>
  notices: string[]
}

/** A refused install or remove: the status and `{error: {code, message, reasons?}}` of the answer. */
export class OrgPackError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly reasons: string[] = [],
  ) {
    super(message)
    this.name = "OrgPackError"
  }
}

async function viewFrom(response: Response): Promise<OrgPackView | null> {
  return response.ok ? ((await response.json()) as OrgPackView) : null
}

/** The organisation pack; null when the answer is not OK (no pack could be read). */
export async function fetchOrgPack(idToken: string): Promise<OrgPackView | null> {
  if (IS_LOCAL) return viewFrom(await fetch("/api/org-pack"))
  const base = await getApiBaseUrl()
  return viewFrom(await fetch(`${base}org-pack`, { headers: { Authorization: `Bearer ${idToken}` } }))
}

async function answer<T>(response: Response): Promise<T> {
  const body = (await response.json().catch(() => ({}))) as { error?: unknown }
  if (response.ok) return body as T
  const error = typeof body.error === "object" && body.error !== null ? (body.error as Record<string, unknown>) : {}
  throw new OrgPackError(
    response.status,
    typeof error.code === "string" ? error.code : "storage_error",
    typeof error.message === "string" ? error.message : typeof body.error === "string" ? body.error : `HTTP ${response.status}`,
    Array.isArray(error.reasons) ? error.reasons.filter((reason): reason is string => typeof reason === "string") : [],
  )
}

const CHANGED_EVENT = "sdpm:org-pack-changed"

/** Tell the open page that the pack changed (installed, replaced or removed), so its lists are read again. */
export function announceOrgPackChange(): void {
  window.dispatchEvent(new Event(CHANGED_EVENT))
}

/** Call `listener` after each announced pack change; returns the unsubscribe. */
export function onOrgPackChange(listener: () => void): () => void {
  window.addEventListener(CHANGED_EVENT, listener)
  return () => window.removeEventListener(CHANGED_EVENT, listener)
}

/** Install the pack zip `file` on this machine (Local only). Throws OrgPackError when refused. */
export async function installOrgPack(file: Blob): Promise<OrgPackInstalled> {
  if (!IS_LOCAL) throw new Error("installOrgPack is Local only")
  return answer(await fetch("/api/org-pack", { method: "POST", headers: { "Content-Type": "application/zip" }, body: file }))
}

/** Remove this machine's pack (Local only). Throws OrgPackError when refused. */
export async function removeOrgPack(): Promise<{ removed: true }> {
  if (!IS_LOCAL) throw new Error("removeOrgPack is Local only")
  return answer(await fetch("/api/org-pack", { method: "DELETE" }))
}
