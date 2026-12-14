// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local prompt preset API — one JSON file per preset in `getUserPromptsDir()/{id}.json`.
 *
 * The local counterpart of the cloud's `/prompts` routes (api/index.py): the same
 * response shapes and status codes, and the rules of `@/lib/promptPresets`. The id is
 * made here and checked against `PROMPT_ID_RE` before it becomes part of a path.
 */
import fs from "fs"
import { randomUUID } from "crypto"
import { getUserPromptsDir } from "@/lib/local/sdpmPaths"
import { resolveWithin } from "@/lib/local/contained"
import { rejectCrossSite } from "@/lib/local/requestGuard"
import {
  normalizePreset, presetProblem, PRESET_PROBLEM_MESSAGES, PROMPT_COUNT_MAX, PROMPT_ID_RE,
  type PromptPreset, type PromptPresetInput,
} from "@/lib/promptPresets"

const FILE_RE = /^[0-9a-f]{32}\.json$/
const FIELDS = ["title", "description", "body"] as const

function error(message: string, status: number): Response {
  return Response.json({ error: message }, { status })
}

/** The presets directory, created when missing. */
function promptsDir(): string {
  const dir = getUserPromptsDir()
  fs.mkdirSync(dir, { recursive: true })
  return dir
}

function presetFiles(dir: string): string[] {
  return fs.readdirSync(dir).filter(name => FILE_RE.test(name)).sort()
}

/** The request body as a normalized preset, or the 400 to answer. */
async function presetFromRequest(req: Request): Promise<PromptPresetInput | Response> {
  const body: unknown = await req.json().catch(() => null)
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    return error('body must be an object: {"title": str, "description": str, "body": str}', 400)
  }
  const record = body as Record<string, unknown>
  const values = FIELDS.map(field => record[field] ?? "")
  if (!values.every(value => typeof value === "string")) {
    return error("title, description and body must be strings", 400)
  }
  const [title, description, text] = values as string[]
  const input = { title, description, body: text }
  const problem = presetProblem(input)
  if (problem) return error(PRESET_PROBLEM_MESSAGES[problem], 400)
  return normalizePreset(input)
}

/** A stored preset, or null when the file cannot be read or is not three strings. */
function readPreset(file: string, id: string): PromptPreset | null {
  try {
    const data: unknown = JSON.parse(fs.readFileSync(file, "utf-8"))
    if (typeof data !== "object" || data === null) return null
    const record = data as Record<string, unknown>
    if (!FIELDS.every(field => typeof record[field] === "string")) return null
    return { id, title: record.title as string, description: record.description as string, body: record.body as string }
  } catch {
    return null
  }
}

/** Write `preset` to `target` through a temp file in the same directory, so no reader sees it half written. */
function writePreset(target: string, preset: PromptPresetInput): void {
  const tmp = `${target}.${process.pid}.${Date.now()}.tmp`
  try {
    fs.writeFileSync(tmp, JSON.stringify(preset), "utf-8")
    fs.renameSync(tmp, target)
  } catch (e) {
    fs.rmSync(tmp, { force: true })
    throw e
  }
}

/** GET: every readable preset, in file-name order (the page sorts them). */
export function listPrompts(): Response {
  const dir = promptsDir()
  const prompts: PromptPreset[] = []
  for (const name of presetFiles(dir)) {
    const file = resolveWithin(dir, name)
    const preset = file ? readPreset(file, name.slice(0, -".json".length)) : null
    if (preset) prompts.push(preset)
  }
  return Response.json({ prompts })
}

/** POST {title, description, body}: a new preset with a new id. */
export async function createPrompt(req: Request): Promise<Response> {
  const refused = rejectCrossSite(req, { requireJson: true })
  if (refused) return refused
  const preset = await presetFromRequest(req)
  if (preset instanceof Response) return preset
  const dir = promptsDir()
  if (presetFiles(dir).length >= PROMPT_COUNT_MAX) {
    return error(`You can save up to ${PROMPT_COUNT_MAX} prompts`, 400)
  }
  const id = randomUUID().replace(/-/g, "")
  const target = resolveWithin(dir, `${id}.json`)
  if (!target) return error(`Invalid prompt id: ${id}`, 400)
  if (fs.existsSync(target)) return error("Could not allocate a prompt id", 409)
  writePreset(target, preset)
  return Response.json({ prompt: { id, ...preset } })
}

/** PUT {title, description, body}: replace a preset; never creates one. */
export async function updatePrompt(req: Request, id: string): Promise<Response> {
  const refused = rejectCrossSite(req, { requireJson: true })
  if (refused) return refused
  if (!PROMPT_ID_RE.test(id)) return error(`Invalid prompt id: ${id}`, 400)
  const preset = await presetFromRequest(req)
  if (preset instanceof Response) return preset
  // Refuses a file that is a symlink leading out of the directory (or a dangling one).
  const target = resolveWithin(promptsDir(), `${id}.json`)
  if (!target) return error(`Invalid prompt id: ${id}`, 400)
  if (!fs.existsSync(target)) return error(`Prompt not found: ${id}`, 404)
  writePreset(target, preset)
  return Response.json({ prompt: { id, ...preset } })
}

/** DELETE: remove a preset. */
export function deletePrompt(req: Request, id: string): Response {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  if (!PROMPT_ID_RE.test(id)) return error(`Invalid prompt id: ${id}`, 400)
  const target = resolveWithin(promptsDir(), `${id}.json`)
  if (!target) return error(`Invalid prompt id: ${id}`, 400)
  if (!fs.existsSync(target)) return error(`Prompt not found: ${id}`, 404)
  fs.unlinkSync(target)
  return Response.json({ deleted: id })
}
