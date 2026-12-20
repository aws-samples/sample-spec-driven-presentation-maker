// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { describe, expect, it } from "vitest"
import { partKey } from "./partKey"

describe("partKey", () => {
  it("is the first id in the part", () => {
    expect(partKey('<g xmlns="http://www.w3.org/2000/svg" id="id7" class="TextShape"><g id="inner"/></g>')).toBe("id:id7")
    expect(partKey("<g class='x' id = 'single'/>")).toBe("id:single")
  })

  it("does not take another attribute that ends in id", () => {
    expect(partKey('<g data-id="d1"><rect/></g>')).toMatch(/^hash:/)
  })

  it("without an id, is a hash of the SVG: the same for the same part, another for another", () => {
    const part = '<g class="TextShape"><text>Hello</text></g>'
    expect(partKey(part)).toBe(partKey(part))
    expect(partKey(part)).not.toBe(partKey(part.replace("Hello", "Hullo")))
  })

  it("hashes with 32-bit FNV-1a in base 36", () => {
    // FNV-1a 32 of "a" is 0xe40c292c.
    expect(partKey("a")).toBe(`hash:${(0xe40c292c).toString(36)}`)
    expect(partKey("")).toBe(`hash:${(0x811c9dc5).toString(36)}`)
  })
})
