// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local hide API — hide or show one built-in or organisation style or template. The rules
 * (`sdpm.knowledge.hidden`) run in `sdpm.library_cli` `hide`; this route stores the answered
 * names in state.json `hidden_builtins`.
 */
import { setHiddenBuiltins } from "@/lib/local/sdpmPaths"
import { rejectCrossSite } from "@/lib/local/requestGuard"
import { libraryFailure, runLibrary } from "@/lib/local/libraryEngine"
import type { HiddenKind } from "@/lib/hiddenBuiltins"

const TYPES: Record<HiddenKind, "style" | "template"> = { styles: "style", templates: "template" }

/** POST {name, hidden}: hiding refuses an own or unknown name and the last visible one (400). */
export async function setHidden(req: Request, kind: HiddenKind): Promise<Response> {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  const body = await req.json().catch(() => null) as { name?: unknown; hidden?: unknown } | null
  const name = body?.name
  const hidden = body?.hidden
  if (typeof name !== "string" || !name || typeof hidden !== "boolean") {
    return Response.json({ error: "name and hidden are required" }, { status: 400 })
  }
  let names: string[]
  try {
    const result = await runLibrary<{ hidden: string[] }>("hide", { type: TYPES[kind], name, hidden })
    if (!result.ok) return Response.json({ error: result.error.message }, { status: 400 })
    names = result.value.hidden
  } catch (error) {
    return libraryFailure("hide", error)
  }
  setHiddenBuiltins(kind, names)
  return Response.json({ ok: true, hidden: names })
}
