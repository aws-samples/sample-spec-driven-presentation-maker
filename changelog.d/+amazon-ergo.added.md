- **Amazon Ergo-1.0 can be picked as a Chat model** (`global.amazon.ergo-1.0`, #758). It is
  not offered for Create, and a Create model set to it falls back to the default Create
  model. It reads text only, so before each call the agent shows it a short note in place
  of every image (slide previews, fetched or attached images); the chat's history keeps the
  images. A chat can switch between Ergo and the other models in either direction. Ergo
  always reasons, and its reasoning counts as output, so short replies cost more output
  tokens than their text suggests. It is called through its global cross-Region inference
  profile. Where the account has no access to it, every call fails with "The provided model
  identifier is invalid." AWS stack (SdpmAgent and SdpmWebUi).
