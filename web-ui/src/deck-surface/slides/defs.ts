// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * usedDefs — the part of a deck's `<defs>` that one slide draws from.
 *
 * The same rule as the engine's `sdpm.engine.preview.compose.referenced_defs`, so that the
 * Web UI, which reads the whole deck's defs, and the deck viewer, whose server narrows them,
 * draw the same: the local references of the fragments (`href="#id"`, `xlink:href="#id"`,
 * `url(#id)`, `url('#id')`) followed through the defs transitively, in document order, an
 * element inside one already picked coming with it once. Both sides run
 * tests/fixtures/used_defs_cases.json.
 */

const SVG_NS = "http://www.w3.org/2000/svg"
/** A local reference: href="#id" / xlink:href="#id" / url(#id) / url('#id'). */
const LOCAL_REF = /(?:href\s*=\s*["']#([^"']+)["']|url\(\s*["']?#([^"')\s]+))/g

function localRefs(text: string): Set<string> {
  return new Set([...text.matchAll(LOCAL_REF)].map((m) => m[1] ?? m[2]))
}

/**
 * The elements of `defs` that `fragments` (a slide's background and parts) reference, as one
 * `<defs>`; `""` when nothing is referenced, and `defs` unchanged when it cannot be parsed.
 */
export function usedDefs(defs: string, fragments: readonly string[]): string {
  const wanted = new Set(fragments.flatMap((fragment) => [...localRefs(fragment)]))
  if (wanted.size === 0 || !defs) return ""
  const doc = new DOMParser().parseFromString(`<svg xmlns="${SVG_NS}">${defs}</svg>`, "image/svg+xml")
  if (doc.getElementsByTagName("parsererror").length > 0) return defs
  const elements = [...doc.documentElement.getElementsByTagName("*")]
  const byId = new Map<string, Element>()
  for (const el of elements) {
    const id = el.getAttribute("id")
    if (id) byId.set(id, el)
  }
  const serializer = new XMLSerializer()
  const picked = new Set<string>()
  const todo = [...wanted].filter((id) => byId.has(id))
  while (todo.length > 0) {
    const ref = todo.pop()!
    if (picked.has(ref)) continue
    picked.add(ref)
    todo.push(...[...localRefs(serializer.serializeToString(byId.get(ref)!))].filter((id) => byId.has(id)))
  }
  const isPicked = (el: Element) => picked.has(el.getAttribute("id") ?? "")
  const out = elements.filter((el) => {
    if (!isPicked(el)) return false
    for (let up = el.parentElement; up; up = up.parentElement) if (isPicked(up)) return false
    return true
  })
  if (out.length === 0) return ""
  return `<defs xmlns="${SVG_NS}">${out.map((el) => serializer.serializeToString(el)).join("")}</defs>`
}
