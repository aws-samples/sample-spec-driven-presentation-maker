// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local Templates API — every template with the organisation's policy applied, from
 * `sdpm.library_cli` (`templates`). Python analyses the templates whose cache entry is missing
 * or stale and answers those entries as `metadata_updates`; this route stores them in state.json
 * `template_metadata` (only the Web UI writes state.json) and leaves them out of the answer.
 */
import { libraryFailure, runLibrary } from "@/lib/local/libraryEngine"
import { getState, updateState } from "@/lib/local/sdpmPaths"

interface TemplatesAnswer {
  templates: Array<Record<string, unknown>>
  metadata_updates?: Record<string, Record<string, unknown>>
}

export async function GET() {
  let answer: TemplatesAnswer
  try {
    const result = await runLibrary<TemplatesAnswer>("templates")
    if (!result.ok) return libraryFailure("templates", new Error(`${result.error.code}: ${result.error.message}`))
    answer = result.value
  } catch (error) {
    return libraryFailure("templates", error)
  }

  const updates = answer.metadata_updates ?? {}
  if (Object.keys(updates).length > 0) {
    // Read after the call: reading the notes may have rewritten template_metadata.
    const current = getState().template_metadata
    const metadata = current && typeof current === "object" && !Array.isArray(current) ? current : {}
    updateState("template_metadata", { ...metadata, ...updates })
  }

  return Response.json({ templates: answer.templates })
}
