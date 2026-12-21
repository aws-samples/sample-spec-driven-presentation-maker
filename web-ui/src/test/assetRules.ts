// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** `rules_payload({"aws", "material", "lucide"})` as the engine answers it, for the asset import tests. */
import type { RulesPayload } from "@/services/assetService"

export function testRules(change: Partial<RulesPayload> = {}): RulesPayload {
  return {
    sourceNamePattern: "^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$",
    assetNamePattern: "^[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?$",
    reservedSources: ["aws", "enable", "file", "icons-legacy", "items", "lucide", "material", "names", "search", "sources", "tags", "upload-url"],
    maxAssetBytes: 5242880,
    maxFilesPerImport: 500,
    maxTags: 20,
    maxTagLength: 40,
    maxDescriptionLength: 500,
    maxAliasLength: 200,
    maxAliases: 50,
    formats: {
      svg: { contentType: "image/svg+xml", ext: ".svg" },
      png: { contentType: "image/png", ext: ".png" },
      jpeg: { contentType: "image/jpeg", ext: ".jpg" },
    },
    extensions: [".jpeg", ".jpg", ".png", ".svg"],
    kinds: ["icon", "logo", "photo", "illustration", "diagram"],
    backgrounds: ["dark", "light", "both"],
    ...change,
  }
}
