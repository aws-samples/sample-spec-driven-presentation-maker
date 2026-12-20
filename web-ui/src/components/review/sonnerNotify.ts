// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * A surface notice shown as a sonner toast (the app's <Toaster>), for the comment tool on a
 * page that has no deck surface to show it in: the style page. The deck page shows the same
 * notice inside the surface.
 */

import { toast } from "sonner"
import type { Notify } from "@/deck-surface"

export const sonnerNotify: Notify = ({ kind, text, action, duration, onClose }) => {
  // Once, whatever takes the toast away: its time, a swipe, or the function returned here.
  let open = true
  const closed = () => {
    if (!open) return
    open = false
    onClose?.()
  }
  const show = kind === "error" ? toast.error : kind === "success" ? toast.success : toast
  const id = show(text, {
    duration: duration ?? (kind === "error" ? Infinity : undefined),
    action: action ? { label: action.label, onClick: () => action.run() } : undefined,
    onDismiss: closed,
    onAutoClose: closed,
  })
  return () => {
    toast.dismiss(id)
    closed()
  }
}
