- **An organisation pack can be deployed to the AWS stack (SdpmOrg).** Set `org.dir` in
  `infra/config.yaml` to the pack folder or zip and run
  `bash scripts/deploy.sh --stack "SdpmOrg --exclusively"`: synth checks and builds the pack
  (it stops when the pack does not pass) and the new SdpmOrg stack syncs it into `org/` of the
  resource bucket, writing `org/version.json` last. A plain `deploy.sh`, or one that names
  other stacks, leaves the pack alone. Local CDK commands that bundle every stack also build
  the pack when `org.dir` is set; `SDPM_ORG_PACK= cdk deploy --all` leaves it out, and
  `SDPM_ORG_PACK=<path>` takes the place of `org.dir`. Building the pack needs uv. SdpmOrg
  uses SdpmData's existing exports, so SdpmData does not change; `deploy.sh --destroy`
  deletes SdpmOrg first, then the other stacks. The check's notices (an organisation item
  with the same name as a built-in, cleaned SVGs) are shown during synth. Nothing reads `org/` yet:
  the API and the MCP server read the pack in a later release.
