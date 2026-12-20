// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * safeSvg takes out every way into a script, and every reference outside the slide, before a
 * slide's SVG reaches the surface's document; what a compose part is made of stays.
 */

import { afterEach, describe, expect, it } from "vitest"
import { safeSvg } from "./safeSvg"

const SVG = "http://www.w3.org/2000/svg"
const PNG = "data:image/png;base64,iVBORw0KGgo="

/** The one fragment, safe, as an element of a <svg> in this document. */
function clean(fragment: string): SVGSVGElement {
  const result = safeSvg([fragment])
  expect(result).not.toBeNull()
  const svg = document.createElementNS(SVG, "svg")
  svg.append(...result!.nodes[0])
  return svg
}

describe("safeSvg", () => {
  afterEach(() => { delete (window as unknown as { pwned?: unknown }).pwned })

  it("keeps a compose part as it is, in the SVG namespace of this document", () => {
    const part = `<g xmlns="${SVG}" id="id3" class="TextShape"><rect x="1" y="2" width="3" height="4" fill="url(#grad)"/>`
      + `<text x="0" y="10" style="font-size:12px;fill:#123456">Hello</text><use xlink:href="#bullet"/></g>`
    const svg = clean(part)
    const g = svg.firstElementChild!
    expect(g.namespaceURI).toBe(SVG)
    expect(g.ownerDocument).toBe(document)
    expect(g.getAttribute("id")).toBe("id3")
    expect(svg.querySelector("rect")!.getAttribute("fill")).toBe("url(#grad)")
    expect(svg.querySelector("text")!.getAttribute("style")).toBe("font-size:12px;fill:#123456")
    expect(svg.querySelector("text")!.textContent).toBe("Hello")
    expect(svg.querySelector("use")!.getAttributeNS("http://www.w3.org/1999/xlink", "href")).toBe("#bullet")
  })

  it("gives the nodes of each fragment apart", () => {
    const result = safeSvg(["<g id='a'/>", "<g id='b'/><g id='c'/>"])!
    expect(result.nodes.map((nodes) => nodes.map((n) => (n as Element).id))).toEqual([["a"], ["b", "c"]])
  })

  it.each(["script", "foreignObject", "iframe", "object", "embed", "animate", "set", "animateTransform", "animateMotion"])(
    "drops <%s>",
    (name) => {
      const svg = clean(`<g><${name} attributeName="href" to="javascript:alert(1)"><rect/></${name}><circle/></g>`)
      expect(svg.getElementsByTagName(name)).toHaveLength(0)
      expect(svg.querySelector("rect")).toBeNull()
      expect(svg.querySelector("circle")).not.toBeNull()
    },
  )

  it("drops an element of another namespace", () => {
    const svg = clean('<g><h:img xmlns:h="http://www.w3.org/1999/xhtml" src="x" onerror="window.pwned=1"/><h:meta xmlns:h="http://www.w3.org/1999/xhtml" http-equiv="refresh" content="0;url=https://example.com"/><rect/></g>')
    expect(svg.querySelectorAll("*").length).toBe(2)
    expect(svg.querySelector("rect")).not.toBeNull()
  })

  it("drops every on… attribute", () => {
    const svg = clean('<g onload="window.pwned=1" ONCLICK="x" onmouseover="x"><rect onfocusin="x" width="2"/></g>')
    expect([...svg.querySelectorAll("*")].flatMap((el) => [...el.attributes].map((a) => a.name))).toEqual(["width"])
  })

  it("keeps only #… and data:image/ links", () => {
    const svg = clean(
      '<g><a href="javascript:alert(1)"><rect/></a><a xlink:href="https://example.com"><rect/></a>'
      + `<use href="#keep"/><use xlink:href="${PNG}"/><use href=" #space"/><use href="data:text/html,x"/></g>`,
    )
    const links = [...svg.querySelectorAll("a, use")].map((el) => el.getAttribute("href") ?? el.getAttributeNS("http://www.w3.org/1999/xlink", "href"))
    expect(links).toEqual([null, null, "#keep", PNG, null, null])
  })

  it("leaves an image that is not base64 data empty, and counts it", () => {
    const result = safeSvg([
      `<g><image href="${PNG}"/><image xlink:href="https://example.com/a.png"/><image href="data:image/png;base64,[redacted]"/></g>`,
      `<image xlink:href="data:image/png,raw"/><image/>`,
    ])!
    expect(result.blankedImages).toBe(3)
    const images = result.nodes.flat().flatMap((n) => (n as Element).localName === "image" ? [n as Element] : [...(n as Element).querySelectorAll("image")])
    expect(images.map((el) => el.getAttribute("href") ?? el.getAttributeNS("http://www.w3.org/1999/xlink", "href"))).toEqual([PNG, null, null, null, null])
  })

  it("lets CSS point only inside the slide or at data", () => {
    const svg = clean(
      '<g><rect style="fill:url(https://example.com/x.svg#p);stroke:red"/><rect style="fill:url(\'#ok\')"/>'
      + `<rect style="background:url(&quot;${PNG}&quot;)"/><rect filter="url(https://example.com/f.svg#f)"/></g>`,
    )
    const rects = [...svg.querySelectorAll("rect")]
    expect(rects[0].getAttribute("style")).toBe("fill:none;stroke:red")
    expect(rects[1].getAttribute("style")).toBe("fill:url('#ok')")
    expect(rects[2].getAttribute("style")).toBe(`background:url("${PNG}")`)
    expect(rects[3].getAttribute("filter")).toBe("none")
  })

  it("drops CSS it cannot read safely: an escape, or a url( left open", () => {
    const svg = clean('<g><rect style="fill:u\\72l(https://example.com/x)"/><rect style="fill:url(https://example.com/x"/><rect style="fill:red"/></g>')
    expect([...svg.querySelectorAll("rect")].map((el) => el.getAttribute("style"))).toEqual([null, null, "fill:red"])
  })

  it.each([
    ["a rule that would reach the whole page", "body{display:none}"],
    ["only harmless rules", "rect{fill:red}"],
    ["@import", '@import "https://example.com/x.css"; rect{fill:red}'],
    ["an escaped at-rule", '@\\69mport "https://example.com/x.css";'],
  ])("drops a <style>: %s", (_what, css) => {
    const svg = clean(`<g><style>${css.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</style><rect/></g>`)
    expect(svg.querySelector("style")).toBeNull()
    expect(svg.querySelector("rect")).not.toBeNull()
  })

  it.each([
    ["image-set", 'background:image-set("https://example.com/x.png" 1x)'],
    ["-webkit-image-set", "background:-webkit-image-set('https://example.com/x.png' 1x)"],
    ["image", 'background:image("https://example.com/x.png")'],
    ["cross-fade", 'background:cross-fade("https://example.com/x.png", red)'],
  ])("drops CSS that loads from a string: %s", (_what, css) => {
    const svg = clean(`<g><rect style="${css.replace(/"/g, "&quot;")}"/><rect style="fill:red"/></g>`)
    expect([...svg.querySelectorAll("rect")].map((el) => el.getAttribute("style"))).toEqual([null, "fill:red"])
  })

  it("is null when a fragment does not parse", () => {
    expect(safeSvg(["<g>", "<rect/>"])).toBeNull()
    expect(safeSvg(["<g/></svg><script>window.pwned=1</script><svg>"])).toBeNull()
    expect(safeSvg(["<g/>&nbsp;"])).toBeNull()
  })

  it("runs nothing while it parses or when the nodes are put into the page", () => {
    const result = safeSvg(['<g><image href="x" onerror="window.pwned=1"/><script>window.pwned=2</script><rect onload="window.pwned=3"/></g>'])!
    const svg = document.createElementNS(SVG, "svg")
    svg.append(...result.nodes[0])
    document.body.append(svg)
    expect((window as unknown as { pwned?: unknown }).pwned).toBeUndefined()
    expect(svg.outerHTML).not.toMatch(/on\w+=|script/i)
    svg.remove()
  })
})
