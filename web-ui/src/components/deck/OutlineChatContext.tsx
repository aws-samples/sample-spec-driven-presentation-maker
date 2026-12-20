// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

"use client"

import { createContext, useContext } from "react"

export interface OutlineChatBridge {
  isLoading: boolean
  /** Resolves true once the message is in the chat, false when the chat refused it. */
  sendMessage: (text: string, options?: { displayContent?: string }) => Promise<boolean>
}

const defaultBridge: OutlineChatBridge = {
  isLoading: false,
  sendMessage: async () => false,
}

export const OutlineChatContext = createContext<OutlineChatBridge>(defaultBridge)

export function useOutlineChat(): OutlineChatBridge {
  return useContext(OutlineChatContext)
}
