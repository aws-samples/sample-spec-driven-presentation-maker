- **The Web UI adds assets through one dialog built for a hundred files at once.** "Add
  assets" (or a drop or paste on the Assets page) opens a large dialog in place of the import
  tray: a six-column grid, one destination (a new source can be named on the spot), the
  folder name as a tag of every file shown once, a bar for the selected files (names from a
  pattern such as `office-{number}`, kind and background in one click, tags), one file
  opened for keyboard naming (Enter goes to the next file), tag suggestions from the
  destination, byte-identical files noted, and files that cannot be added dimmed at the end.
  File names are kept as the first alias, the label shown (Japanese ones included), and
  searched by the agent; the reference key is made when saving (`logo_final(2)` →
  `logo_final-2`, other names `asset-<n>`). The result folds into one line on the page. API
  users: register items take a `key` and optional `aliases`, and
  `GET /assets/tags?source=S` answers
  `{"tags": [{"tag", "count", "lastUsed"}]}`; `tags` is now a reserved source name. Local
  mode and the AWS stack (SdpmRuntime, SdpmWebUi, Web UI via `scripts/deploy_webui.sh`).
