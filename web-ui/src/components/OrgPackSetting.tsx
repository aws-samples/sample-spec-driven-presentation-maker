// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
"use client"

/**
 * The Settings section of the organisation pack.
 *
 * Local: where this machine reads the pack from. Without one, a drop zone and a file input
 * take the pack's zip; with one installed, its name, version, description and date, a
 * replacement zip and removal (asked first). A pack read from `org_dir` is only named by its
 * folder; a folder at the default place without the install marker is not read, and the
 * section says how to install it. Problems and notices of the pack are listed, and so are the
 * reasons a zip was refused. After a change the pack is read again and handed to the colour
 * themes.
 *
 * Cloud: one read-only line, the pack the stack deployed (from the last `GET /org-pack`), so a
 * user can see that a new one has arrived; before the answer it says so, and a failed answer
 * says the pack could not be read. A change made here is announced to the open page, so its
 * lists are read again.
 */

import { useCallback, useEffect, useRef, useState } from "react"
import { useTranslations } from "next-intl"
import { toast } from "sonner"
import { Upload } from "lucide-react"
import { CloudOnly, LocalOnly } from "@/lib/mode"
import { useColorTheme } from "@/components/AppearanceProvider"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import {
  announceOrgPackChange, fetchOrgPack, installOrgPack, removeOrgPack, OrgPackError, type OrgPackView,
} from "@/services/orgPackService"
import { cn } from "@/lib/utils"

type Translate = ReturnType<typeof useTranslations<"orgPack">>

/** "Acme v2026.12.21", or the name alone for a pack without a version. */
function packLabel(pack: { name: string; version: string | null }, t: Translate): string {
  return pack.version ? t("installed", { name: pack.name, version: pack.version }) : pack.name
}

export function OrgPackSetting({ open }: { open: boolean }) {
  const t = useTranslations("orgPack")
  const tCommon = useTranslations("common")
  const { orgPack } = useColorTheme()
  const cloudLine =
    orgPack.status === "loading" ? tCommon("loading")
      : orgPack.status === "failed" ? t("loadFailed")
        : orgPack.pack ? packLabel(orgPack.pack, t) : t("none")
  return (
    <section aria-labelledby="org-pack-heading" className="rounded-xl border border-border bg-card/40 p-4">
      <div className="mb-3">
        <h3 id="org-pack-heading" className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          {t("title")}
        </h3>
        <p className="mt-1 text-xs text-muted-foreground">{t("description")}</p>
      </div>
      <LocalOnly>
        <LocalOrgPack open={open} />
      </LocalOnly>
      <CloudOnly>
        <p className="text-sm text-foreground">{cloudLine}</p>
      </CloudOnly>
    </section>
  )
}

function LocalOrgPack({ open }: { open: boolean }) {
  const t = useTranslations("orgPack")
  const tCommon = useTranslations("common")
  const { applyOrgPack } = useColorTheme()
  const [view, setView] = useState<OrgPackView | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [busy, setBusy] = useState<"install" | "remove" | null>(null)
  const [refusal, setRefusal] = useState<string[]>([])
  const [confirmRemove, setConfirmRemove] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const load = useCallback(async (): Promise<OrgPackView | null> => {
    try {
      const next = await fetchOrgPack("local")
      setView(next)
      setLoadFailed(!next)
      return next
    } catch {
      setLoadFailed(true)
      return null
    }
  }, [])

  useEffect(() => {
    if (open) void load()
  }, [open, load])

  // Read the pack again and hand it to the colour themes (a removed pack falls back to the built-ins);
  // the open page reads its lists again.
  const reload = async () => {
    const next = await load()
    if (next) applyOrgPack(next)
    announceOrgPackChange()
  }

  const install = async (file: File) => {
    setBusy("install")
    setRefusal([])
    try {
      const done = await installOrgPack(file)
      const pack = packLabel(done.pack, t)
      toast.success(done.same ? t("samePackToast", { pack }) : t("installedToast", { pack }))
      await reload()
    } catch (error) {
      if (error instanceof OrgPackError) setRefusal(error.reasons)
      toast.error(t("installFailed"), { description: error instanceof Error ? error.message : undefined })
    } finally {
      setBusy(null)
    }
  }

  const remove = async () => {
    setConfirmRemove(false)
    setBusy("remove")
    try {
      await removeOrgPack()
      toast.success(t("removedToast"))
      await reload()
    } catch (error) {
      toast.error(t("removeFailed"), { description: error instanceof Error ? error.message : undefined })
    } finally {
      setBusy(null)
    }
  }

  const local = view?.local
  const fileInput = (
    <input
      ref={inputRef}
      type="file"
      accept=".zip,application/zip"
      className="hidden"
      data-testid="org-pack-file"
      onChange={(e) => {
        const file = e.target.files?.[0]
        if (file) void install(file)
        e.target.value = ""
      }}
    />
  )

  if (!view || !local) {
    return <p className="text-sm text-muted-foreground">{loadFailed ? t("loadFailed") : tCommon("loading")}</p>
  }

  return (
    <div className="flex flex-col gap-3">
      {local.mode === "none" && (
        <div
          onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragOver(false)
            const file = e.dataTransfer.files[0]
            if (file && !busy) void install(file)
          }}
          data-testid="org-pack-drop"
          className={cn(
            "flex flex-col items-center gap-2 rounded-lg border-2 border-dashed px-4 py-6 text-center transition-colors",
            dragOver ? "border-brand-teal/50 bg-brand-teal/[0.05]" : "border-border-hover",
          )}
        >
          <Upload className="h-6 w-6 text-foreground/30" aria-hidden="true" />
          <p className="text-sm text-muted-foreground">{busy === "install" ? t("installing") : t("dropHint")}</p>
          <button
            type="button"
            disabled={!!busy}
            onClick={() => inputRef.current?.click()}
            className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium text-foreground hover:bg-foreground/[0.04] disabled:opacity-40"
          >
            {t("chooseFile")}
          </button>
          {fileInput}
        </div>
      )}

      {local.mode === "installed" && (
        <div className="flex flex-col gap-2">
          <div>
            {view.pack && <p className="text-sm font-medium text-foreground">{packLabel(view.pack, t)}</p>}
            {view.pack?.description && <p className="mt-0.5 text-xs text-muted-foreground">{view.pack.description}</p>}
            {local.installedAt && (
              <p className="mt-0.5 text-xs text-muted-foreground">{t("installedAt", { date: new Date(local.installedAt) })}</p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={!!busy}
              onClick={() => inputRef.current?.click()}
              className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium text-foreground hover:bg-foreground/[0.04] disabled:opacity-40"
            >
              {busy === "install" ? t("installing") : t("replace")}
            </button>
            <button
              type="button"
              disabled={!!busy}
              onClick={() => setConfirmRemove(true)}
              className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium text-danger-text hover:bg-danger/10 disabled:opacity-40"
            >
              {t("remove")}
            </button>
          </div>
          {fileInput}
        </div>
      )}

      {local.mode === "folder" && <p className="text-sm text-foreground break-all">{t("readingFrom", { path: local.location })}</p>}

      {local.mode === "unmarked" && (
        <div>
          <p className="text-sm text-foreground break-all">{t("unmarked", { path: local.location })}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {t.rich("installHint", { code: (chunks) => <code className="font-mono">{chunks}</code> })}
          </p>
        </div>
      )}

      <Lines title={t("refused")} lines={refusal} />
      <Lines title={t("problems")} lines={local.problems} warn />
      <Lines title={t("notices")} lines={local.notices} />

      <ConfirmDialog
        open={confirmRemove}
        onOpenChange={setConfirmRemove}
        title={t("removeTitle")}
        description={t("removeDescription")}
        confirmLabel={t("remove")}
        variant="destructive"
        onConfirm={() => void remove()}
      />
    </div>
  )
}

/** A titled list of what the engine said (its text is not translated). */
function Lines({ title, lines, warn = false }: { title: string; lines: readonly string[]; warn?: boolean }) {
  if (lines.length === 0) return null
  return (
    <div>
      <p className="text-xs font-medium text-foreground">{title}</p>
      <ul className={cn("mt-1 list-disc space-y-0.5 pl-4 text-xs", warn ? "text-warning" : "text-muted-foreground")}>
        {lines.map((line, i) => <li key={i} className="break-words">{line}</li>)}
      </ul>
    </div>
  )
}
