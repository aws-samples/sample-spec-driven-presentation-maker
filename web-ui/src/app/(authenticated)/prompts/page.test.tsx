// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Prompts page: the empty state, creating, validating, editing and deleting presets, and a
 * preset deleted elsewhere dropping out of the list.
 */

import { beforeEach, describe, expect, it, vi } from "vitest"
import { fireEvent, screen, waitFor, within } from "@testing-library/react"
import { renderWithIntl } from "@/test/renderWithIntl"
import type { PromptPreset } from "@/lib/promptPresets"

const { listed, service, toastSpy } = vi.hoisted(() => {
  const listed = { presets: [] as PromptPreset[] }
  return {
    listed,
    service: {
      listPromptPresets: vi.fn(async () => listed.presets),
      createPromptPreset: vi.fn(),
      updatePromptPreset: vi.fn(),
      deletePromptPreset: vi.fn(),
    },
    toastSpy: Object.assign(vi.fn(), { error: vi.fn() }),
  }
})

vi.mock("@/hooks/useAuth", () => {
  const auth = { isAuthenticated: true, user: { id_token: "tok", profile: { sub: "u1" } } }
  return { useAuth: () => auth }
})
vi.mock("@/services/deckService", () => service)
vi.mock("sonner", () => ({ toast: toastSpy }))
vi.mock("@/components/AppShell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))

import PromptsPage from "./page"

const weekly: PromptPreset = { id: "a".repeat(32), title: "Weekly", description: "Team sync", body: "10 slides, conclusion first" }

const fillAndSave = (fields: { name?: string; description?: string; body?: string }) => {
  const dialog = screen.getByRole("dialog")
  if (fields.name !== undefined) fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: fields.name } })
  if (fields.description !== undefined) {
    fireEvent.change(within(dialog).getByLabelText(/^Description/), { target: { value: fields.description } })
  }
  if (fields.body !== undefined) fireEvent.change(within(dialog).getByLabelText("Prompt"), { target: { value: fields.body } })
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }))
}

describe("Prompts page", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    listed.presets = []
  })

  it("shows the guide and a create button when there are no presets", async () => {
    renderWithIntl(<PromptsPage />)
    expect(await screen.findByText("No prompts yet")).toBeTruthy()
    expect(screen.getByText(/Type \/ in the chat/)).toBeTruthy()
    expect(screen.getByRole("button", { name: "Create a prompt" })).toBeTruthy()
    expect(service.listPromptPresets).toHaveBeenCalledWith("tok")
  })

  it("creates a preset with trimmed input and lists it", async () => {
    service.createPromptPreset.mockImplementation(async (input: Omit<PromptPreset, "id">) => ({
      status: 200, prompt: { id: "b".repeat(32), ...input },
    }))
    renderWithIntl(<PromptsPage />)
    fireEvent.click(await screen.findByRole("button", { name: "Create a prompt" }))
    fillAndSave({ name: "  Weekly  ", description: " Team sync ", body: "10 slides\nconclusion first" })

    await waitFor(() => expect(service.createPromptPreset).toHaveBeenCalledWith(
      { title: "Weekly", description: "Team sync", body: "10 slides\nconclusion first" }, "tok",
    ))
    expect(await screen.findByRole("button", { name: "Edit Weekly" })).toBeTruthy()
    expect(toastSpy).toHaveBeenCalledWith('Saved "Weekly"')
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
  })

  it("shows a validation problem without calling the service", async () => {
    renderWithIntl(<PromptsPage />)
    fireEvent.click(await screen.findByRole("button", { name: "Create a prompt" }))
    fillAndSave({ name: "   ", body: "Some text" })

    expect(await screen.findByText("Enter a name")).toBeTruthy()
    fillAndSave({ name: "x".repeat(101) })
    expect(await screen.findByText("The name can be up to 100 characters")).toBeTruthy()
    expect(service.createPromptPreset).not.toHaveBeenCalled()
    expect(screen.getByRole("dialog")).toBeTruthy()
  })

  it("edits a preset by its id", async () => {
    listed.presets = [weekly]
    service.updatePromptPreset.mockImplementation(async (id: string, input: Omit<PromptPreset, "id">) => ({
      status: 200, prompt: { id, ...input },
    }))
    renderWithIntl(<PromptsPage />)
    fireEvent.click(await screen.findByRole("button", { name: "Edit Weekly" }))
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Weekly")
    fillAndSave({ name: "Monthly" })

    await waitFor(() => expect(service.updatePromptPreset).toHaveBeenCalledWith(
      weekly.id, { title: "Monthly", description: "Team sync", body: weekly.body }, "tok",
    ))
    expect(await screen.findByRole("button", { name: "Edit Monthly" })).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Edit Weekly" })).toBeNull()
  })

  it("deletes a preset through the confirm dialog", async () => {
    listed.presets = [weekly]
    service.deletePromptPreset.mockResolvedValue({ status: 200, deleted: weekly.id })
    renderWithIntl(<PromptsPage />)
    fireEvent.click(await screen.findByRole("button", { name: "Delete Weekly" }))
    const confirm = screen.getByRole("alertdialog")
    expect(within(confirm).getByText("Delete this prompt?")).toBeTruthy()
    fireEvent.click(within(confirm).getByRole("button", { name: "Delete" }))

    await waitFor(() => expect(service.deletePromptPreset).toHaveBeenCalledWith(weekly.id, "tok"))
    expect(await screen.findByText("No prompts yet")).toBeTruthy()
    expect(toastSpy).toHaveBeenCalledWith('Deleted "Weekly"')
  })

  it("drops a preset that was deleted elsewhere when saving it", async () => {
    listed.presets = [weekly]
    service.updatePromptPreset.mockResolvedValue({ status: 404, error: "Prompt not found" })
    renderWithIntl(<PromptsPage />)
    fireEvent.click(await screen.findByRole("button", { name: "Edit Weekly" }))
    fillAndSave({ body: "changed" })

    await waitFor(() => expect(toastSpy.error).toHaveBeenCalledWith("This prompt has been deleted"))
    expect(screen.queryByRole("button", { name: "Edit Weekly" })).toBeNull()
  })

  it("keeps the form and its text when a create gets a 404 (an API older than the page)", async () => {
    service.createPromptPreset.mockResolvedValue({ status: 404, error: "Not found" })
    renderWithIntl(<PromptsPage />)
    fireEvent.click(await screen.findByRole("button", { name: "Create a prompt" }))
    fillAndSave({ name: "Weekly", body: "10 slides" })

    await waitFor(() => expect(toastSpy.error).toHaveBeenCalledWith("Couldn't save the prompt"))
    expect(toastSpy.error).not.toHaveBeenCalledWith("This prompt has been deleted")
    const dialog = screen.getByRole("dialog")
    expect((within(dialog).getByLabelText("Prompt") as HTMLTextAreaElement).value).toBe("10 slides")
  })

  it("renders in Japanese", async () => {
    listed.presets = [weekly]
    renderWithIntl(<PromptsPage />, { locale: "ja" })
    expect(await screen.findByRole("button", { name: "Weekly を編集" })).toBeTruthy()
    expect(screen.getByRole("heading", { name: "プロンプト" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "Weekly を削除" })).toBeTruthy()
    expect(screen.getByRole("button", { name: "新規作成" })).toBeTruthy()
  })
})
