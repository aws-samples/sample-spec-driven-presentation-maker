// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/** The guide name rule, as sdpm.knowledge.reference.is_guide_name states it. */

/**
 * Whether `name` names one guide: a single path component with no `.` anywhere.
 *
 * Stricter than a style name, which admits `acme.v2`, and looser than the local style
 * route's `[a-zA-Z0-9_-]+`, which would refuse `社内標準`. A guide name is also the key a
 * caller passes back from a listing, so it carries no separator and no dot.
 */
const SEPARATORS = /[./\\]/
const DRIVE = /^[A-Za-z]:/

/** The same rule as sdpm.knowledge.reference.is_guide_name — neither side stricter. */
export function isGuideName(name: unknown): name is string {
  return (
    typeof name === "string" &&
    name.length > 0 &&
    // Characters, as Python's `len` counts them. `.length` counts UTF-16 units, so it halved
    // the budget for any name past the BMP and refused a 100-character Japanese or emoji name
    // that `is_guide_name` accepts.
    [...name].length <= 100 &&
    name.trim() === name &&
    !SEPARATORS.test(name) &&
    !DRIVE.test(name) &&
    // eslint-disable-next-line no-control-regex
    !/[\x00-\x1f\x7f]/.test(name)
  )
}

/**
 * The names a guide of the user's own cannot take, as
 * sdpm.knowledge.reference.RESERVED_GUIDES lists them.
 *
 * The deck and slide formats, and the checks — what every role document says a guide of the
 * user's own does not override. `build_collection` refuses one from any source but the
 * bundled group, so a file written under one of these names is reported `reserved-name` and
 * never read. Refusing it here means the author hears it while they can still pick another
 * name, instead of writing a file that silently does nothing.
 *
 * Kept in step with the Python tuple by tests/test_guide_meta.py.
 */
export const RESERVED_GUIDES = [
  "deck-json-spec",
  "slide-html-spec",
  "slide-json-spec",
  "verify",
] as const

/** Whether `name` is one of the reserved names. */
export function isReservedGuideName(name: string): boolean {
  return (RESERVED_GUIDES as readonly string[]).includes(name)
}
