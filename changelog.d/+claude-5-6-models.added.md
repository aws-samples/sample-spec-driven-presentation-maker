- **Claude Opus 5.6 and Claude Sonnet 5.6** (`global.anthropic.claude-opus-5-6`,
  `global.anthropic.claude-sonnet-5-6`). Both run with the extended-thinking profile (no
  `temperature`, prompt caching on), head the model list and replace Opus 5.5 and Sonnet 5.5
  in the Recommended group of `config.example.yaml`; the defaults are unchanged. An existing
  `infra/config.yaml` has to list them in `allowedModelIds` to offer them. The AWS stack
  (SdpmAgent).
