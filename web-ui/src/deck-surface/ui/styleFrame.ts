// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Content-Security-Policy of every frame that shows a style's HTML: the deck surface's
 * (`ScaledFrame`: the Art direction tab's gallery, a style's preview and the deck's own art
 * direction, on the Web UI's deck page and in the MCP Apps deck viewer) and the Web UI's own
 * (`components/StyleSlidePreview.tsx`: the styles page and the chat's style picker).
 *
 * It has no React in it: the Web UI imports it from `@/deck-surface`, the e2e tests from here.
 *
 * A style frame is a `srcdoc` frame, and a `srcdoc` document runs under the policy of the page
 * around it, which names only `frame-src`. So the frame's document carries a policy of its
 * own, as a `<meta>` before the style's first character. A policy can be added to but never
 * loosened, so nothing the style holds undoes it: no script and no request of any kind
 * (styles inline, images and fonts as `data:` only), no `<base>`, no form.
 */

/**
 * The `style-frame` entry of sdpm/sdpm/engine/html/outer_page_csp.json, which the MCP Apps
 * views use for their style frames too. src/test/style-frame-policy.test.ts holds the two equal.
 */
export const STYLE_FRAME_POLICY =
  "default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'"

const STYLE_FRAME_META = `<meta http-equiv="Content-Security-Policy" content="${STYLE_FRAME_POLICY}">`

/**
 * Only what an HTML parser skips before a doctype, and the doctype token itself (it ends at
 * the first `>`). A document that starts with anything else gets the policy first.
 */
const LEADING_DOCTYPE = /^[\t\n\f\r ]*<!doctype[^>]*>/i

/**
 * `doc` with the style frames' policy put first: before every character of the style, after
 * a doctype the document starts with (so the style keeps its rendering mode). A document that
 * already has the policy there is returned as it is, so a document built with it (a Web UI
 * cover) and drawn by `ScaledFrame` carries it once.
 */
export function styleFrameDoc(doc: string): string {
  const m = LEADING_DOCTYPE.exec(doc)
  const at = m ? m[0].length : 0
  if (doc.startsWith(STYLE_FRAME_META, at)) return doc
  return doc.slice(0, at) + STYLE_FRAME_META + doc.slice(at)
}
