// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local User Template Upload API — save .pptx + analyze metadata. */
import fs from "fs"
import path from "path"
import { execFileSync } from "child_process"
import { getUserConfigDir, getState, updateState, SDPM_ROOT } from "@/lib/local/sdpmPaths"
import { resolveWithin } from "@/lib/local/contained"
import { rejectCrossSite } from "@/lib/local/requestGuard"
import { refuseReservedName } from "@/lib/local/libraryEngine"

/** servers/local directory (uv-managed venv with sdpm deps). */
const MCP_LOCAL_DIR = path.resolve(process.cwd(), "..", "servers", "local")

function getUserTemplatesDir(): string {
  return path.join(getUserConfigDir(), "templates")
}

export async function POST(req: Request) {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  const formData = await req.formData()
  const file = formData.get("file") as File | null
  const description = (formData.get("description") as string) || ""

  if (!file || !file.name.endsWith(".pptx")) {
    return Response.json({ error: ".pptx file required" }, { status: 400 })
  }

  const name = file.name.replace(/\.pptx$/, "")
  if (!/^[a-zA-Z0-9_\-\s.()]+$/.test(name)) {
    return Response.json({ error: "Invalid template name" }, { status: 400 })
  }
  const reserved = await refuseReservedName("template", name)
  if (reserved) return reserved

  const dir = getUserTemplatesDir()
  fs.mkdirSync(dir, { recursive: true })

  // Refuses a target that is a symlink leading out of the templates directory (or a dangling one).
  const outputPath = resolveWithin(dir, `${name}.pptx`)
  if (!outputPath) {
    return Response.json({ error: "Invalid template name" }, { status: 400 })
  }

  // Duplicate check
  if (fs.existsSync(outputPath)) {
    return Response.json({ error: `Template "${name}" already exists` }, { status: 409 })
  }

  // Write file
  const buffer = Buffer.from(await file.arrayBuffer())
  fs.writeFileSync(outputPath, buffer)

  // Analyze template
  let meta: Record<string, unknown> = { description }
  try {
    const skillDir = SDPM_ROOT
    const script = `import sys; sys.path.insert(0, sys.argv[1]); import json; from sdpm.api import analyze_and_store_template; from pathlib import Path; r=analyze_and_store_template(Path(sys.argv[2]), description=sys.argv[3]); print(json.dumps(r, ensure_ascii=False))`
    const result = execFileSync("uv", ["run", "--directory", MCP_LOCAL_DIR, "python", "-c", script, skillDir, outputPath, description], {
      encoding: "utf-8",
      timeout: 15000,
      cwd: MCP_LOCAL_DIR,
    })
    meta = JSON.parse(result.trim())
  } catch { /* fallback: minimal metadata */ }

  // Persist metadata to state.json
  const state = getState()
  const templateMetadata = (state.template_metadata as Record<string, unknown>) || {}
  templateMetadata[name] = meta
  updateState("template_metadata", templateMetadata)

  return Response.json({ uploaded: name, metadata: meta })
}
