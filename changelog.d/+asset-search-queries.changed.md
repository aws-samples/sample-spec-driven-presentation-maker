- **Breaking: search_assets takes queries.** `search_assets(queries=[...])` runs up to 10
  searches in one call; the words of each search must all match (until now every word was a
  separate search). The argument `query` is gone, and `kind_filter` (`icon`, `logo`, `photo`,
  `illustration`, `diagram`; assets without a kind stay in) replaces `type_filter`. A filter
  value outside the allowed ones answers `error` with the `allowed` values. Each match carries
  `ref` and `owner` (`user` or `builtin`), and `name` only when it differs from the reference
  key, `kind`, `background`, `category`, `type`, `description` and `size_hint` only when set,
  and `tags` for the user's own assets; `source` and the top-level `query` are gone. Every word
  must match from the start of a word in the name, reference key, tags or description of an
  asset and may run on into the next words (words split at anything but letters and digits;
  case, width and katakana / hiragana ignored; source names no longer match), and a non-ASCII
  word such as Japanese also matches inside them or when it contains one of 2 or more
  characters. Matches where every word is a whole word of the name, key or tags come first,
  then the other matches, then those only in the description; within each, a name or key equal
  to the whole query first, then the user's own, then shorter names. A search with no match or
  a cut list carries a `hint` with the count for each word and what to try next. Empty `queries`
  lists each source with its owner, kinds and most used tags. The CLI takes
  `search_assets <query>...` (one argument per search) and `-k/--kind` in place of `-t/--type`.
  The bundled guides use the new form. Local mode and the AWS stack (SdpmData, SdpmRuntime,
  SdpmWebUi).
