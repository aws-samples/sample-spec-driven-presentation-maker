// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The deck viewer's entry: the host (host.ts), the words in the host's language, and the view
 * (App.tsx) under one boundary. Without the bridge or `#root`, or when the view throws while
 * drawing, the document says one fixed English line: there are no words before the provider.
 */

import { Component, useSyncExternalStore, type ReactNode } from "react"
import { createRoot } from "react-dom/client"
import { NextIntlClientProvider } from "next-intl"
import { App } from "./App"
import { createHost, type Host } from "./host"
import { MESSAGES } from "./messages"
import "./view.css"

const COULD_NOT_START = "This view could not start."

class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    return this.state.failed ? <p>{COULD_NOT_START}</p> : this.props.children
  }
}

function Root({ host }: { host: Host }) {
  const { locale } = useSyncExternalStore(host.subscribe, host.getSnapshot)
  return (
    <NextIntlClientProvider locale={locale} messages={MESSAGES[locale]} timeZone={Intl.DateTimeFormat().resolvedOptions().timeZone}>
      <ErrorBoundary>
        <App host={host} />
      </ErrorBoundary>
    </NextIntlClientProvider>
  )
}

const host = createHost()
const container = document.getElementById("root")
if (!host || !container) {
  document.body.textContent = COULD_NOT_START
  console.error("sdpm deck viewer: the document has no bridge (window.sdpmBridge) or no #root")
} else {
  createRoot(container).render(<Root host={host} />)
}
