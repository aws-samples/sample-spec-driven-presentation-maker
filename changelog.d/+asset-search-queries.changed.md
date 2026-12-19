- **Breaking: search_assets takes queries and selects by filters.** `search_assets(queries=[...])`
  runs up to 10 searches in one call; the words of each search must all match (until now every
  word was a separate search). Four filters select what is searched, each taking one value or
  many: `source_filter`, `kind_filter` (`icon`, `logo`, `photo`, `illustration`, `diagram`),
  `theme_filter` (`dark`, `light`) and the new `tag_filter`. Values of one filter are OR'ed,
  filters are AND'ed together, and they apply to every query. Assets without a kind or a
  background stay in; assets without tags are left out by `tag_filter`. Every word must match
  from the start of a word in an asset's reference key, aliases or description and may run on
  into the next words (words split at anything but letters and digits; case, width and
  katakana / hiragana ignored), and a non-ASCII word such as Japanese also matches inside them
  or when it contains one of 2 or more characters. Tags and source names are not matched by
  query words. Matches where every word is a whole word of the key or an alias come first,
  then the other matches, then those only in the description; within each, a key or alias
  equal to the whole query first, then shorter names, the user's own and bundled ones alike.
  Each match carries
  `ref` and `owner` (`user` or `builtin`), `label` only when it differs from the reference key,
  and `kind`, `background`, `type`, `description`, `size_hint` and `tags` when set; `source`,
  `category` and the top-level `query` are gone. A search with no match or a cut list carries
  a `hint` with the count for each word and what to try next. Empty `queries` with a filter
  answer a `listing` (`total` and up to `limit` items with `ref`, `label`, `kind` and
  `background`, by label); empty `queries` with no filters answer `sources`, each
  source with its owner, kinds and up to 50 most used tags. `limit` is 1 to 100 (per search,
  or assets listed). A value outside the allowed ones, or a tag no enabled source has, answers
  `error` (with the `allowed` values, or a `hint` for tags) and searches nothing. The CLI takes
  `search_assets <query>...` (one argument per search), `-k/--kind` in place of `-t/--type`,
  the new `--tag`, and repeats `-s`, `-k`, `--theme` and `--tag` for more values. To migrate,
  pass `kind_filter` where `type_filter` was and `queries=["..."]` where `query="..."` was.
  The bundled guides use the new form. Local mode and the AWS stack (SdpmData, SdpmRuntime,
  SdpmWebUi).
