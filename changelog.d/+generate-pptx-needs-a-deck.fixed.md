- **`generate_pptx` refuses a folder that is not a deck.** Given a deck name or a path
  without `deck.json`, it now says to pass the `output_dir` returned by
  `init_deck_workspace` and lists the decks with that name in the deck root, as `show_deck`
  and `run_python` do, and no longer leaves an empty `<name>/_work/` folder behind. Local
  mode.
