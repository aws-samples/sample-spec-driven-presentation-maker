// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local prompt preset API — replace and delete one preset (see lib/local/promptStore). */
import { deletePrompt, updatePrompt } from "@/lib/local/promptStore"

export async function PUT(req: Request, { params }: { params: Promise<{ id: string }> }) {
  return updatePrompt(req, (await params).id)
}

export async function DELETE(req: Request, { params }: { params: Promise<{ id: string }> }) {
  return deletePrompt(req, (await params).id)
}
