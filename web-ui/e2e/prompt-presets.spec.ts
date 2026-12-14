// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * E2E: a prompt preset from the Prompts page to the chat input and back.
 *
 * The Prompts page starts empty → create one (name + body; the body's / picker inserts a token
 * and closes on Esc inside the dialog) → its file lands in the sandboxed
 * user config dir (XDG_CONFIG_HOME, e2e/.tmp/xdg-config) → in the home composer, / plus part of
 * the name lists it under Prompt → Enter puts its body into the input, where more text can be
 * typed (nothing is sent) → back on the Prompts page, rename it → delete it → empty again.
 */
import { test, expect, type Page } from "@playwright/test"
import fs from "fs"
import path from "path"

const PROMPTS_DIR = path.join(__dirname, ".tmp", "xdg-config", "sdpm", "prompts")
const NAME = "Quarterly review"
const RENAMED = "Quarterly business review"
const BODY = "Make a 5-slide quarterly review with a summary, metrics and next steps."

const presetFiles = () => (fs.existsSync(PROMPTS_DIR) ? fs.readdirSync(PROMPTS_DIR).filter((f) => f.endsWith(".json")) : [])

async function promptsPage(page: Page) {
  await page.goto("/prompts")
  await expect(page.getByRole("heading", { name: "Prompts", level: 1 })).toBeVisible({ timeout: 30_000 })
}

test("creates a prompt preset, inserts it from the / picker, renames and deletes it", async ({ page }) => {
  await promptsPage(page)
  await expect(page.getByText("No prompts yet")).toBeVisible()

  // Create
  await page.getByRole("button", { name: "Create a prompt" }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Name").fill(NAME)
  const body = dialog.getByLabel("Prompt", { exact: true })
  // The body's / picker works over the dialog: a click on a card inserts its token, Esc closes
  // the picker and leaves the dialog open.
  await body.pressSequentially("/htm")
  const formPicker = page.getByRole("listbox")
  await formPicker.getByRole("option", { name: "HTML" }).click()
  await expect(body).toHaveValue("@format:html ")
  await expect(formPicker).toBeHidden()
  await body.pressSequentially("/")
  await expect(formPicker).toBeVisible()
  await body.press("Escape")
  await expect(formPicker).toBeHidden()
  await expect(dialog).toBeVisible()
  await body.fill(BODY)
  await dialog.getByRole("button", { name: "Save" }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole("button", { name: `Edit ${NAME}` })).toBeVisible()
  expect(presetFiles()).toHaveLength(1)

  // Insert from the / picker
  await page.goto("/decks")
  const input = page.getByRole("textbox", { name: "Chat message input" })
  await expect(input).toBeFocused({ timeout: 30_000 })
  await input.pressSequentially("/quarter")
  const listbox = page.getByRole("listbox", { name: "Prompt, template, style and format suggestions" })
  await expect(listbox.getByRole("option", { name: NAME })).toBeVisible({ timeout: 15_000 })
  await input.press("Enter")
  await expect(input).toHaveValue(BODY)
  // The picker places the caret on the next frame; type after it, as a person would.
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  await input.pressSequentially(" Use a dark theme.")
  await expect(input).toHaveValue(`${BODY} Use a dark theme.`)

  // Rename
  await promptsPage(page)
  await page.getByRole("button", { name: `Edit ${NAME}` }).click()
  await dialog.getByLabel("Name").fill(RENAMED)
  await dialog.getByRole("button", { name: "Save" }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole("button", { name: `Edit ${RENAMED}` })).toBeVisible()
  expect(presetFiles()).toHaveLength(1)

  // Delete
  await page.getByRole("button", { name: `Delete ${RENAMED}` }).click({ force: true })
  const confirm = page.getByRole("alertdialog", { name: "Delete this prompt?" })
  await confirm.getByRole("button", { name: "Delete" }).click()
  await expect(page.getByText("No prompts yet")).toBeVisible()
  expect(presetFiles()).toHaveLength(0)
})
