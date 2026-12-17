// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Local asset library: every source (built-in, own, external; disabled ones included) and the rules. */
import { runOp } from "@/lib/local/assetEngine"
import { answer } from "@/lib/local/assetRoutes"

export async function GET() {
  return answer("overview", () => runOp("overview"))
}
