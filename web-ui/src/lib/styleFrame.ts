// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The Content-Security-Policy of every frame that shows a style's HTML (the style cards and
 * previews of the styles page, the deck page's Art direction tab and the chat's style picker).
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
 * a doctype the document starts with (so the style keeps its rendering mode).
 */
export function styleFrameDoc(doc: string): string {
  const m = LEADING_DOCTYPE.exec(doc)
  const at = m ? m[0].length : 0
  return doc.slice(0, at) + STYLE_FRAME_META + doc.slice(at)
}
