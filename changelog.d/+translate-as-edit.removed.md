- **`start_translation` and the translate role document are removed** (#829). Translating a
  deck is now an edit the orchestrator makes, entered through `start_presentation` like
  importing a PPTX or syncing hand edits: `sdpm/references/workflows/translate.md` became
  the `translate` guide (`read_guides(["translate"])`), and the `sdpm start translation` CLI
  subcommand is gone with the tool. The `sdpm-translate` prompt, the `sdpm-translate` ACP agent
  and the local Web UI's translate entry still exist and now start the orchestrator with the
  request. A client or script that called `start_translation(deck_id, language)` calls
  `start_presentation()` and asks for the translation instead. The `translate` guide tag stays
  valid; `list_guides("translate")` lists those guides, and the `translate` guide sends the
  orchestrator there. Local mode and the AWS stack (SdpmRuntime).
