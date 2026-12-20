// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Decks page — Orchestrator for list view and workspace view.
 *
 * Uses URL hash (#deckId) to switch between list and workspace without
 * requiring dynamic routes (compatible with Next.js static export).
 *
 * State management is delegated to custom hooks:
 * - useDeckList: deck list fetching, search, favorites, actions
 * - useWorkspace: active deck, polling, hash routing, chat state
 *
 * Rendering is delegated to:
 * - AppShell: header chrome
 * - DeckListView: deck list with search, tabs, card grid
 * - SlideCarousel + DeckActions: workspace slide preview
 * - ChatPanelShell: persistent right-side chat panel
 */

"use client"

import { useState, useRef, useCallback, useEffect, useLayoutEffect, useMemo } from "react"
import { useAuth } from "@/hooks/useAuth"
import { AppShell } from "@/components/AppShell"
import { DeckListView, visibleDecks } from "@/components/deck/DeckListView"
import { SlideCarousel } from "@/components/deck/SlideCarousel"
import { DeckActions } from "@/components/deck/DeckActions"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { ChatPanelShell, type ChatLayout } from "@/components/chat/ChatPanelShell"
import { DeckFormatProvider } from "@/components/chat/DeckFormatContext"
import { ChatPanelHandle } from "@/components/chat/ChatPanel"
import { updateVisibility } from "@/services/deckService"
import { useIsMobile } from "@/hooks/UseMobile"
import { useSwipe } from "@/hooks/useSwipe"
import { useDeckList } from "@/hooks/useDeckList"
import { useDeckSelection } from "@/hooks/useDeckSelection"
import { toast } from "sonner"
import { useWorkspace } from "@/hooks/useWorkspace"
import { Plus, MessageSquare, Image as ImageIcon, Star } from "lucide-react"
import { useTranslations } from "next-intl"
import { IS_LOCAL, CloudOnly } from "@/lib/mode"
import { buildToken } from "@/lib/slashToken"
import { OutlineChatContext } from "@/components/deck/OutlineChatContext"
import { useDeckSurfacePorts } from "@/components/deck/useDeckSurfacePorts"
import { ReviewProvider, unseenNotify, type NoticeHandle, type Notify } from "@/deck-surface"

export default function DecksPage() {
  const t = useTranslations("decksPage")
  const auth = useAuth()
  const isMobile = useIsMobile()
  const idToken = auth.user?.id_token

  /* ── Workspace state (hash routing, deck polling, chat) ── */
  const ws = useWorkspace(idToken, auth.isAuthenticated)

  /* ── List state (decks, search, favorites, actions) ── */
  const list = useDeckList(idToken, auth.isAuthenticated, ws.activeDeckId)

  /* ── Multi-select (bulk delete) — owner tab only, list view only ── */
  const selectableIds = useMemo(
    () => visibleDecks(list.tabDecks, list.searchQuery).map((d) => d.deckId),
    [list.tabDecks, list.searchQuery],
  )
  const selectionEnabled = ws.activeDeckId === null && list.activeListTab === "mine"
    && (IS_LOCAL || list.searchQuery.length < 2)
  const selection = useDeckSelection(selectableIds, selectionEnabled)
  const deckSelection = useMemo(() => ({
    selectionMode: selection.selectionMode,
    selectedIds: selection.selectedIds,
    enter: selection.enter,
    exit: selection.exit,
    toggle: selection.toggle,
    selectAll: selection.selectAll,
    onDeleteSelected: () => list.requestBulkDelete([...selection.selectedIds]),
    progress: list.bulkProgress,
  }), [selection, list.requestBulkDelete, list.bulkProgress])
  const handleConfirmBulkDelete = useCallback(async () => {
    selection.enter() // keep the bar (progress) up while selected cards disappear
    const { failed } = await list.confirmBulkDelete()
    if (failed > 0) toast.error(t("bulkDeleteFailed", { count: failed }))
    selection.exit()
  }, [list.confirmBulkDelete, selection.enter, selection.exit, t])

  /* ── Local UI state ── */
  const [mounted, setMounted] = useState(false)
  useEffect(() => { setMounted(true) }, [])
  const [fabOpen, setFabOpen] = useState(false)
  const [activeTab, setActiveTab] = useState<"chat" | "preview">("chat")
  const [workflowPhase, setWorkflowPhase] = useState<string | null>(null)
  const chatRef = useRef<ChatPanelHandle>(null)
  const [agentIsLoading, setAgentIsLoading] = useState(false)
  const outlineChatBridge = useMemo(() => ({
    isLoading: agentIsLoading,
    sendMessage: (text: string, options?: { displayContent?: string }) =>
      chatRef.current?.sendMessage(text, options) ?? Promise.resolve(false),
  }), [agentIsLoading])
  // Home screen: a blank chat is the composer at the top (stage); once it has messages the
  // conversation fills the first screenful and the deck list follows below it (center).
  // Starts as the stage, the shell's own first layout on the home screen, so the prerendered
  // page already lays out the home screen (no deck-screen frame or New Deck until hydration).
  const [chatLayout, setChatLayout] = useState<ChatLayout>("stage")
  const pageLayout: ChatLayout = ws.isWorkspace ? "sheet" : chatLayout
  const focusComposer = useCallback(() => chatRef.current?.focus(), [])
  const openChatSheet = useCallback(() => ws.setChatOpen(true), [ws])
  const mainRef = useRef<HTMLElement>(null)
  const scrollToDecks = useCallback(() => mainRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), [])
  // The page that opens beside the chat as it leaves the centre fades in after the move starts.
  const [pageEnter, setPageEnter] = useState(false)
  const prevPageLayoutRef = useRef(pageLayout)
  useLayoutEffect(() => {
    const prev = prevPageLayoutRef.current
    prevPageLayoutRef.current = pageLayout
    if (prev !== "center" || pageLayout !== "sheet") return
    setPageEnter(true)
    const timer = setTimeout(() => setPageEnter(false), 1200)
    return () => clearTimeout(timer)
  }, [pageLayout])
  // Phones show a deck's chat and preview as two tabs; the side sheet never opens there.
  const mobileTabs = isMobile && ws.isWorkspace && ws.canChat
  // The chat tab's sheet starts below the tab bar.
  const tabBarRef = useRef<HTMLDivElement>(null)
  const [tabBarBottom, setTabBarBottom] = useState(96)
  useLayoutEffect(() => {
    const el = tabBarRef.current
    if (!mobileTabs || !el) return
    const measure = () => setTabBarBottom(Math.round(el.getBoundingClientRect().bottom))
    measure()
    window.addEventListener("resize", measure)
    return () => window.removeEventListener("resize", measure)
  }, [mobileTabs])
  const swipeRef = useSwipe(
    () => setActiveTab("preview"),
    () => setActiveTab("chat"),
  )
  // The chat tab is the persistent shell over the page, so it takes its own swipe.
  const chatSwipeRef = useSwipe(() => setActiveTab("preview"), () => {})

  /* ── Comment tool: one state for the preview and the chat ── */
  const reviewDeckId = ws.isWorkspace ? (ws.isNew ? (ws.createdDeckId ?? null) : ws.activeDeckId) : null
  const deckSlides = ws.deck?.slides
  const reviewSlugs = useMemo(
    () => (deckSlides ?? []).filter((s) => s.previewUrl || s.composeUrl).map((s) => s.slug),
    [deckSlides],
  )
  const { setChatOpen } = ws
  const openReviewChat = useCallback(() => setChatOpen(true), [setChatOpen])
  // What the deck surface may do here: a port that is not passed is a function that is not shown.
  const surfacePorts = useDeckSurfacePorts({
    deckId: ws.deck ? reviewDeckId : null,
    canChat: ws.isWorkspace && ws.canChat,
    isMobile,
    idToken: idToken ?? "",
    chatRef,
  })
  // The surface's notice lives in the preview (SlideCarousel); the comment tool's state sits
  // above it, with the chat, so it reaches the notice through this handle.
  const surfaceNotice = useRef<NoticeHandle>(null)
  const notifyInSurface = useCallback<Notify>((notice) => (surfaceNotice.current?.notify ?? unseenNotify)(notice), [])

  /** Handle inline style selection — insert a `@style:<name>` token into chat input. */
  const handleStyleSelect = useCallback((name: string) => {
    chatRef.current?.insertAtCursor(buildToken({ kind: "style", name }))
  }, [])

  /** Handle inline template selection — insert a `@template:<name>` token into chat input. */
  const handleTemplateSelect = useCallback((name: string) => {
    chatRef.current?.insertAtCursor(buildToken({ kind: "template", name }))
  }, [])

  /* ── Render ── */
  return (
    <OutlineChatContext.Provider value={outlineChatBridge}>
    <ReviewProvider
      deckId={reviewDeckId}
      slugs={reviewSlugs}
      slideSize={ws.deck?.slideSize}
      enabled={!!ws.deck && ws.isWorkspace}
      agentBusy={agentIsLoading}
      openChat={openReviewChat}
      createRequest={surfacePorts.submitComments}
      storage={surfacePorts.storage}
      notify={notifyInSurface}
    >
    <AppShell
      deckName={ws.isWorkspace && ws.deck ? ws.deck.name : undefined}
      onBack={ws.isWorkspace ? ws.navigateToList : undefined}
      onNavDecks={pageLayout === "center" ? scrollToDecks : undefined}
    >
      <div className={
        pageLayout === "stage" ? "flex-1 overflow-y-auto relative flex flex-col"
          : pageLayout === "center" ? "flex-1 overflow-y-auto relative flex flex-col"
            : "flex-1 overflow-hidden relative sm:flex"
      }>
        <main
          ref={mainRef}
          className={
            pageLayout === "sheet" ? `h-full overflow-y-auto flex-1 min-w-0 ${pageEnter ? "page-enter" : ""}`
              : "flex-none min-w-0"
          }
        >
          {ws.isWorkspace ? (
            <>
              {/* Mobile tab bar */}
              {mobileTabs && (
                <div ref={tabBarRef} className="flex border-b border-border">
                  <button
                    onClick={() => setActiveTab("chat")}
                    className={`flex-1 flex items-center justify-center gap-1.5 py-3 text-xs font-medium transition-colors ${
                      activeTab === "chat" ? "text-foreground border-b-2 border-here" : "text-foreground-muted"
                    }`}
                  >
                    <MessageSquare className="h-4 w-4" />
                    {t("chat")}
                  </button>
                  <button
                    onClick={() => setActiveTab("preview")}
                    className={`flex-1 flex items-center justify-center gap-1.5 py-3 text-xs font-medium transition-colors ${
                      activeTab === "preview" ? "text-foreground border-b-2 border-here" : "text-foreground-muted"
                    }`}
                  >
                    <ImageIcon className="h-4 w-4" />
                    {t("preview")}
                    {ws.hasSlides && <span className="w-1.5 h-1.5 rounded-full bg-success" />}
                  </button>
                </div>
              )}

              {/* Workspace: slide preview */}
              <div ref={isMobile ? swipeRef : undefined} className="h-full">
                {mobileTabs && activeTab === "chat" ? (
                  /* Phone chat tab: the persistent ChatPanelShell below fills the screen under the tab bar */
                  <div className="h-full" />
                ) : (
                  // Local: defer SlideCarousel mount until deck data loads so
                  // hadSlidesOnMount captures the real slide count, not the
                  // initial empty-deck state.
                  IS_LOCAL && mounted && ws.isWorkspace && !ws.isNew && !ws.deck ? (
                    <div className="w-full h-full" />
                  ) : (
                  <SlideCarousel
                    slides={ws.deck?.slides || []}
                    defsUrl={ws.deck?.defsUrl}
                    deckId={ws.isNew ? ws.createdDeckId || undefined : ws.activeDeckId!}
                    deckName={ws.deck?.name}
                    pptxUrl={ws.deck?.pptxUrl}
                    outputFormat={ws.deck?.outputFormat}
                    htmlUrl={ws.deck?.htmlUrl}
                    slideSize={ws.deck?.slideSize}
                    scriptWarnings={ws.deck?.scriptWarnings}
                    speakerNotes={ws.deck?.speakerNotes}
                    isLoading={ws.waitingForPng || false}
                    scrollToSlide={ws.scrollToSlide}
                    onScrollComplete={() => ws.setScrollToSlide("")}
                    specs={ws.deck?.specs}
                    workflowPhase={workflowPhase}
                    onStyleSelect={handleStyleSelect}
                    onTemplateSelect={handleTemplateSelect}
                    currentTemplate={ws.deck?.template}
                    idToken={idToken}
                    noticeRef={surfaceNotice}
                    ports={surfacePorts}
                    agentBusy={agentIsLoading}
                    ownerAlias={!ws.isOwner ? ws.deck?.ownerAlias : undefined}
                    onOpenChat={!isMobile && !ws.chatOpen ? () => ws.setChatOpen(true) : undefined}
                    headerActions={
                      ws.activeDeckId && !ws.isNew ? (
                        <div className="flex items-center gap-1.5">
                          <button
                            onClick={() => list.handleToggleFavorite(ws.activeDeckId!, list.favoriteIds.has(ws.activeDeckId!) ? "remove" : "add")}
                            className={`p-1.5 rounded-md transition-colors ${
                              list.favoriteIds.has(ws.activeDeckId!)
                                ? "text-brand-amber"
                                : "text-foreground-muted hover:text-brand-amber"
                            }`}
                            aria-label={list.favoriteIds.has(ws.activeDeckId!) ? t("removeFromFavorites") : t("addToFavorites")}
                          >
                            <Star className={`h-4 w-4 ${list.favoriteIds.has(ws.activeDeckId!) ? "fill-current" : ""}`} />
                          </button>
                          {/* Visibility (private / internal) is a Cloud feature: Local decks are never shared */}
                          <CloudOnly>
                          {ws.isOwner && (
                            <DeckActions
                              visibility={ws.deck?.visibility}
                              onVisibilityChange={async (v) => {
                                if (!idToken || !ws.activeDeckId || !ws.deck) return
                                await updateVisibility(ws.activeDeckId, v, idToken)
                                ws.setDeck({ ...ws.deck, visibility: v })
                              }}
                            />
                          )}
                          </CloudOnly>
                        </div>
                      ) : undefined
                    }
                  />
                  )
                )}
              </div>
            </>
          ) : (
            <>
              <DeckListView
                decks={list.tabDecks}
                activeTab={list.activeListTab}
                onTabChange={(tab) => list.setActiveListTab(tab as typeof list.activeListTab)}
                searchQuery={list.searchQuery}
                onSearchChange={list.setSearchQuery}
                searchResults={list.searchResults}
                searching={list.searching}
                onDeckOpen={ws.openDeck}
                onNewDeck={focusComposer}
                showNewDeck={pageLayout === "sheet"}
                favoriteIds={list.favoriteIds}
                onToggleFavorite={list.handleToggleFavorite}
                onDelete={list.handleDelete}
                onToggleVisibility={list.handleToggleVisibility}
                onDownload={list.handleDownload}
                onOpenPptx={list.handleOpenPptx}
                onOpenFolder={list.handleOpenFolder}
                loading={list.loading}
                selection={deckSelection}
              />
              {list.error && (
                <div className="max-w-5xl mx-auto px-5 sm:px-8">
                  <div className="text-[12px] text-danger-text bg-danger/10 rounded-lg px-4 py-3 mb-6 border border-danger/20">
                    {list.error}
                  </div>
                </div>
              )}
            </>
          )}
        </main>

        {/* Chat Panel — one instance on every screen (on a phone's deck screen it is the chat tab) */}
        <DeckFormatProvider value={ws.deck?.outputFormat}>
          <ChatPanelShell
            open={mobileTabs ? activeTab === "chat" : ws.chatOpen}
            onClose={mobileTabs ? () => setActiveTab("preview") : () => ws.setChatOpen(false)}
            phoneTop={mobileTabs ? tabBarBottom : undefined}
            swipeRef={mobileTabs ? chatSwipeRef : undefined}
            chatRef={chatRef}
            deckId={ws.isWorkspace ? (ws.isNew ? (ws.createdDeckId ?? null) : ws.activeDeckId) : null}
            chatSessionId={ws.deck?.chatSessionId}
            sessionOrigin={ws.deck?.sessionOrigin}
            onDeckCreated={ws.handleDeckCreated} onPreviewInvalidated={() => ws.setPptxRequested(true)}
            onWorkflowPhase={setWorkflowPhase}
            onLoadingChange={setAgentIsLoading}
            stageAllowed={!ws.isWorkspace}
            onLayoutChange={setChatLayout}
            onStageExit={openChatSheet}
          />
          </DeckFormatProvider>
      </div>

      <ConfirmDialog
        open={!!list.deleteTarget}
        onOpenChange={(open) => { if (!open) list.setDeleteTarget(null) }}
        title={t("deleteTitle")}
        description={<>{t.rich("deleteDescription", { name: () => <span className="font-medium text-foreground">{list.deleteTarget?.name}</span> })}</>}
        confirmLabel={t("delete")}
        variant="destructive"
        onConfirm={list.confirmDelete}
      />

      <ConfirmDialog
        open={!!list.bulkDeleteTargets}
        onOpenChange={(open) => { if (!open && !list.bulkProgress) list.setBulkDeleteTargets(null) }}
        title={t("bulkDeleteTitle", { count: list.bulkDeleteTargets?.length ?? 0 })}
        description={IS_LOCAL ? t("bulkDeleteDescriptionLocal") : t("bulkDeleteDescription")}
        confirmLabel={t("delete")}
        variant="destructive"
        onConfirm={handleConfirmBulkDelete}
      />

      {isMobile && !ws.isWorkspace && pageLayout === "sheet" && (
        <div className="fixed right-4 z-40" style={{ bottom: "calc(1.5rem + env(safe-area-inset-bottom, 0px))" }}>
          {fabOpen && (
            <>
              <div className="fixed inset-0 z-30" onClick={() => setFabOpen(false)} />
              <div className="absolute bottom-16 right-0 z-40 flex flex-col gap-2 items-end">
                <button
                  onClick={() => { setFabOpen(false); focusComposer() }}
                  className="team-action-btn team-entry-btn flex items-center gap-2 min-h-11 px-4 py-2.5 rounded-full text-sm font-medium animate-card-in"
                >
                  <Plus className="h-4 w-4" />
                  {t("newDeck")}
                </button>
              </div>
            </>
          )}
          <button
            onClick={() => setFabOpen(!fabOpen)}
            className={`w-14 h-14 rounded-full bg-primary text-primary-foreground shadow-xl flex items-center justify-center transition-transform duration-200 ${fabOpen ? "rotate-45" : ""}`}
            aria-label={t("createNewDeck")}
            aria-expanded={fabOpen}
          >
            <Plus className="h-6 w-6" />
          </button>
        </div>
      )}

    </AppShell>
    </ReviewProvider>
    </OutlineChatContext.Provider>
  )
}
