// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * AutosizeTextarea — react-textarea-autosize, with a name on the textarea it measures with.
 *
 * The library sizes a field by copying its text into one hidden `<textarea>` it appends to
 * `document.body` on the first measurement and keeps there. That node has neither `id` nor
 * `name`, so Chrome reports a FormEmptyIdAndNameAttributesForInputError issue for it. The name
 * is set in the same task as the measurement that creates it (`onHeightChange` runs right
 * after it), before Chrome looks at the page's form fields.
 */

"use client"

import { forwardRef } from "react"
import TextareaAutosize, { type TextareaAutosizeProps } from "react-textarea-autosize"

export const MEASURE_NAME = "textarea-autosize-measure"

function nameMeasuringNode() {
  const nodes = document.body.querySelectorAll<HTMLTextAreaElement>(
    ':scope > textarea[aria-hidden="true"][tabindex="-1"]:not([name])',
  )
  nodes.forEach((node) => { node.name = MEASURE_NAME })
}

export const AutosizeTextarea = forwardRef<HTMLTextAreaElement, TextareaAutosizeProps>(
  function AutosizeTextarea({ onHeightChange, ...props }, ref) {
    return (
      <TextareaAutosize
        ref={ref}
        {...props}
        onHeightChange={(height, meta) => {
          nameMeasuringNode()
          onHeightChange?.(height, meta)
        }}
      />
    )
  },
)
