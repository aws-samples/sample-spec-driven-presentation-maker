// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * When text is long enough to become a snippet instead of going into the chat input.
 * Shared by the long-paste rule (FileDropZone) and prompt presets chosen from the `/` picker.
 */

/** Text longer than this many characters (`text.length`) becomes a snippet. */
export const LONG_TEXT_CHARS = 200

/** Whether `text` is longer than `LONG_TEXT_CHARS`. */
export function isLongText(text: string): boolean {
  return text.length > LONG_TEXT_CHARS
}
