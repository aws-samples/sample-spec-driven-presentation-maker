// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local hide API — hide or show one built-in style or template in state.json. */
import fs from "fs"
import path from "path"
import { BUNDLED_STYLES_DIR, BUNDLED_TEMPLATES_DIR, getHiddenBuiltins, getUserConfigDir, getUserStylesDir, setHiddenBuiltins } from "@/lib/local/sdpmPaths"
import { rejectCrossSite } from "@/lib/local/requestGuard"
import { hideError, updatedHidden, type HiddenKind, type HideableItem } from "@/lib/hiddenBuiltins"

/** File names (without extension) of `ext` files in `dir`; [] when it does not exist. */
function namesIn(dir: string, ext: string): string[] {
  if (!fs.existsSync(dir)) return []
  return fs.readdirSync(dir).filter(f => f.endsWith(ext) && !f.startsWith(".")).map(f => f.slice(0, -ext.length))
}

/** Every item of `kind`, by name and layer (`kind`); an own item shadows the built-in of its name. */
function hideableItems(kind: HiddenKind): HideableItem[] {
  const [userDir, bundledDir, ext] = kind === "styles"
    ? [getUserStylesDir(), BUNDLED_STYLES_DIR, ".html"]
    : [path.join(getUserConfigDir(), "templates"), BUNDLED_TEMPLATES_DIR, ".pptx"]
  const own = namesIn(userDir, ext)
  const mine = new Set(own)
  return [
    ...own.map(name => ({ name, kind: "user" as const })),
    ...namesIn(bundledDir, ext).filter(n => !mine.has(n)).map(name => ({ name, kind: "builtin" as const })),
  ]
}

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
  const current = getHiddenBuiltins(kind)
  if (hidden) {
    const error = hideError(hideableItems(kind), current, name)
    if (error) return Response.json({ error }, { status: 400 })
  }
  const names = updatedHidden(current, name, hidden)
  setHiddenBuiltins(kind, names)
  return Response.json({ ok: true, hidden: names })
}
