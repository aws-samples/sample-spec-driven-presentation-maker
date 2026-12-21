// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Layout for authenticated routes — wraps children with AuthProvider, and asks for the
 * organisation pack once signed in (OrgPackSync).
 */

import { AuthProvider } from "@/components/auth/AuthProvider"
import { ErrorBoundary } from "@/components/ErrorBoundary"
import { OrgPackSync } from "@/components/OrgPackSync"

export default function AuthenticatedLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <ErrorBoundary label="The app">
      <AuthProvider>
        <OrgPackSync />
        {children}
      </AuthProvider>
    </ErrorBoundary>
  )
}
