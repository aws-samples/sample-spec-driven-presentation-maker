// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SpecMarkdownPreview — Renders spec markdown content with editorial styling.
 * Outline uses the dedicated OutlineView timeline component.
 * Brief uses react-markdown with HEX color swatches.
 * Art Direction renders a persistent template picker section (header-like,
 * non-sticky) above an inline style gallery (gallery → preview → result
 * states). Both sections share one scroll container but keep independent
 * display states.
 *
 * @param props.content - Markdown or HTML string to render
 * @param props.specName - Name of the spec (for empty state)
 * @param props.specKey - Which spec tab ("brief" | "outline" | "artDirection")
 */

"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { FileText, Palette, ArrowLeft, Check } from "lucide-react"
import Markdown from "react-markdown"
import type { Components } from "react-markdown"
import remarkGfm from "remark-gfm"
import { fetchStyles, type StyleEntry } from "@/services/deckService"
import { visibleOnly } from "@/lib/hiddenBuiltins"
import { OutlineView } from "./OutlineView"
import { StyleSlidePreview, splitStyleSlides } from "@/components/StyleSlidePreview"
import { StyleCard } from "./StyleCard"
import { TemplatePickerSection } from "./TemplatePickerSection"
import { BriefWaiting, OutlineWaiting, ArtDirectionWaiting } from "./SpecWaiting"
import { BriefDocumentView } from "./BriefDocumentView"
import { renderColorSwatches } from "./colorSwatches"
import { useTranslations } from "next-intl"

/**
 * Shared markdown components for spec rendering — adds HEX color swatches.
 */
const specComponents = {
  p: ({ children, ...props }: React.ComponentProps<"p">) => (
    <p {...props}>
      {typeof children === "string" ? renderColorSwatches(children) : children}
    </p>
  ),
  li: ({ children, ...props }: React.ComponentProps<"li">) => (
    <li {...props}>
      {typeof children === "string" ? renderColorSwatches(children) : children}
    </li>
  ),
  code: ({ children, className, ...props }: React.ComponentProps<"code">) => {
    if (!className && typeof children === "string" && /^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})$/.test(children.trim())) {
      const color = children.trim()
      return (
        <span className="inline-flex items-center gap-1">
          <span
            className="inline-block w-3 h-3 rounded-full border border-border-hover flex-none"
            style={{ backgroundColor: color }}
            aria-label={`Color ${color}`}
          />
          <code className={className} {...props}>{children}</code>
        </span>
      )
    }
    return <code className={className} {...props}>{children}</code>
  },
}

export function SpecMarkdownPreview({ content, specName, specKey, onStyleSelect, onTemplateSelect, currentTemplate, idToken, outlineExists, deckId }: { content: string | null; specName: string; specKey?: string; onStyleSelect?: (name: string) => void; onTemplateSelect?: (name: string) => void; currentTemplate?: string | null; idToken?: string; outlineExists?: boolean; deckId?: string }) {
  const t = useTranslations("stylePicker")
  // Hooks must be called unconditionally — before any early returns.

  // Art Direction inline gallery state
  type ArtDirectionMode = "gallery" | "preview" | "result"
  const [adMode, setAdMode] = useState<ArtDirectionMode>(content ? "result" : "gallery")
  const [styles, setStyles] = useState<StyleEntry[]>([])
  const [stylesLoading, setStylesLoading] = useState(false)
  const stylesLoadedRef = useRef(false)
  const [preview, setPreview] = useState<{ name: string; html: string } | null>(null)
  const galleryScrollRef = useRef(0)
  const galleryContainerRef = useRef<HTMLDivElement>(null)

  // Sync mode when content appears externally (e.g. polling updates art-direction)
  const userRequestedGallery = useRef(false)
  useEffect(() => {
    if (specKey !== "artDirection") return
    if (content && adMode === "gallery" && !preview && !userRequestedGallery.current) setAdMode("result")
    if (!content && adMode === "result") setAdMode("gallery")
  }, [content, specKey, adMode, preview])

  // Fetch styles when gallery is shown
  useEffect(() => {
    if (specKey !== "artDirection" || adMode !== "gallery" || stylesLoadedRef.current || !idToken) return
    let cancelled = false
    setStylesLoading(true)
    fetchStyles(idToken).then((s) => {
      if (cancelled) return
      stylesLoadedRef.current = true
      // A hidden built-in is not offered here (the Styles page brings it back).
      setStyles(visibleOnly(s))
      setStylesLoading(false)
    })
    return () => { cancelled = true }
  }, [specKey, adMode, idToken])

  // Esc key handling for art direction states
  const handleKeyDown = useCallback((e: KeyboardEvent) => {
    if (specKey !== "artDirection") return
    if (e.key === "Escape") {
      if (adMode === "preview") {
        setPreview(null)
        setAdMode("gallery")
      } else if (adMode === "gallery" && content) {
        setAdMode("result")
      }
    }
  }, [specKey, adMode, content])

  useEffect(() => {
    document.addEventListener("keydown", handleKeyDown)
    return () => document.removeEventListener("keydown", handleKeyDown)
  }, [handleKeyDown])

  // Outline tab: show waiting animation when no content, timeline when content exists.
  if (specKey === "outline" && !content) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center text-center px-6 py-20">
        <OutlineWaiting />
      </div>
    )
  }
  if (specKey === "outline") {
    return <div className="content-enter flex-1 min-h-0 flex flex-col"><OutlineView content={content} deckId={deckId} idToken={idToken} /></div>
  }

  // Art Direction: template section (persistent) + style section (3-state)
  // sharing one scroll container. The template picker is header-like and
  // independent of the style state machine — it stays visible in all states.
  if (specKey === "artDirection") {
    const wrap = (body: React.ReactNode) => (
      <div ref={galleryContainerRef} className="flex-1 overflow-y-auto overflow-x-hidden flex flex-col">
        {onTemplateSelect && (
          <TemplatePickerSection idToken={idToken} currentTemplate={currentTemplate} onTemplateSelect={onTemplateSelect} />
        )}
        <div className="flex-1 flex flex-col min-h-0">{body}</div>
      </div>
    )

    // Waiting state (no content, not browsing styles)
    if (!content && adMode === "result") {
      return wrap(
        <div className="flex-1 flex flex-col items-center justify-center text-center px-6 py-20">
          <ArtDirectionWaiting />
        </div>
      )
    }

    // GALLERY state
    if (adMode === "gallery") {
      const handleCardClick = async (name: string) => {
        if (galleryContainerRef.current) galleryScrollRef.current = galleryContainerRef.current.scrollTop
        userRequestedGallery.current = false
        const style = styles.find(s => s.name === name)
        const html = style?.html || ""
        setPreview({ name, html })
        setAdMode("preview")
      }

      return wrap(
        <div>
          {/* Header */}
          <div className="flex items-center justify-between px-6 py-3 border-b border-border">
            <div>
              <h2 className="text-[15px] font-semibold">{t("chooseStyle")}</h2>
              <p className="text-xs text-foreground-muted mt-0.5">{t("clickToPreview")}</p>
            </div>
            {content && (
              <button
                onClick={() => { userRequestedGallery.current = false; setAdMode("result") }}
                className="inline-flex items-center gap-1.5 text-xs text-foreground-muted hover:text-foreground px-3 py-1.5 rounded-lg border border-border hover:bg-foreground/[0.06] transition-colors"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                {t("backToArtDirection")}
              </button>
            )}
          </div>
          {/* Grid */}
          <div className="p-6">
            {stylesLoading ? (
              <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
                {[0, 1, 2, 3, 4, 5].map((i) => (
                  <div key={i} className="aspect-[16/10] rounded-xl bg-foreground/[0.03] animate-pulse" />
                ))}
              </div>
            ) : (
              <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
                {styles.map((style, i) => (
                  <StyleCard key={style.name} style={style} index={i} onClick={handleCardClick} />
                ))}
              </div>
            )}
          </div>
        </div>
      )
    }

    // PREVIEW state
    if (adMode === "preview" && preview) {
      const handleSelect = () => {
        if (onStyleSelect) onStyleSelect(preview.name)
        if (content) setAdMode("result")
        else { setPreview(null); setAdMode("gallery") }
      }

      return wrap(
        <div>
          {/* Header */}
          <div className="flex items-center justify-between px-6 py-3 border-b border-border">
            <div className="flex items-center gap-3">
              <button
                onClick={() => { setPreview(null); setAdMode("gallery"); }}
                className="p-1.5 rounded-lg text-foreground-muted hover:text-foreground hover:bg-foreground/[0.06] transition-colors"
                aria-label={t("backToStylesAria")}
              >
                <ArrowLeft className="h-4 w-4" />
              </button>
              <h2 className="text-[15px] font-semibold">{preview.name}</h2>
              <p className="text-xs text-foreground-muted">{t("previewHint")}</p>
            </div>
            <button
              onClick={handleSelect}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-brand-teal text-primary-foreground hover:bg-brand-teal/90 transition-colors"
            >
              <Check className="h-3.5 w-3.5" />
              {t("select")}
            </button>
          </div>
          {/* Preview content */}
          <div className="p-6">
            <StyleSlidePreview html={preview.html} loading={false} />
          </div>
        </div>
      )
    }

    // RESULT state (default when content exists)
    const isHtml = content!.trim().startsWith("<")
    const sampleCount = isHtml ? (splitStyleSlides(content!)?.slides.length ?? 0) : 0
    return wrap(
      <section className="px-6 pt-4 pb-6">
        <div className="max-w-4xl mx-auto">
          {/* Section header — same grammar as the template section above */}
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-baseline gap-2.5">
              <h3 className="text-xs font-semibold text-foreground-muted uppercase tracking-wider">{t("sectionTitle")}</h3>
              {sampleCount > 0 && (
                <span className="text-xs text-foreground-muted">{t("sampleCount", { count: sampleCount })}</span>
              )}
            </div>
            {onStyleSelect && (
              <button
                onClick={() => { userRequestedGallery.current = true; setAdMode("gallery") }}
                className="inline-flex items-center gap-1.5 text-xs text-foreground-muted hover:text-foreground px-3 py-1.5 rounded-lg border border-border hover:bg-foreground/[0.06] transition-colors"
              >
                <Palette className="h-3.5 w-3.5" />
                {t("changeStyle")}
              </button>
            )}
          </div>
          {isHtml ? (
            <StyleSlidePreview html={content!} loading={false} />
          ) : (
            <article className="document-surface prose prose-invert prose-sm max-w-3xl spec-prose">
              <Markdown remarkPlugins={[remarkGfm]} components={specComponents as Components}>
                {content!}
              </Markdown>
            </article>
          )}
        </div>
      </section>
    )
  }

  if (!content) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center text-center px-6 py-20">
        {specKey === "brief" && <BriefWaiting />}
        {specKey === "outline" && <OutlineWaiting />}
        {(!specKey || !["brief", "outline", "artDirection"].includes(specKey)) && (
          <>
            <div className="w-12 h-12 rounded-xl bg-muted/50 flex items-center justify-center mb-4 text-foreground-muted/40">
              <FileText className="h-5 w-5" />
            </div>
            <p className="text-sm text-foreground-muted">{specName} will appear here.</p>
          </>
        )}
      </div>
    )
  }

  // Brief tab: use the contract-document metaphor with approval status
  if (specKey === "brief") {
    return (
      <BriefDocumentView
        content={content}
        outlineExists={outlineExists ?? false}
      />
    )
  }

  return (
    <div className="content-enter flex-1 overflow-y-auto px-6 sm:px-8 py-6">
      <article className="document-surface prose prose-invert prose-sm max-w-3xl mx-auto spec-prose">
        <Markdown
          remarkPlugins={[remarkGfm]}
          components={specComponents as Components}
        >
          {content}
        </Markdown>
      </article>
    </div>
  )
}
