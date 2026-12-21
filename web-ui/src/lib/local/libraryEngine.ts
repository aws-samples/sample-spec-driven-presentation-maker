// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Local style, template and organisation-pack routes' bridge to `sdpm.library_cli`: one
 * Python process per operation (`pythonOp.ts`). Python owns the layer rules (user, organisation,
 * built-in), the organisation's policy and the hide rules; the routes keep the file reads and the
 * state.json writes.
 *
 * A refused operation answers `{error: {code, message, reasons?}}` (returned as `{ok: false}`).
 * Any other failure (no uv, non-zero exit, output that is not JSON, timeout) throws; the route
 * answers `libraryFailure`, a 500 whose details go only to the server log.
 */
import { PythonOpError, runPythonModule } from "@/lib/local/pythonOp"

const LIBRARY_MODULE = "sdpm.library_cli"
export const LIBRARY_TIMEOUT_MS = 30_000
/** The first `templates` call analyses every template; installing builds the whole pack. */
const OP_TIMEOUTS_MS: Record<string, number> = { templates: 120_000, org_install: 300_000 }
export const LIBRARY_FAILURE_MESSAGE = "The library could not be read; retry."
/** How many stderr lines a failure logs. */
const LOGGED_STDERR_LINES = 20

export interface LibraryRejection {
  code: string
  message: string
  reasons?: string[]
}

export type LibraryResult<T> = { ok: true; value: T } | { ok: false; error: LibraryRejection }

/** The timeout of one operation, in milliseconds. */
export function libraryTimeout(op: string): number {
  return OP_TIMEOUTS_MS[op] ?? LIBRARY_TIMEOUT_MS
}

/** Run one `library_cli` operation. Throws on anything but an answer or a refusal. */
export async function runLibrary<T>(op: string, args: Record<string, unknown> = {}): Promise<LibraryResult<T>> {
  const answer = await runPythonModule(LIBRARY_MODULE, { ...args, op }, libraryTimeout(op))
  const error = (answer as { error?: unknown } | null)?.error
  if (error && typeof error === "object" && typeof (error as LibraryRejection).code === "string") {
    const { code, message, reasons } = error as LibraryRejection
    const refusal: LibraryRejection = { code, message: typeof message === "string" ? message : "" }
    if (Array.isArray(reasons)) refusal.reasons = reasons.filter((r): r is string => typeof r === "string")
    return { ok: false, error: refusal }
  }
  return { ok: true, value: answer as T }
}

/** Log why `op` did not answer (op, exit code, last stderr lines) and answer the 500. */
export function libraryFailure(op: string, error: unknown): Response {
  const exitCode = error instanceof PythonOpError ? error.exitCode : null
  const stderr = error instanceof PythonOpError ? error.stderr.trimEnd().split("\n").slice(-LOGGED_STDERR_LINES).join("\n") : ""
  console.error("[library] %s failed (exit %s): %s\n%s", op, exitCode, error instanceof Error ? error.message : error, stderr)
  return Response.json({ error: LIBRARY_FAILURE_MESSAGE }, { status: 500 })
}

/**
 * A refusal of a user item named `name` when the organisation uses that name (409
 * `name_reserved`, compared case-insensitively as `sdpm.knowledge.layers.name_refusal` does),
 * a 500 when the library does not answer, else null.
 */
export async function refuseReservedName(type: "style" | "template", name: string): Promise<Response | null> {
  let result: LibraryResult<{ names: string[] }>
  try {
    result = await runLibrary<{ names: string[] }>("reserved", { type })
  } catch (error) {
    return libraryFailure("reserved", error)
  }
  if (!result.ok) return libraryFailure("reserved", new Error(`${result.error.code}: ${result.error.message}`))
  const wanted = name.toLowerCase()
  if (!result.value.names.some((n) => n.toLowerCase() === wanted)) return null
  return Response.json({ error: `${name} is used by your organisation`, code: "name_reserved" }, { status: 409 })
}
