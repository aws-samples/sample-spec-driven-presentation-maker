// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * AuthProvider (Cloud) with the real react-oidc-context provider and AutoSignin over a stub
 * UserManager: renewing the token before a run (useAuth.accessTokenForRun) keeps the signed-in
 * page mounted, and a failed renewal starts the run with the current token without signing
 * the user out or redirecting.
 */

import { useEffect } from "react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, fireEvent, render, screen } from "@testing-library/react"

type Listener = (user: unknown) => void

const um = vi.hoisted(() => ({
  loaded: new Set<(user: unknown) => void>(),
  user: { access_token: "at", expires_in: 600, expired: false, profile: { sub: "u1" } },
  getUser: vi.fn(),
  signinSilent: vi.fn(),
  signinRedirect: vi.fn(),
  removeUser: vi.fn(),
}))

vi.mock("@/lib/mode", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/mode")>()), IS_LOCAL: false }))
vi.mock("@/lib/auth", () => ({
  createCognitoAuthConfig: async () => ({ authority: "https://idp.test", client_id: "c1", redirect_uri: "http://localhost:3000" }),
}))
vi.mock("oidc-client-ts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("oidc-client-ts")>()),
  UserManager: class {
    settings = {}
    events = {
      addUserLoaded: (cb: Listener) => um.loaded.add(cb),
      removeUserLoaded: (cb: Listener) => um.loaded.delete(cb),
      addUserUnloaded: () => {}, removeUserUnloaded: () => {},
      addUserSignedOut: () => {}, removeUserSignedOut: () => {},
      addSilentRenewError: () => {}, removeSilentRenewError: () => {},
    }
    getUser = um.getUser
    signinSilent = um.signinSilent
    signinRedirect = um.signinRedirect
    removeUser = um.removeUser
  },
}))

import { AuthProvider } from "./AuthProvider"
import { useAuth } from "@/hooks/useAuth"

let mounts = 0
const tokens: (string | undefined)[] = []

function Probe() {
  const auth = useAuth()
  useEffect(() => { mounts += 1 }, [])
  const run = async () => { tokens.push(await auth.accessTokenForRun()) }
  return <button onClick={run}>{`run with ${auth.user?.access_token}`}</button>
}

async function renderSignedIn() {
  render(<AuthProvider><Probe /></AuthProvider>)
  await screen.findByRole("button", { name: "run with at" })
}

beforeEach(() => {
  vi.clearAllMocks()
  um.loaded.clear()
  um.getUser.mockResolvedValue(um.user)
  um.signinRedirect.mockResolvedValue(undefined)
  um.removeUser.mockResolvedValue(undefined)
  mounts = 0
  tokens.length = 0
})

describe("AuthProvider (Cloud) token renewal before a run", () => {
  it("keeps the page mounted while it renews and starts with the renewed token", async () => {
    await renderSignedIn()
    let finish!: (user: unknown) => void
    um.signinSilent.mockReturnValueOnce(new Promise((resolve) => { finish = resolve }))

    await act(async () => { fireEvent.click(screen.getByRole("button")) })
    expect(um.signinSilent).toHaveBeenCalledTimes(1)
    expect(screen.queryByText("Signing in...")).toBeNull()
    expect(screen.getByRole("button", { name: "run with at" })).toBeTruthy()

    const renewed = { ...um.user, access_token: "renewed", expires_in: 3600 }
    await act(async () => {
      um.loaded.forEach((cb) => cb(renewed))
      finish(renewed)
    })
    expect(tokens).toEqual(["renewed"])
    expect(screen.getByRole("button", { name: "run with renewed" })).toBeTruthy()
    expect(mounts).toBe(1)
  })

  it("starts with the current token when the renewal fails, without signing out or redirecting", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {})
    await renderSignedIn()
    um.signinSilent.mockRejectedValueOnce(new Error("invalid_grant"))

    await act(async () => { fireEvent.click(screen.getByRole("button")) })
    expect(tokens).toEqual(["at"])
    expect(um.removeUser).not.toHaveBeenCalled()
    expect(um.signinRedirect).not.toHaveBeenCalled()
    expect(screen.queryByText("Signing in...")).toBeNull()
    expect(mounts).toBe(1)
    warn.mockRestore()
  })
})
