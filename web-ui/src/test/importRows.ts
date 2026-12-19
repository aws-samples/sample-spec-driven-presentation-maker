// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** Rows of the import dialog for the component tests. */
import type { ImportRow } from "@/components/assets/importRow"

export function importRow(i: number, change: Partial<ImportRow> = {}): ImportRow {
  return {
    id: `row-${i}`,
    file: new Blob(["<svg xmlns='http://www.w3.org/2000/svg'/>"], { type: "image/svg+xml" }),
    fileName: `IMG_${String(i).padStart(4, "0")}.png`,
    ext: ".png",
    previewUrl: null,
    stem: `IMG_${String(i).padStart(4, "0")}`,
    seq: i,
    displayName: `IMG_${String(i).padStart(4, "0")}`,
    extraAliases: [],
    top: null,
    folders: [],
    ownTags: [],
    droppedAuto: [],
    description: "",
    kind: "",
    background: "",
    hash: "",
    state: "queued",
    ...change,
  }
}
