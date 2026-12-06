// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

import { useAuth as useOidcAuth } from "react-oidc-context"
import { useCallback, useContext, useEffect, useState } from "react"
import { WebStorageStateStore } from "oidc-client-ts"
import { createCognitoAuthConfig } from "@/lib/auth"
import { UserManagerContext } from "@/components/auth/UserManagerContext"
import { IS_LOCAL } from "@/lib/mode"

interface CognitoAuthConfig {
  authority?: string
  client_id?: string
  redirect_uri?: string
  post_logout_redirect_uri?: string
  response_type?: string
  scope?: string
  automaticSilentRenew?: boolean
  userStore?: WebStorageStateStore
}

/**
 * A run starts with a token that has at least this many seconds left. The agent uses the
 * token a run starts with until the run ends (the longest seen took 33 minutes), while
 * the browser renews it only a minute before it expires (60-minute tokens).
 */
const RUN_TOKEN_MIN_LEFT_S = 45 * 60

const LOCAL_AUTH = {
  isAuthenticated: true,
  user: { id_token: "local", access_token: "local", profile: { sub: "local-user" } },
  signIn: () => {},
  signOut: () => {},
  isLoading: false,
  error: null,
  token: "local",
  accessTokenForRun: (): string | undefined | Promise<string | undefined> => "local",
}

/**
 * Wrapper that always calls useOidcAuth (satisfying rules-of-hooks)
 * but catches throws when OidcAuthProvider is absent (local mode).
 */
function useSafeOidcAuth(): ReturnType<typeof useOidcAuth> | undefined {
  try {
    return useOidcAuth()
  } catch {
    return undefined
  }
}

export function useAuth() {
  // useOidcAuth() must be called unconditionally (React rules of hooks).
  // In local mode OidcAuthProvider is absent; the hook may throw, so we
  // wrap it in a helper that catches and returns undefined.
  const oidcAuth = useSafeOidcAuth()
  const userManager = useContext(UserManagerContext)

  const [authConfig, setAuthConfig] = useState<CognitoAuthConfig | null>(null)

  useEffect(() => {
    if (IS_LOCAL) return
    createCognitoAuthConfig()
      .then(setAuthConfig)
      .catch(e => console.error("Failed to load auth configuration for signOut:", e))
  }, [])

  const user = oidcAuth?.user
  /**
   * The access token to start a run with: the current one, or, with fewer than 45 minutes
   * left, a promise of a renewed one (UserManager.signinSilent, with the refresh token; its
   * UserLoaded event updates `user`). When the renewal fails the promise gives the current
   * token. The UserManager is called directly so the auth state stays as it is
   * (UserManagerContext).
   */
  const accessTokenForRun = useCallback((): string | undefined | Promise<string | undefined> => {
    const current = user?.access_token
    const left = user?.expires_in
    if (!current || !userManager || left === undefined || left >= RUN_TOKEN_MIN_LEFT_S) return current
    return userManager.signinSilent()
      .then((renewed) => renewed?.access_token ?? current)
      .catch((e: unknown) => {
        console.warn("Could not renew the access token before the run:", e)
        return current
      })
  }, [user, userManager])

  // Local mode: always return mock auth
  if (IS_LOCAL || !oidcAuth) {
    return LOCAL_AUTH
  }

  return {
    isAuthenticated: oidcAuth.isAuthenticated,
    user: oidcAuth.user,
    signIn: oidcAuth.signinRedirect,
    signOut: () => {
      const clientId = authConfig?.client_id || process.env.NEXT_PUBLIC_COGNITO_CLIENT_ID || ""
      const logoutUri =
        authConfig?.redirect_uri ||
        process.env.NEXT_PUBLIC_COGNITO_REDIRECT_URI ||
        "http://localhost:3000"

      oidcAuth!.signoutRedirect({
        extraQueryParams: {
          client_id: clientId,
          logout_uri: logoutUri,
        },
      })
    },
    isLoading: oidcAuth.isLoading,
    error: oidcAuth.error,
    token: oidcAuth.user?.id_token,
    accessTokenForRun,
  }
}
