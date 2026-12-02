// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local User Guide API — save a guide of the user's own into the guide collection. */
import fs from "fs"
import { getUserGuidesDir } from "@/lib/local/sdpmPaths"
import { resolveWithin } from "@/lib/local/contained"
import { isGuideName, isReservedGuideName, RESERVED_GUIDES } from "@/lib/local/guideName"
import { guideProblem, guideProblemMessage } from "@/lib/local/guideMeta"
import { rejectCrossSite } from "@/lib/local/requestGuard"

export async function POST(req: Request) {
  const refused = rejectCrossSite(req)
  if (refused) return refused
  const { name, text } = await req.json() as { name: string; text: string }
  if (!text) {
    return Response.json({ error: "name and text required" }, { status: 400 })
  }
  if (!isGuideName(name)) {
    return Response.json({ error: "invalid guide name" }, { status: 400 })
  }
  if (isReservedGuideName(name)) {
    return Response.json(
      { error: `${name} is the deck or slide format, or the checks — a guide of your own cannot take its name. Reserved: ${RESERVED_GUIDES.join(", ")}` },
      { status: 400 },
    )
  }
  // The engine parses this text again when the guide is listed and reports the same
  // category, but by then the file is already written and in no hand-over. Refusing it
  // here is the only point at which the author can still fix it.
  const problem = guideProblem(text)
  if (problem) {
    return Response.json({ error: guideProblemMessage(problem), category: problem }, { status: 400 })
  }

  const dir = getUserGuidesDir()
  fs.mkdirSync(dir, { recursive: true })
  // Refuses a target that is a symlink leading out of the guides directory (or a dangling one).
  const outputPath = resolveWithin(dir, `${name}.md`)
  if (!outputPath) {
    return Response.json({ error: "invalid guide name" }, { status: 400 })
  }
  fs.writeFileSync(outputPath, text, "utf-8")
  return Response.json({ saved: name })
}
