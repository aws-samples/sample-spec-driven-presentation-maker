// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * One Python process per operation for the Local routes: `uv run` in servers/local (the venv
 * with the sdpm dependencies) runs `<module>.main()` with the sdpm package root on `sys.path`,
 * writes the JSON request to stdin and reads one JSON value from stdout.
 *
 * Rejects on a spawn error, a non-zero exit, output that is not JSON and a timeout; the error
 * is a `PythonOpError` carrying the exit code and the end of stderr for the caller's log.
 */
import path from "path"
import { spawn } from "child_process"
import { SDPM_ROOT } from "@/lib/local/sdpmPaths"

/** servers/local directory (uv-managed venv with sdpm deps). */
const MCP_LOCAL_DIR = path.resolve(process.cwd(), "..", "servers", "local")
/** How much of stderr a failure keeps (the end of it, where a traceback finishes). */
const STDERR_KEEP = 16_384

export class PythonOpError extends Error {
  constructor(message: string, readonly exitCode: number | null, readonly stderr: string) {
    super(message)
    this.name = "PythonOpError"
  }
}

function script(module: string): string {
  return [
    "import sys",
    "sys.path.insert(0, sys.argv[1])",
    `from ${module} import main`,
    "main()",
  ].join("\n")
}

/** Run `module`'s `main()` with `request` on stdin; resolves to the parsed stdout. */
export function runPythonModule(module: string, request: Record<string, unknown>, timeoutMs: number): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const child = spawn("uv", ["run", "--directory", MCP_LOCAL_DIR, "python", "-c", script(module), SDPM_ROOT], { cwd: MCP_LOCAL_DIR })
    let out = ""
    let err = ""
    const timer = setTimeout(() => {
      child.kill()
      reject(new PythonOpError(`${module} timed out (${request.op})`, null, err))
    }, timeoutMs)
    child.stdout.setEncoding("utf-8")
    child.stderr.setEncoding("utf-8")
    child.stdout.on("data", (chunk: string) => { out += chunk })
    child.stderr.on("data", (chunk: string) => { err = (err + chunk).slice(-STDERR_KEEP) })
    child.on("error", (e) => { clearTimeout(timer); reject(e) })
    child.on("close", (code) => {
      clearTimeout(timer)
      if (code !== 0) return reject(new PythonOpError(`${module} exit ${code}: ${err.slice(-500)}`, code, err))
      try { resolve(JSON.parse(out)) } catch (e) { reject(new PythonOpError(`${module} answered no JSON: ${e instanceof Error ? e.message : e}`, code, err)) }
    })
    child.stdin.on("error", () => {})
    child.stdin.end(JSON.stringify(request))
  })
}
