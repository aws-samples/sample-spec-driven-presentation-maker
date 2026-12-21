// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Shared answers of the Local asset routes (src/app/api/assets/**): the same bodies
 * (`{error: <code>, message?}`) and statuses as the Cloud API (api/index.py).
 */
import type { EngineRejection, EngineResult } from "@/lib/local/assetEngine"

/** Longest `source` / `q` query value, as in the Cloud API. */
export const MAX_QUERY_LENGTH = 200
/** Most items in one register request, as in the Cloud API. */
export const MAX_REGISTER_ITEMS = 20

const STATUS: Record<string, number> = {
  read_only: 403,
  not_found: 404,
  name_taken: 409,
  busy: 409,
  storage_error: 500,
}

export function assetError(code: string, message = "", status = STATUS[code] ?? 400): Response {
  return Response.json(message ? { error: code, message } : { error: code }, { status })
}

export function rejection(error: EngineRejection): Response {
  return assetError(error.code, error.message)
}

/** The engine did not answer (exit, timeout, bad output): 500, details only in the server log. */
export function engineFailure(op: string, error: unknown): Response {
  console.error("[assets] %s failed:", op, error instanceof Error ? error.message : error)
  return assetError("storage_error")
}

/** Answer an engine result: the value (optionally reshaped) or the rejection's status. */
export async function answer<T>(op: string, run: () => Promise<EngineResult<T>>, shape: (value: T) => unknown = (v) => v): Promise<Response> {
  let result: EngineResult<T>
  try {
    result = await run()
  } catch (error) {
    return engineFailure(op, error)
  }
  return result.ok ? Response.json(shape(result.value)) : rejection(result.error)
}

/** A query value of 1-200 characters, or null. */
export function querySource(url: URL): string | null {
  const source = url.searchParams.get("source")
  return source && source.length <= MAX_QUERY_LENGTH ? source : null
}

/** An integer query value within [min, max] (`fallback` when absent); null when invalid. */
export function queryInt(url: URL, key: string, fallback: number, min: number, max: number | null): number | null {
  const raw = url.searchParams.get(key)
  if (raw === null || raw === "") return fallback
  if (!/^-?\d+$/.test(raw)) return null
  const value = Number(raw)
  if (value < min || (max !== null && value > max)) return null
  return value
}

/** The JSON body of a request, or undefined when it is not JSON. */
export async function jsonBody(req: Request): Promise<unknown> {
  try {
    return await req.json()
  } catch {
    return undefined
  }
}
