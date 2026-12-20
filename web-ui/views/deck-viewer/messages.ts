// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The view's words: the deck surface's (`deckSurface`) and the view's own (`mcpViews`), taken
 * from the Web UI's messages by name, so that no other namespace goes into the bundle.
 */

import { deckSurface as enDeckSurface, mcpViews as enMcpViews } from "../../messages/en.json"
import { deckSurface as jaDeckSurface, mcpViews as jaMcpViews } from "../../messages/ja.json"

export const MESSAGES = {
  en: { deckSurface: enDeckSurface, mcpViews: enMcpViews },
  ja: { deckSurface: jaDeckSurface, mcpViews: jaMcpViews },
}
