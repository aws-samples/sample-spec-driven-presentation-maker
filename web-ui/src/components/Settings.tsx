// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Switch } from "@/components/ui/switch"
import { LocalEngineSetting } from "@/components/LocalEngineSetting"
import { OrgPackSetting } from "@/components/OrgPackSetting"
import { ModelPicker } from "@/components/ModelPicker"
import { usePreferences } from "@/hooks/usePreferences"
import { getAllowedModels, getDefaultChatModelId, getDefaultCreateModelId } from "@/lib/allowedModels"
import { IS_LOCAL } from "@/lib/mode"
import {
  getAgentDefinitions, listLocalModels, updateAgentSelection,
  type AgentDefinition, type AgentSelection, type LocalModel,
} from "@/services/localService"
import { toast } from "sonner"
import { notifyError } from "@/lib/errors"
import { useColorTheme } from "@/components/AppearanceProvider"
import { useLocale, type Locale } from "@/i18n/LocaleProvider"
import { useTranslations } from "next-intl"
import { useTheme } from "next-themes"
import { useEffect, useMemo, useState, useCallback } from "react"
import type { TextScale } from "@/hooks/usePreferences"

interface SettingsProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function Settings({ open, onOpenChange }: SettingsProps) {
  const t = useTranslations("settings")
  const tCommon = useTranslations("common")
  const { locale, setLocale } = useLocale()
  const {
    sendWithEnter,
    setSendWithEnter,
    chatModelId,
    setChatModelId,
    createModelId,
    setCreateModelId,
    textScale,
    setTextScale,
  } = usePreferences()
  const { theme, setTheme, resolvedTheme } = useTheme()
  const { colorTheme, setColorTheme, themes: colorThemes, orgDefault } = useColorTheme()
  const brightness = resolvedTheme === "light" ? "light" : "dark"
  const allowed = useMemo(() => getAllowedModels(), [])
  const composable = useMemo(() => allowed.filter((m) => m.composable !== false), [allowed])
  const defaultChatId = useMemo(() => getDefaultChatModelId(), [])
  const defaultCreateId = useMemo(() => getDefaultCreateModelId(), [])

  // ── Local: agent definition selection ──
  const [agentDefs, setAgentDefs] = useState<AgentDefinition[]>([])
  const [agentSelection, setAgentSelection] = useState<AgentSelection>({ orchestrator: "", composer: "", style: "", translate: "" })
  const [localModels, setLocalModels] = useState<LocalModel[]>([])

  useEffect(() => {
    if (!IS_LOCAL || !open) return
    getAgentDefinitions().then((d) => {
      setAgentDefs(d.agents)
      setAgentSelection(d.selection)
    }).catch((err) => notifyError(t("errorLoadAgents"), err))
    listLocalModels().then(setLocalModels).catch((err) => notifyError(t("errorLoadModels"), err))
  }, [open, t])

  const onAgentChange = useCallback((role: keyof AgentSelection, fileName: string) => {
    const prev = { ...agentSelection }
    const next = { ...agentSelection, [role]: fileName }
    setAgentSelection(next)
    const def = agentDefs.find((a) => a.fileName === fileName)
    updateAgentSelection({ [role]: fileName }).then(() => {
      toast.success(t("agentUpdated", { role }), {
        description: t("agentUpdatedDescription", { name: def?.name || fileName }),
      })
    }).catch(() => {
      setAgentSelection(prev)
      toast.error(t("errorUpdateAgent", { role }))
    })
  }, [agentSelection, agentDefs, t])

  const onLocalModelChange = useCallback((modelId: string | undefined) => {
    const prev = { ...agentSelection }
    const next = { ...agentSelection, model: modelId }
    setAgentSelection(next)
    updateAgentSelection({ model: modelId || null }).then(() => {
      const m = localModels.find((a) => a.modelId === modelId)
      toast.success(m ? t("localModelUpdated", { name: m.displayName }) : t("localModelDefault"), {
        description: t("takesEffectNextChat"),
      })
    }).catch(() => {
      setAgentSelection(prev)
      toast.error(t("errorUpdateModel"))
    })
  }, [agentSelection, localModels, t])

  // Silently drop stale selections (admin may have removed the model from config).
  useEffect(() => {
    if (chatModelId && allowed.length > 0 && !allowed.some((m) => m.modelId === chatModelId)) {
      setChatModelId(undefined)
    }
    if (createModelId && composable.length > 0 && !composable.some((m) => m.modelId === createModelId)) {
      setCreateModelId(undefined)
    }
  }, [chatModelId, createModelId, allowed, composable, setChatModelId, setCreateModelId])

  const onChatChange = (id: string | undefined) => {
    setChatModelId(id)
    const m = id ? allowed.find((a) => a.modelId === id) : undefined
    toast.success(m ? t("chatModelUpdated", { name: m.displayName }) : t("chatModelDefault"))
  }

  const onCreateChange = (id: string | undefined) => {
    setCreateModelId(id)
    if (id === undefined) {
      toast.success(t("createModelDefault"))
    } else {
      const m = composable.find((a) => a.modelId === id)
      if (m) toast.success(t("createModelUpdated", { name: m.displayName }))
    }
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-[400px] sm:w-[460px] p-0 flex flex-col">
        <SheetHeader className="px-5 pt-5 pb-3 shrink-0">
          <SheetTitle className="text-lg">{t("title")}</SheetTitle>
        </SheetHeader>

        <div className="flex flex-col gap-4 px-5 pb-6 overflow-y-auto flex-1 min-h-0">
          {/* ── Agent engine (Local only) ── */}
          {IS_LOCAL && <LocalEngineSetting open={open} />}

          {/* ── Agents (Local only) ── */}
          {IS_LOCAL && agentDefs.length > 0 && (
            <section
              aria-labelledby="agent-heading"
              className="rounded-xl border border-border bg-card/40 p-4"
            >
              <div className="mb-3">
                <h3
                  id="agent-heading"
                  className="text-xs font-semibold uppercase tracking-wider text-muted-foreground"
                >
                  {t("agents")}
                </h3>
                <p className="mt-1 text-xs text-muted-foreground">
                  {t("agentsDescription")}
                </p>
              </div>
              <div className="flex flex-col gap-3">
                {(["orchestrator", "composer", "style", "translate"] as const).map((role) => {
                  const models = agentDefs.map((a) => ({
                    modelId: a.fileName,
                    displayName: a.name,
                    description: a.description,
                  }))
                  return (
                    <div key={role}>
                      <label
                        htmlFor={`agent-${role}`}
                        className="mb-1.5 block text-xs font-medium text-foreground capitalize"
                      >
                        {role}
                      </label>
                      <ModelPicker
                        models={models}
                        value={agentSelection[role] || undefined}
                        onChange={(id) => id && onAgentChange(role, id)}
                        triggerId={`agent-${role}`}
                        ariaLabel={t("selectAgent", { role })}
                      />
                    </div>
                  )
                })}
                {localModels.length > 0 && (
                  <div>
                    <label
                      htmlFor="agent-model"
                      className="mb-1.5 block text-xs font-medium text-foreground"
                    >
                      {t("agentModel")}
                    </label>
                    <ModelPicker
                      models={localModels}
                      value={agentSelection.model || undefined}
                      onChange={onLocalModelChange}
                      inheritLabel={t("agentModelDefault")}
                      triggerId="agent-model"
                      ariaLabel={t("selectAgentModel")}
                    />
                  </div>
                )}
              </div>
            </section>
          )}

          {/* ── Models (per-agent) ── */}
          {allowed.length > 0 && (
            <section
              aria-labelledby="model-heading"
              className="rounded-xl border border-border bg-card/40 p-4"
            >
              <div className="mb-3">
                <h3
                  id="model-heading"
                  className="text-xs font-semibold uppercase tracking-wider text-muted-foreground"
                >
                  Models
                </h3>
                <p className="mt-1 text-xs text-muted-foreground">
                  Choose which AI model each task uses.
                </p>
              </div>

              <div className="flex flex-col gap-3">
                {/* Chat */}
                <div>
                  <label
                    htmlFor="chat-model"
                    className="mb-1.5 block text-xs font-medium text-foreground"
                  >
                    Chat
                  </label>
                  <ModelPicker
                    models={allowed}
                    value={chatModelId}
                    onChange={onChatChange}
                    defaultId={defaultChatId}
                    triggerId="chat-model"
                    ariaLabel="Select chat model"
                  />
                  <p className="mt-1 text-xs text-muted-foreground">
                    Conversations and planning.
                  </p>
                </div>

                {/* Create */}
                <div>
                  <label
                    htmlFor="create-model"
                    className="mb-1.5 block text-xs font-medium text-foreground"
                  >
                    Create
                  </label>
                  <ModelPicker
                    models={composable}
                    value={createModelId}
                    onChange={onCreateChange}
                    defaultId={defaultCreateId}
                    triggerId="create-model"
                    ariaLabel="Select create model"
                  />
                  <p className="mt-1 text-xs text-muted-foreground">
                    Slides, styles, and other artifacts. Needs a capable model.
                  </p>
                </div>
              </div>
            </section>
          )}

          {/* ── Appearance ── */}
          <section
            aria-labelledby="appearance-heading"
            className="rounded-xl border border-border bg-card/40 p-4"
          >
            <div className="mb-4">
              <h3
                id="appearance-heading"
                className="text-xs font-semibold uppercase tracking-wider text-muted-foreground"
              >
                {t("appearance")}
              </h3>
              <p className="mt-1 text-xs text-muted-foreground">
                {t("appearanceDescription")}
              </p>
            </div>

            <div className="space-y-4">
              <div>
                <p id="brightness-label" className="mb-2 text-sm font-medium text-foreground">
                  {t("brightness")}
                </p>
                <div role="radiogroup" aria-labelledby="brightness-label" className="grid grid-cols-3 gap-1 rounded-lg bg-muted p-1">
                  {(["light", "dark", "system"] as const).map((value) => (
                    <button
                      key={value}
                      type="button"
                      role="radio"
                      aria-checked={theme === value}
                      onClick={() => setTheme(value)}
                      className={`min-h-11 rounded-md px-2 text-xs font-semibold transition-[background-color,color,box-shadow] duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                        theme === value
                          ? "bg-background-raised text-foreground shadow-sm"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {t(value === "light" ? "themeLight" : value === "dark" ? "themeDark" : "themeSystem")}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-2">
                  <p id="color-theme-label" className="text-sm font-medium text-foreground">
                    {t("colorTheme")}
                  </p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {t("colorThemeDescription")}
                  </p>
                </div>
                <div role="radiogroup" aria-labelledby="color-theme-label" className="grid grid-cols-2 gap-2">
                  {colorThemes.map(({ id, name, kind, swatch }) => {
                    const selected = colorTheme === id
                    const { ground, nav, surface, text, here } = swatch[brightness]
                    return (
                      <button
                        key={id}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        onClick={() => setColorTheme(id)}
                        className={`min-h-11 rounded-lg border p-2 text-left transition-[background-color,border-color] duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                          selected ? "border-here bg-here-soft" : "border-border hover:border-border-hover"
                        }`}
                      >
                        <span aria-hidden="true" className="flex h-6 overflow-hidden rounded border border-border">
                          {[ground, nav, surface, text, here].map((colour, i) => (
                            <span key={i} className="flex-1" style={{ backgroundColor: colour }} />
                          ))}
                        </span>
                        <span className="mt-1.5 flex items-center gap-1.5">
                          <span className="truncate text-sm font-medium text-foreground">
                            {kind === "builtin" && t.has(`colorThemes.${id}`) ? t(`colorThemes.${id}`) : name}
                          </span>
                          {id === orgDefault && (
                            <span className="shrink-0 rounded bg-foreground/[0.06] px-1 text-[11px] text-foreground-muted">
                              {tCommon("defaultBadge")}
                            </span>
                          )}
                        </span>
                      </button>
                    )
                  })}
                </div>
              </div>

              <div>
                <div className="mb-2">
                  <p id="text-scale-label" className="text-sm font-medium text-foreground">
                    {t("textSize")}
                  </p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {t("textSizeDescription")}
                  </p>
                </div>
                <div role="radiogroup" aria-labelledby="text-scale-label" className="grid grid-cols-4 gap-1 rounded-lg bg-muted p-1">
                  {([90, 100, 110, 125] as TextScale[]).map((scale) => (
                    <button
                      key={scale}
                      type="button"
                      role="radio"
                      aria-label={t("textScaleLabel", { scale })}
                      aria-checked={textScale === scale}
                      onClick={() => setTextScale(scale)}
                      className={`min-h-11 rounded-md px-1 text-xs font-semibold transition-[background-color,color,box-shadow] duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                        textScale === scale
                          ? "bg-background-raised text-foreground shadow-sm"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {scale}%
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </section>

          {/* ── Organisation pack ── */}
          <OrgPackSetting open={open} />

          {/* ── Language ── */}
          <section
            aria-labelledby="language-heading"
            className="rounded-xl border border-border bg-card/40 p-4"
          >
            <div className="mb-3">
              <h3
                id="language-heading"
                className="text-xs font-semibold uppercase tracking-wider text-muted-foreground"
              >
                {t("language")}
              </h3>
              <p className="mt-1 text-xs text-muted-foreground">
                {t("languageDescription")}
              </p>
            </div>
            <div role="radiogroup" aria-labelledby="language-heading" className="flex gap-2">
              {([["en", "English"], ["ja", "日本語"]] as [Locale, string][]).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={locale === value}
                  onClick={() => setLocale(value)}
                  className={`flex-1 rounded-lg border px-3 py-2 text-sm font-medium transition-colors ${
                    locale === value
                      ? "border-primary/50 bg-primary/10 text-foreground"
                      : "border-border bg-card/40 text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </section>

          {/* ── Chat ── */}
          <section
            aria-labelledby="chat-heading"
            className="rounded-xl border border-border bg-card/40 p-4"
          >
            <h3
              id="chat-heading"
              className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-3"
            >
              Chat
            </h3>
            <label
              htmlFor="send-with-enter"
              className="flex items-center justify-between gap-4 cursor-pointer"
            >
              <div className="min-w-0">
                <div className="text-sm font-medium text-foreground">Send with Enter</div>
                <div className="mt-0.5 text-xs text-muted-foreground">
                  Press Enter to send. Shift+Enter for a new line.
                </div>
              </div>
              <Switch
                id="send-with-enter"
                checked={sendWithEnter}
                onCheckedChange={setSendWithEnter}
              />
            </label>
          </section>
        </div>
      </SheetContent>
    </Sheet>
  )
}
