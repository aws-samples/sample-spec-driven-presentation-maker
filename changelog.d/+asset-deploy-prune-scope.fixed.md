- **An SdpmData deploy no longer deletes the asset sources an organization uploaded.**
  The bundled icon catalogs were deployed to `assets/` with CDK's default prune, so every
  deploy deleted each `assets/<source>/` that `scripts/upload_assets.py` had put there.
  Each bundled catalog now deploys into its own prefix (`assets/aws/`, `assets/material/`)
  and prunes only there, and `upload_assets.py` refuses those names as `--source`. AWS
  stack: redeploy SdpmData; sources already deleted by an earlier deploy need uploading
  again.
