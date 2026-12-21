# Moving organisation assets into a pack

Read this page if you put your organisation's logos or icons on the AWS stack with
`scripts/upload_assets.py`. Those sources sit under `assets/<source>/` of the resource bucket,
next to the bundled catalogs, and the stack treats them as built-in sources. An
[organisation pack](../org-pack.md) is the place for them now: one folder you keep, checked
before every deploy, and deployed with its styles, templates and colour themes.

You do not have to move them right away. SdpmData's deploy replaces only the bundled catalogs
(`aws`, `material`, `lucide`), so the uploaded sources stay where they are. Keep the same source
name when you move one: decks refer to an asset as `assets:<source>/<key>`, and those
references keep working.

## Steps

1. **Copy the source into a pack.** Download what you uploaded into the pack's `assets/`,
   under the same source name, and write a `pack.yaml` if the pack is new:

   ```bash
   BUCKET=$(aws cloudformation describe-stacks --stack-name SdpmData \
     --query "Stacks[0].Outputs[?OutputKey=='ResourceBucketName'].OutputValue" --output text)
   aws s3 sync "s3://${BUCKET}/assets/my-brand/" ../acme-sdpm-pack/assets/my-brand/
   ```

   ```yaml
   # ../acme-sdpm-pack/pack.yaml
   format: 1
   name: Acme
   version: "2026.12.2"
   ```

2. **Check the pack.** Run in this repository's checkout (or `sdpm org check` where SDPM is
   installed):

   ```bash
   uv run python -m sdpm.knowledge.orgpack check ../acme-sdpm-pack
   ```

   A pack is stricter than the upload script in three places:

   - Only SVG, PNG and JPEG files are accepted. `upload_assets.py` also uploaded GIF and WebP
     files:

     ```console
     problem: assets/my-brand/badge.gif: Only SVG, PNG and JPEG files are accepted
     ```

     Convert such a file to PNG and change its `file` in `manifest.json`, or remove the file
     and its entry.
   - Every file in the source folder has to be named by `manifest.json`.
   - The manifest has no `managedBy` key.

   SVGs that the check sanitises are listed as notices; the deploy stores the sanitised
   files. When the check passes, it ends with `Acme v2026.12.2: passes`.

3. **Deploy the pack.** Name it in `infra/config.yaml` and deploy the `SdpmOrg` stack alone:

   ```yaml
   org:
     dir: ../acme-sdpm-pack
   ```

   ```bash
   bash scripts/deploy.sh --stack "SdpmOrg --exclusively"
   ```

4. **Check the Web UI.** On the Assets page the source is now listed under **Standard** as the
   pack's. While the old copy is still in `assets/my-brand/`, two sources have the same name:
   the pack's is used (the old copy counts as built-in, and the pack ranks above built-in) and
   is the only one in search results. The old one is listed dimmed with "The standard source
   of the same name is used". The files are the same, so decks show the same assets.

5. **Remove the old location:**

   ```bash
   aws s3 rm "s3://${BUCKET}/assets/my-brand/" --recursive
   ```

   The Web UI's search may list the old source for up to an hour, until the API's copy of the
   built-in catalog expires. Builds list the bucket each time and are not affected.

Do the same for each source you uploaded. When all of them are in the pack, nothing more is
needed from `scripts/upload_assets.py`.

## Templates

`scripts/upload_template.py` was removed. It wrote templates to `templates/` of the resource
bucket, which SdpmData's deploy replaces with the bundled templates, so an uploaded template
disappeared on the next deploy. Put a template for everyone in the pack's `templates/`
(`<name>.pptx`, with an optional `<name>.md` description) and deploy the pack. Each person can
still upload their own templates on the Templates page.

## Local mode

A source your organisation handed out for Local mode, placed under `<user-config>/assets/` or
named in `extra_sources`, can move into the pack too. After the pack is installed
(`sdpm org install`), remove the old folder or the `extra_sources` entry, so that only one
source has the name. While both exist, a reference with its source (`assets:<source>/<key>`)
uses your copy, and a reference by name alone can find the pack's.
