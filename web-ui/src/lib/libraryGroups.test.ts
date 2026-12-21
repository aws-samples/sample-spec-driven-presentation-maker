// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
import { describe, expect, it } from "vitest"
import { ownItems, standardItems } from "./libraryGroups"

type Row = { name: string; kind: "builtin" | "org" | "user"; default?: boolean }
const names = (rows: Row[]) => rows.map((row) => row.name)

describe("libraryGroups", () => {
  // The styles API: the default first, then user, org, builtin.
  const styles: Row[] = [
    { name: "acme-standard", kind: "org", default: true },
    { name: "mine", kind: "user" },
    { name: "acme-wide", kind: "org" },
    { name: "acme-dark", kind: "org" },
    { name: "plain", kind: "builtin" },
    { name: "ink", kind: "builtin" },
  ]
  // The templates API: the default first, then builtin, org, user.
  const templates: Row[] = [
    { name: "acme-16x9", kind: "org", default: true },
    { name: "blank-light", kind: "builtin" },
    { name: "acme-4x3", kind: "org" },
    { name: "mine", kind: "user" },
  ]

  it("keeps the user's own items apart, in the API's order", () => {
    expect(names(ownItems(styles))).toEqual(["mine"])
    expect(names(ownItems(templates))).toEqual(["mine"])
  })

  it("orders the standard group default, organisation, built-in whatever the API's layer order", () => {
    expect(names(standardItems(styles))).toEqual(["acme-standard", "acme-wide", "acme-dark", "plain", "ink"])
    expect(names(standardItems(templates))).toEqual(["acme-16x9", "acme-4x3", "blank-light"])
  })

  it("puts a built-in default first too", () => {
    const rows: Row[] = [{ name: "acme", kind: "org" }, { name: "plain", kind: "builtin" }, { name: "ink", kind: "builtin", default: true }]
    expect(names(standardItems(rows))).toEqual(["ink", "acme", "plain"])
  })
})
