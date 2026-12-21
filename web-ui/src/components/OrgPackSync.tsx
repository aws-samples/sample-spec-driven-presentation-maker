// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

import { useEffect } from "react"
import { useAuth } from "@/hooks/useAuth"
import { useColorTheme } from "@/components/AppearanceProvider"
import { fetchOrgPack } from "@/services/orgPackService"

/**
 * Asks for the organisation pack once per sign-in token and hands it to the colour themes
 * (AppearanceProvider sits above the sign-in and has no token). The same call reaches
 * `GET /org-pack` in Cloud and `GET /api/org-pack` in Local. When it fails, the pack is marked
 * unknown and the themes kept from the last answer stay.
 */
export function OrgPackSync() {
  const { token } = useAuth()
  const { applyOrgPack, orgPackFailed } = useColorTheme()

  useEffect(() => {
    if (!token) return
    let live = true
    fetchOrgPack(token)
      .then((view) => {
        if (!live) return
        if (view) applyOrgPack(view)
        else orgPackFailed()
      })
      .catch((error: unknown) => {
        console.warn("The organisation pack could not be read:", error)
        if (live) orgPackFailed()
      })
    return () => {
      live = false
    }
  }, [token, applyOrgPack, orgPackFailed])

  return null
}
