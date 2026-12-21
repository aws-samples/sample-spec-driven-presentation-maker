// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * PanelBoundary — wraps the panels alone (design §7): a panel that throws while it is drawn
 * leaves "Something went wrong while showing this" and Reload in its place, while the header
 * (the title, the tabs, the operations, the outer part's controls) and the notices outside it
 * go on. Reload draws the panels again and asks the outer part to read the deck again
 * (`onRetry`) when it can. Another deck (`resetKey` changed) draws them again by itself: the
 * fault belonged to the deck that was shown. React reports the error to the console itself.
 */

"use client"

import { Component, Fragment, type ReactNode } from "react"
import { useTranslations } from "next-intl"
import { ReloadButton } from "@/deck-surface/states/ReadState"

interface PanelBoundaryProps {
  children: ReactNode
  onRetry?(): void
  /** What the panels show (the deck's id); a change while failed draws them again. */
  resetKey?: string | null
}
interface PanelBoundaryState { failed: boolean; generation: number; key: string | null }

export class PanelBoundary extends Component<PanelBoundaryProps, PanelBoundaryState> {
  state: PanelBoundaryState = { failed: false, generation: 0, key: this.props.resetKey ?? null }

  static getDerivedStateFromProps(props: PanelBoundaryProps, state: PanelBoundaryState): Partial<PanelBoundaryState> | null {
    const key = props.resetKey ?? null
    if (key === state.key) return null
    return state.failed ? { failed: false, generation: state.generation + 1, key } : { key }
  }

  static getDerivedStateFromError(): Partial<PanelBoundaryState> {
    return { failed: true }
  }

  private reload = () => {
    this.setState(({ generation }) => ({ failed: false, generation: generation + 1 }))
    this.props.onRetry?.()
  }

  render() {
    if (this.state.failed) return <PanelFailed onReload={this.reload} />
    return <Fragment key={this.state.generation}>{this.props.children}</Fragment>
  }
}

function PanelFailed({ onReload }: { onReload(): void }) {
  const t = useTranslations("deckSurface.states")
  return (
    <div role="alert" data-surface="panel-failed" className="flex min-h-64 flex-1 flex-col items-center justify-center gap-3 px-6 py-16 text-center">
      <p className="text-sm text-foreground">{t("panelFailed")}</p>
      <ReloadButton onClick={onReload} />
    </div>
  )
}
