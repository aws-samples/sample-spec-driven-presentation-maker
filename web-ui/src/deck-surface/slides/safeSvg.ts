// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * safeSvg — a slide's SVG fragments (compose parts, the background, the defs) made into nodes
 * the surface can put into its own document, with every way into a script taken out first.
 *
 * Each fragment is parsed by `DOMParser` as `image/svg+xml`, a document that runs nothing and
 * loads nothing, and walked before `document.importNode` moves it across; it is never written
 * back to a string and read again. What is taken out:
 * - elements: `script`, `foreignObject`, `iframe`, `object`, `embed`, the animation
 *   elements that can rewrite an attribute later (`animate`, `set`, `animateTransform`,
 *   `animateMotion`), and every `<style>` (its selectors would reach the whole page the slide
 *   is put into, not only the slide; a compose part never has one); and any element outside
 *   the SVG namespace (an HTML element written with its own namespace);
 * - attributes: every `on…`; an `href` or `xlink:href` that is neither `#…` (a reference
 *   inside the slide) nor `data:image/…`;
 * - in CSS (a `style` attribute, and any attribute that holds `url(`): a `url(` to anything
 *   but `#…` or `data:`, which becomes `none`. CSS with a backslash (an escape can spell
 *   `url(` or an at-rule), an `@import`, a `url(` that is not closed, or a function that loads
 *   from a string (`image-set(`, `image(`, `cross-fade(`, `src(`; the asset sanitizer's
 *   `CSS_RESOURCE_FUNCTION`) is dropped whole: the attribute.
 *
 * An `<image>` whose data is not a base64 `data:image/` URI (a host may have shortened a long
 * string) is left empty and counted, so the stage can say how many cannot be shown.
 */

const SVG_NS = "http://www.w3.org/2000/svg"
const XLINK_NS = "http://www.w3.org/1999/xlink"

/** Elements that run a script, hold another document, rewrite an attribute later, or style the whole page. */
const DROPPED = new Set(["script", "foreignobject", "iframe", "object", "embed", "animate", "set", "animatetransform", "animatemotion", "style"])
const KEPT_LINK = /^(?:#|data:image\/)/i
const IMAGE_DATA = /^data:image\/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=\s]+$/i
const KEPT_URL = /^(?:#|data:)/i
const URL_CALL = /url\(\s*("[^"]*"|'[^']*'|[^)"'\s]*)\s*\)/gi
/** CSS functions that load from a string, no `url(` needed (`svg_sanitize.CSS_RESOURCE_FUNCTION`). */
const RESOURCE_FUNCTION = /(?<![\w-])(?:-webkit-)?(?:image-set|image|cross-fade|src)\(/i

export interface SafeSvg {
  /** `nodes[i]`: what `fragments[i]` became, imported into the target document. */
  nodes: Node[][]
  /** How many `<image>`s were left empty. */
  blankedImages: number
}

/**
 * CSS with every `url(` to outside the slide made `none`; null when it is to be dropped whole.
 */
function safeCss(css: string): string | null {
  if (css.includes("\\") || /@import/i.test(css) || RESOURCE_FUNCTION.test(css)) return null
  const cleaned = css.replace(URL_CALL, (call, target: string) => {
    const bare = target.replace(/^["']|["']$/g, "").trim()
    return KEPT_URL.test(bare) ? call : "none"
  })
  // A url( the pattern did not read (not closed, or with a space inside) still loads.
  return /url\(/i.test(cleaned.replace(URL_CALL, "")) ? null : cleaned
}

function cleanAttributes(el: Element): boolean {
  let blanked = false
  for (const attr of [...el.attributes]) {
    const name = attr.localName.toLowerCase()
    if (name.startsWith("on")) {
      el.removeAttributeNode(attr)
    } else if (name === "href") {
      if (el.localName === "image" ? !IMAGE_DATA.test(attr.value) : !KEPT_LINK.test(attr.value)) {
        if (el.localName === "image") blanked = true
        el.removeAttributeNode(attr)
      }
    } else if (name === "style" || /url\(/i.test(attr.value)) {
      const css = safeCss(attr.value)
      if (css === null) el.removeAttributeNode(attr)
      else if (css !== attr.value) attr.value = css
    }
  }
  return blanked
}

/**
 * The fragments' nodes, safe to put into `into` (the surface's document), or null when one of
 * them cannot be parsed.
 *
 * @param fragments - SVG markup, each one or more elements (a `<g>`, a `<defs>`)
 * @param into - The document the nodes are for
 */
export function safeSvg(fragments: readonly string[], into: Document = document): SafeSvg | null {
  const parser = new DOMParser()
  const nodes: Node[][] = []
  let blankedImages = 0
  for (const fragment of fragments) {
    const doc = parser.parseFromString(`<svg xmlns="${SVG_NS}" xmlns:xlink="${XLINK_NS}">${fragment}</svg>`, "image/svg+xml")
    const root = doc.documentElement
    if (root.localName !== "svg" || root.namespaceURI !== SVG_NS || doc.getElementsByTagName("parsererror").length > 0) return null
    for (const el of [...root.getElementsByTagName("*")]) {
      if (!el.isConnected) continue
      if (el.namespaceURI !== SVG_NS || DROPPED.has(el.localName.toLowerCase())) {
        el.remove()
        continue
      }
      if (cleanAttributes(el)) blankedImages++
    }
    nodes.push([...root.childNodes].map((node) => into.importNode(node, true)))
  }
  return { nodes, blankedImages }
}
