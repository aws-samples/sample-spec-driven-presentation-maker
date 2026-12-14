// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local hide API for built-in styles (see lib/local/hideRoute). */
import { setHidden } from "@/lib/local/hideRoute"

export async function POST(req: Request) {
  return setHidden(req, "styles")
}
