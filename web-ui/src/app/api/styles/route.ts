// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Local Styles API — every style with the organisation's policy applied, from `sdpm.library_cli`
 * (`styles`: `name, description, html, kind, hidden, default?, shadows?`). This route only draws
 * in the catalog icons each style references.
 */
import { libraryFailure, runLibrary } from "@/lib/local/libraryEngine"
import { inlineStyleIcons } from "@/lib/local/styleIcons"

interface StyleRow {
  name: string
  html: string
  [field: string]: unknown
}

export async function GET() {
  let styles: StyleRow[]
  try {
    const result = await runLibrary<{ styles: StyleRow[] }>("styles")
    if (!result.ok) return libraryFailure("styles", new Error(`${result.error.code}: ${result.error.message}`))
    styles = result.value.styles
  } catch (error) {
    return libraryFailure("styles", error)
  }

  // Display copies: the catalog icons each style references, drawn in
  const shown = await inlineStyleIcons(styles.map(s => s.html))
  return Response.json({ styles: styles.map((s, i) => ({ ...s, html: shown[i] })) })
}
