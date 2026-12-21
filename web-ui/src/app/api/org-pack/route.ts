// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local organisation pack: GET what the Web UI is shown of it (`sdpm.library_cli` `org_view`:
 * `{pack, defaults, themes, local}`), POST a pack zip to install it, DELETE to remove it.
 *
 * POST takes the zip itself as the body with `Content-Type: application/zip`, a type a page on
 * another site cannot send without a preflight. The body goes to a private temp directory, at
 * most 200 MB (reading stops there, 413), which is always removed once Python has answered.
 * A refusal answers `{error: {code, message, reasons?}}` with the status of its code; a library
 * that does not answer is a 500 (`libraryFailure`).
 */
import fs from "fs"
import os from "os"
import path from "path"
import { libraryFailure, runLibrary, type LibraryRejection } from "@/lib/local/libraryEngine"
import { rejectCrossSite } from "@/lib/local/requestGuard"

/** The largest zip accepted, as `sdpm.knowledge.orgpack.limits.MAX_ZIP_BYTES`. */
const MAX_PACK_BYTES = 200 * 1024 * 1024

const STATUS: Record<string, number> = {
  invalid_request: 400,
  not_a_zip: 400,
  archive_unsafe: 400,
  pack_invalid: 400,
  not_installed: 404,
  managed_elsewhere: 409,
  busy: 409,
  storage_error: 500,
}

function refusal(error: LibraryRejection): Response {
  return Response.json({ error }, { status: STATUS[error.code] ?? 400 })
}

async function answer(op: string, args: Record<string, unknown> = {}): Promise<Response> {
  try {
    const result = await runLibrary(op, args)
    return result.ok ? Response.json(result.value) : refusal(result.error)
  } catch (error) {
    return libraryFailure(op, error)
  }
}

/** Write the request body to `file`; false (and stop reading) once it passes the cap. */
async function saveBody(req: Request, file: string): Promise<boolean> {
  const declared = Number(req.headers.get("content-length"))
  if (Number.isFinite(declared) && declared > MAX_PACK_BYTES) return false
  const fd = fs.openSync(file, "wx", 0o600)
  try {
    if (!req.body) return true
    const reader = req.body.getReader()
    let total = 0
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return true
      total += value.byteLength
      if (total > MAX_PACK_BYTES) {
        await reader.cancel().catch(() => {})
        return false
      }
      fs.writeSync(fd, value)
    }
  } finally {
    fs.closeSync(fd)
  }
}

export async function GET() {
  return answer("org_view")
}

export async function POST(req: Request) {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  const type = (req.headers.get("content-type") || "").toLowerCase()
  if (!type.startsWith("application/zip")) {
    return Response.json({ error: { code: "invalid_request", message: "Content-Type must be application/zip" } }, { status: 415 })
  }
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-org-"))
  try {
    const file = path.join(dir, "pack.zip")
    if (!(await saveBody(req, file))) {
      return Response.json({ error: { code: "too_large", message: "The zip is larger than 200 MB" } }, { status: 413 })
    }
    return await answer("org_install", { path: file })
  } finally {
    fs.rmSync(dir, { recursive: true, force: true })
  }
}

export async function DELETE(req: Request) {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  return answer("org_remove")
}
