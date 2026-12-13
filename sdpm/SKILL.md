---
name: spec-driven-presentation-maker
description: "Generate PowerPoint presentations from JSON. Use when user wants to create slides, proposals, or presentation materials."
---

# PPTX Maker

Generate PowerPoint from JSON using corporate templates. This is the Layer 1 (no-MCP)
environment adapter: it tells you how to run the engine, not what to do — role and
procedure are what the `start` subcommand prints.

All paths in this file are relative to this SKILL.md. `cd` to this directory before
running commands.

## Running the engine

```bash
uv run python3 scripts/pptx_builder.py {contract_name} [args]
```

Subcommand names match the MCP tool names (`generate_pptx`, `read_guides`,
`list_styles`, `init_deck_workspace`, `analyze_template`, `search_assets`,
`list_templates`, `code_to_slide`, `diff_pptx`, `arch_diagram`, `grid`), so workflow text
that calls a tool applies verbatim here. `--help` on any subcommand shows its arguments.

CLI-only operations without a contract name:

| Operation | Command |
|---|---|
| Preview slides as PNG | `scripts/pptx_builder.py preview` |
| Measure text bounding boxes | `scripts/pptx_builder.py measure` |
| Build output.html for an HTML deck | `scripts/pptx_builder.py generate_html <deck>` |
| Import an existing PPTX to JSON | `scripts/pptx_to_json.py` |
| Translation dictionary (`run_python`'s `translate_extract()`) | `scripts/translate_extract.py <deck> --dictionary-only` (in place), or `--target-lang <lang>` for a copy `<deck>-<lang>` with its dictionary (`import_attachment` with the deck as its source, then `translate_extract()`) |
| Apply filled translations (`run_python`'s `translate_apply()`) | `scripts/translate_apply.py <deck>` (`--dry-run`) |

## Files, not tool calls

There is no MCP session here — deck files (`deck.json`, `specs/`, `slides/`) are read
and written directly with normal file I/O. Everything the workflows describe as a tool
call (`read_text`, `write_file`, etc.) is just that: open the path, read or write it.

HTML decks (deck.json `outputFormat` `html`; composer: `start composing --mode html`) have
no `run_python` post-processing here — run `generate_html <deck>` after writing slides. It
also checks every slide in a local Chrome / Edge (layout, JS errors) when one is installed;
`measure <deck>` reports those checks and `preview <deck>` writes PNGs to `preview/png/`.

## Start here

To create slides, run `start presentation --workflow-only` and follow it (`start composing
--deck <dir> --slugs ...` prints the composer's document and inputs; `start style`
likewise). Translating a deck is an edit the orchestrator makes: `read_guides translate`.

Without a sub-agent mechanism, one agent plays both roles, one slug group at a time.
