// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local prompt preset API — list and create (see lib/local/promptStore). */
import { createPrompt, listPrompts } from "@/lib/local/promptStore"

export async function GET() {
  return listPrompts()
}

export async function POST(req: Request) {
  return createPrompt(req)
}
