// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Local asset routes' bridge to the engine (`sdpm.knowledge.assets.local_cli`): one Python
 * process per operation, `{op, ...}` on stdin, one JSON value on stdout. A rejected operation
 * answers `{error: {code, message}}` (returned as `{ok: false}`); any other failure (non-zero
 * exit, bad output, timeout) throws, and the route answers 500.
 *
 * The file route's directories come from the engine (`source_dirs`), cached 60 s and dropped
 * after every write. The disabled sources live in state.json, which only the Web UI writes
 * (`updateState`); the engine only checks that a source exists.
 */
import path from "path"
import { spawn } from "child_process"
import { SDPM_ROOT, getState, updateState } from "@/lib/local/sdpmPaths"

/** servers/local directory (uv-managed venv with sdpm deps). */
const MCP_LOCAL_DIR = path.resolve(process.cwd(), "..", "servers", "local")
export const READ_TIMEOUT_MS = 30_000
export const REGISTER_TIMEOUT_MS = 120_000
export const SOURCE_DIRS_TTL_MS = 60_000
const DISABLED_KEY = "disabled_asset_sources"
const SCRIPT = [
  "import sys",
  "sys.path.insert(0, sys.argv[1])",
  "from sdpm.knowledge.assets.local_cli import main",
  "main()",
].join("\n")

export interface EngineRejection {
  code: string
  message: string
}

export type EngineResult<T> = { ok: true; value: T } | { ok: false; error: EngineRejection }

const WRITE_OPS = new Set(["register", "update", "delete_asset", "delete_source"])

let dirsCache: { at: number; dirs: Record<string, string> } | null = null

function spawnEngine(request: Record<string, unknown>, timeoutMs: number): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const child = spawn("uv", ["run", "--directory", MCP_LOCAL_DIR, "python", "-c", SCRIPT, SDPM_ROOT], { cwd: MCP_LOCAL_DIR })
    let out = ""
    let err = ""
    const timer = setTimeout(() => { child.kill(); reject(new Error(`asset engine timed out (${request.op})`)) }, timeoutMs)
    child.stdout.setEncoding("utf-8")
    child.stderr.setEncoding("utf-8")
    child.stdout.on("data", (chunk: string) => { out += chunk })
    child.stderr.on("data", (chunk: string) => { err += chunk })
    child.on("error", (e) => { clearTimeout(timer); reject(e) })
    child.on("close", (code) => {
      clearTimeout(timer)
      if (code !== 0) return reject(new Error(`asset engine exit ${code}: ${err.slice(-500)}`))
      try { resolve(JSON.parse(out)) } catch (e) { reject(e) }
    })
    child.stdin.on("error", () => {})
    child.stdin.end(JSON.stringify(request))
  })
}

/** Run one engine operation. Throws on anything but an answer or a rejection. */
export async function runOp<T>(op: string, args: Record<string, unknown> = {}): Promise<EngineResult<T>> {
  const timeout = op === "register" ? REGISTER_TIMEOUT_MS : READ_TIMEOUT_MS
  try {
    const answer = await spawnEngine({ ...args, op }, timeout)
    const error = (answer as { error?: unknown } | null)?.error
    if (error && typeof error === "object" && typeof (error as EngineRejection).code === "string") {
      const { code, message } = error as EngineRejection
      return { ok: false, error: { code, message: typeof message === "string" ? message : "" } }
    }
    return { ok: true, value: answer as T }
  } finally {
    if (WRITE_OPS.has(op)) dirsCache = null
  }
}

/** `{"<kind>/<source>": absolute dir}` for the file route, cached for 60 s. */
export async function sourceDirs(): Promise<Record<string, string>> {
  if (dirsCache && Date.now() - dirsCache.at < SOURCE_DIRS_TTL_MS) return dirsCache.dirs
  const result = await runOp<Record<string, string>>("source_dirs")
  if (!result.ok) throw new Error(`source_dirs rejected: ${result.error.code}`)
  dirsCache = { at: Date.now(), dirs: result.value }
  return result.value
}

/** Test hook: forget the cached directories. */
export function resetAssetEngineCache(): void {
  dirsCache = null
}

function disabledSources(): string[] {
  const value = getState()[DISABLED_KEY]
  return Array.isArray(value) ? value.filter((s): s is string => typeof s === "string") : []
}

/** Enable or disable a source that exists (any kind); answers the disabled list. */
export async function setSourceEnabled(source: string, enabled: boolean): Promise<EngineResult<{ disabled: string[] }>> {
  const check = await runOp<{ ok: true }>("check_enable_target", { source })
  if (!check.ok) return check
  const disabled = new Set(disabledSources())
  if (enabled) disabled.delete(source)
  else disabled.add(source)
  const list = [...disabled].sort()
  updateState(DISABLED_KEY, list)
  return { ok: true, value: { disabled: list } }
}

/** Drop a source that no longer exists from the disabled list (a source made again starts enabled). */
export function clearDisabled(source: string): void {
  const current = disabledSources()
  if (!current.includes(source)) return
  updateState(DISABLED_KEY, current.filter((s) => s !== source))
}
