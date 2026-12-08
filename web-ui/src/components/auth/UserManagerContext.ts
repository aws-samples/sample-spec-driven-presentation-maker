// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

import { createContext } from "react"
import type { UserManager } from "oidc-client-ts"

/**
 * The oidc-client-ts UserManager behind the OIDC provider (Cloud mode; null in Local mode).
 * useAuth renews the token through it directly: react-oidc-context's own signinSilent marks
 * the whole auth state as loading while it runs, and on failure sets the auth error, which
 * AutoSignin answers with a sign-in redirect.
 */
export const UserManagerContext = createContext<UserManager | null>(null)
