- **`scripts/upload_template.py`.** The templates it uploaded went to `templates/` of the
  resource bucket, which the next SdpmData deploy replaced with the bundled templates. Put a
  template for everyone in your deployment in the organisation pack's `templates/` and deploy
  it with `bash scripts/deploy.sh --stack "SdpmOrg --exclusively"` (docs/en/org-pack.md); each
  user still uploads their own on the Templates page. AWS stack.
