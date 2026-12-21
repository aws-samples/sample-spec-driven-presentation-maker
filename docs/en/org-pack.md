[English](org-pack.md) | [日本語](../ja/org-pack.md)

# Organisation pack

An organisation pack is one folder (or a zip of it) that gives everyone in an organisation
the same styles, templates, colour themes and asset sources. Its policy can hide built-in
items and name the default style, template and theme. The same pack works in Local mode,
where each person installs it on their machine, and on the AWS stack, where an operator
deploys it once for every user.

People see the pack's items next to the built-in ones. The Web UI lists both together as
**Standard**, and the agent's tools mark the pack's items with `kind: "org"`.

- [What a pack holds](#what-a-pack-holds)
- [Check a pack](#check-a-pack)
- [Local mode](#local-mode)
- [AWS stack](#aws-stack)
- [What people see](#what-people-see)
- [Change and retire items](#change-and-retire-items)
- [Security model](#security-model)

---

## What a pack holds

```
acme-pack/
├── pack.yaml                    required: the pack's name and version
├── policy.yaml                  optional: what to hide, the defaults
├── styles/<name>.html           styles
├── templates/<name>.pptx        templates
├── templates/<name>.md          optional: a template's description, plain text
├── themes/<id>.json             colour themes (format 1)
├── assets/<source>/manifest.json  an asset source (sdpm-assets/2) and the files it names
└── README.md, LICENSE*, NOTICE*  optional; not read and not deployed
```

Any other name at the top of the pack is refused (`unknown entry 'scripts/'`). Names that
start with `.` (`.git/`, `.DS_Store`) and `__MACOSX/` are skipped. A folder you do not use can
be left out: a pack with only `pack.yaml` and `policy.yaml`, which hides some built-in items,
is a valid pack. A zip has `pack.yaml` at its top, or at the top of its one folder (the zip
GitHub's **Download ZIP** makes).

### `pack.yaml`

```yaml
format: 1
name: Acme
version: "2026.12.1"
description: Acme's standard decks
```

| Key | Rule |
|---|---|
| `format` | Required. `1`. A higher number is refused with "update sdpm" |
| `name` | Required. 1 to 60 characters, no control characters |
| `version` | Required. 1 to 32 characters of `0-9`, `A-Z`, `a-z`, `.`, `+` and `-`. sdpm reads it as written; quote it if other YAML tools also read the file |
| `description` | Optional. Up to 500 characters; line breaks are allowed |

Any other key is refused (`pack.yaml: homepage: is not a key of format 1`). sdpm shows the
pack as "Acme v2026.12.1".

### `policy.yaml`

```yaml
format: 1
hide:
  styles: [racing]
  themes: [gruvbox]
defaultStyle: acme-report
defaultTemplate: acme-16x9
defaultTheme: acme
```

| Key | Rule |
|---|---|
| `format` | Required. `1` |
| `hide.styles`, `hide.templates`, `hide.themes` | Names of built-in items or of this pack's items, up to 200 each, each listed once |
| `hide.assetSources` | Names of built-in sources (`aws`, `material`, `lucide`) or of this pack's sources, up to 50 |
| `hide.assets` | `<source>/<key>` of single assets, up to 2,000. For this pack's sources the asset has to exist. For a built-in source the key is checked only where that catalog is installed, and a missing key is a notice |
| `defaultStyle`, `defaultTemplate`, `defaultTheme` | A style, template or theme that stays visible: this pack's, or a built-in one the policy does not hide |

After hiding, at least one style, one template and one theme have to stay visible. A name
the policy does not know is refused, so a typing mistake does not leave an item visible that
you meant to hide.

YAML is read with every value as text: `no` stays `no` and a date stays text. Anchors,
aliases, tags and duplicate keys are refused.

### Files, names and limits

| Item | Name | Limits | Content |
|---|---|---|---|
| Style `styles/<name>.html` | 1 to 64 of `A-Z`, `a-z`, `0-9`, `_` and `-` | 512 KiB a file, 200 styles | UTF-8 HTML in the [style format](custom-template.md#custom-styles); its `<title>` is its description. The [style rules](#security-model) below apply |
| Template `templates/<name>.pptx` | 1 to 64 of `A-Z`, `a-z`, `0-9`, `_ . ( ) -` and space, starting with a letter or digit, not ending in a space | 50 MiB a file, 100 templates | No macros, ActiveX controls, embedded binaries or external links other than hyperlinks; `analyze_template` has to read it |
| Template description `templates/<name>.md` | The template's name | 4 KiB | UTF-8 plain text, up to 500 characters. It is shown as text, never as HTML or Markdown |
| Colour theme `themes/<id>.json` | The theme's `id` (`[a-z][a-z0-9-]{0,31}`); the file name and the `id` inside are the same | 32 KiB a file, 16 themes | [Theme format 1](architecture.md#colour-themes); it has to pass the same checks as the bundled themes |
| Asset source `assets/<source>/` | 1 to 32 of `a-z`, `0-9` and `-`, starting and ending with a letter or digit. `icons-legacy` and the route words (`items`, `sources`, `names`, `tags`, `search`, `upload-url`, `file`, `enable`) are refused | 50 sources | A [`sdpm-assets/2` manifest](custom-template.md#the-manifest-format-sdpm-assets2) whose `source`, if written, is the folder name, and which has no `managedBy` |
| Asset file | The manifest's `file` | 5 MiB and 40 million pixels a file | SVG, PNG or JPEG. Every file in the folder has to be named by the manifest. SVGs are sanitised |
| `pack.yaml`, `policy.yaml` | | 16 KiB, 64 KiB | |
| The whole pack | | 5,000 files, 500 MiB unpacked, a zip of 200 MiB | |

A pack item may have the name of a built-in item. The check then gives a notice, and the
pack's item is used in its place. To change a built-in item for your organisation, the
recommended way is to copy it under a new name and hide the original in `policy.yaml`: decks
that already use the built-in item keep it.

---

## Check a pack

`sdpm org check` runs every check that installing or deploying runs, and writes nothing. Run
it before you hand out a new version:

```console
$ sdpm org check acme-pack
notice: assets/acme/logo.svg: sanitising changes the SVG (removes changes); the sanitised SVG is used; read through org_dir this SVG is left out, and --clean rewrites it
Acme v2026.12.1: passes
```

It takes a folder or a zip, and exits with 0 when the pack passes, 1 when it has a problem, and
2 on a wrong command line. A **problem** is a reason to refuse the pack; every problem is
listed, not only the first:

```console
$ sdpm org check broken-pack
problem: styles/acme-report.html: <script> is not accepted
problem: policy.yaml: hide.styles: 'acme-reprot' is neither a built-in style nor one of this pack's
problem: policy.yaml: defaultStyle: 'racing' is not a visible style
notice: assets/acme/logo.svg: sanitising changes the SVG (removes changes); the sanitised SVG is used; read through org_dir this SVG is left out, and --clean rewrites it
Acme v2026.12.1: 3 problems
```

A **notice** never stops the pack. Two are common:

- An item with the name of a built-in one:
  `notice: styles/report.html: 'report' is also a built-in style; the organisation's one is used`.
- An SVG that sanitising changes. Installing and deploying store the sanitised SVG, so this
  is only a notice for a zip. A folder read through [`org_dir`](#a-pack-folder-you-keep-org_dir)
  is served as it is, so there the SVG is left out. `--clean` rewrites such SVGs in the folder
  (a folder only; a zip with `--clean` exits with 2), and the change shows in `git diff`:

  ```console
  $ sdpm org check --clean acme-work
  cleaned: assets/acme/logo.svg
  Acme v2026.12.1: passes
  ```

Without the `sdpm` command (on a deployment machine with a checkout of this repository), the
same check is `uv run python -m sdpm.knowledge.orgpack check <pack>`, run in the checkout.

---

## Local mode

### Install from a zip

```console
$ sdpm org install acme-pack.zip
Installed Acme v2026.12.1 (1 style, 1 template, 1 theme, 1 asset source)
notice: assets/acme/logo.svg: sanitising changes the SVG (removes changes); the sanitised SVG is used
```

The zip is checked and built in a staging folder first. Only a pack that passes replaces the
installed one, so a zip that is refused leaves the installed pack as it was:

```console
$ sdpm org install broken-pack.zip
problem: styles/acme-report.html: <script> is not accepted
problem: policy.yaml: hide.styles: 'acme-reprot' is neither a built-in style nor one of this pack's
problem: policy.yaml: defaultStyle: 'racing' is not a visible style
pack_invalid: broken-pack.zip: 3 problems; nothing was installed
```

Installing the same pack again says `Acme v2026.12.1 is already installed`. A new version is
installed the same way. The pack goes to `<user-config>/org/` (`~/.config/sdpm/org/` on macOS
and Linux, `%APPDATA%\sdpm\org\` on Windows). The MCP server and the Web UI pick it up within a
couple of seconds, with no restart.

In the Web UI, **Settings** → **Organization pack** does the same: drop the zip on the drop
zone or use **Choose a file**. With a pack installed, the section shows its name, version,
description and install date, with **Replace with a new zip** and **Remove**. The reasons a zip
was refused, and the installed pack's problems and notices, are listed there too. The Web UI
accepts a zip of up to 200 MiB, as the command does.

### Status and removal

```console
$ sdpm org status
Acme v2026.12.1 (installed 2026-12-21)
  location /Users/you/.config/sdpm/org
  mode installed
```

`sdpm org status --json` prints the same as JSON. `mode` is `installed`, `folder` (read from
`org_dir`), `unmarked` or `none`. `sdpm org status` exits with 0 even when the pack has
problems; `sdpm doctor` reports them in its **Organisation pack** section and exits with 1:

```console
$ sdpm doctor
...
Organisation pack:
  ✓ Acme v2026.12.1 — /Users/you/.config/sdpm/org
```

A folder you unpacked into `<user-config>/org/` by hand is not read, because only
`sdpm org install` checks the zip and sanitises its SVGs:

```console
$ sdpm org status
No organisation pack.
  location /Users/you/.config/sdpm/org
  mode unmarked
notice: /Users/you/.config/sdpm/org was not installed with sdpm org install and is not read; install the pack with: sdpm org install <zip>
```

`sdpm org remove` asks first in a terminal. Without a terminal it needs `--yes`:

```console
$ sdpm org remove --yes
Removed the organisation pack.
```

Decks that use the pack's items no longer find them after a removal (see
[Change and retire items](#change-and-retire-items)).

### A pack folder you keep (`org_dir`)

The people who make the pack can read it straight from a working copy (a git clone, say)
instead of installing zips. Name the folder by its full path in `<user-config>/config.json`:

```json
{
  "org_dir": "/Users/you/src/acme-pack"
}
```

sdpm then reads that folder, checks it every time it changes, and leaves out each item that
has a problem (the rest stays in use). A relative path is a problem, since every sdpm process
runs in a folder of its own. Edits show within a couple of seconds.

```console
$ sdpm org status
Acme v2026.12.1
  location /Users/you/src/acme-pack
  mode folder
problem: assets/acme/logo.svg: the SVG would be changed by sanitising; run `sdpm org check --clean <dir>` and commit the cleaned file
```

While `org_dir` is set, installing is refused (remove `org_dir` to install a pack). The Web
UI's section shows "Reading from <path>" and the folder's problems and notices, and offers no
install, replace or remove:

```console
$ sdpm org install acme-pack.zip
managed_elsewhere: This machine reads its organisation pack from /Users/you/src/acme-pack (org_dir in config.json); remove org_dir to install a pack
```

---

## AWS stack

### Deploy a pack

1. Keep the pack (folder or zip) outside this repository, and name it in `infra/config.yaml`:

   ```yaml
   org:
     dir: ../acme-sdpm-pack        # relative to the repository root, or absolute; ~ is expanded
   ```

2. Check it: `sdpm org check ../acme-sdpm-pack`, or
   `uv run python -m sdpm.knowledge.orgpack check ../acme-sdpm-pack` in the checkout.
3. Deploy it:

   ```bash
   bash scripts/deploy.sh --stack "SdpmOrg --exclusively"
   ```

With `deploy.sh` this is the only way to deploy a pack: it adds the pack to what it uploads to
CodeBuild only when `--stack` names `SdpmOrg`. A plain `deploy.sh` (every stack) or one that
names other stacks leaves the deployed pack as it is, so an update of the repository never
fails because of the pack. Deploy the pack again after updating the repository: a newer
release may check more.

Before anything is uploaded, `deploy.sh` stops (exit 1) when `org.dir` is not set, when the
path does not exist or is neither a folder nor a `.zip`, when a pack folder contains symbolic
links, or when the source zip with the pack would be larger than 900 MB (CloudShell has 1 GB):

```console
$ bash scripts/deploy.sh --stack "SdpmOrg --exclusively"
ERROR: --stack names SdpmOrg, but org.dir is not set in infra/config.yaml.
Nothing was uploaded.
```

In CodeBuild, synth checks and builds the pack with the same code as `sdpm org check`, so a
pack that does not pass stops the deploy before anything is written. The `SdpmOrg` stack
then syncs the built pack into `org/` of the resource bucket (files the new version no longer
has are deleted) and writes `org/version.json` last. The Web UI's API and the MCP server look
at `org/version.json` at most every 15 seconds and read the pack again when it changed, so the
new version reaches every user within about 15 seconds of the deploy, with no other stack to
redeploy. `SdpmOrg` uses SdpmData's resource bucket and does not change SdpmData.

**Local CDK commands.** When `org.dir` is set, every CDK command that bundles all stacks
(`cdk deploy --all`, `cdk synth`, `cdk diff`, `cdk deploy <stack>` without `--exclusively`)
also checks and builds the pack, and stops when it does not pass. To leave the pack out, name
the stacks with `--exclusively`, or set `SDPM_ORG_PACK` to an empty value:

```console
$ SDPM_ORG_PACK= npx cdk ls
SdpmAuth
SdpmData
SdpmRuntime
```

With `org.dir` set and no `SDPM_ORG_PACK`, the same list includes `SdpmOrg`.
`SDPM_ORG_PACK=<path>` takes the place of `org.dir`. Building the pack needs
[uv](https://docs.astral.sh/uv/).

### Remove a pack from the AWS stack

Deleting the `SdpmOrg` stack leaves `org/` in the resource bucket, on purpose: a replaced
deployment resource would otherwise delete the new content. Remove a pack in this order:

1. Remove `org:` from `infra/config.yaml`, so no later `cdk deploy --all` creates `SdpmOrg`
   again.
2. Delete the stack. This runs no synth, so it works even when the pack no longer passes the
   checks:

   ```bash
   aws cloudformation delete-stack --stack-name SdpmOrg
   aws cloudformation wait stack-delete-complete --stack-name SdpmOrg
   ```

3. Find the resource bucket and remove the marker first. Within 15 seconds the readers see that
   it is gone and stop using the pack:

   ```bash
   BUCKET=$(aws cloudformation describe-stacks --stack-name SdpmData \
     --query "Stacks[0].Outputs[?OutputKey=='ResourceBucketName'].OutputValue" --output text)
   aws s3 rm "s3://${BUCKET}/org/version.json"
   ```

4. Remove the rest:

   ```bash
   aws s3 rm "s3://${BUCKET}/org/" --recursive
   ```

`deploy.sh --destroy` deletes `SdpmOrg` first and then the other stacks.

---

## What people see

**The agent.** `list_styles`, `list_templates` and the catalogues of `start_presentation` and
`start_style` list the pack's styles and templates with `kind: "org"`. The policy's default
style and template come first with `default: true`, and the agent takes them unless the brief
or the user names another. `search_assets` marks the pack's assets with `owner: "org"`.
Hidden items are not in these lists or in search results.

**The Web UI** (Local mode and the AWS stack):

- The Styles, Templates and Assets pages and the MCP Apps style gallery show the pack's items
  and the built-in ones as one group, **Standard** (**Standard Styles**, **Standard
  Templates**): the default first with a **Default** mark, then the pack's other items, then
  the built-in ones. Hand-placed asset sources stay under **External**.
- The `/` picker has no **Standard** group: it lists items under their kind (**Prompt**, **Template**, **Style**,
  **Format**). Within a kind, the default comes first with a **Default** mark, then the
  person's own items (their templates and styles carry a **Custom** mark), then the pack's,
  then the built-in ones.
- The pack's items cannot be edited or deleted there. Each person can hide them for
  themselves, as they hide built-in items, and add a note to a pack template. A template's
  description is the person's note, or the pack's `templates/<name>.md` when there is none.
- **Settings** → **Appearance** lists the pack's colour themes first. The policy's default
  theme applies until a person chooses another; their choice is kept in the browser. A browser
  that opens the Web UI for the first time shows the product's default theme until the pack
  has been read, then the pack's default.
- **Settings** → **Organization pack**: in Local mode, install, replace and remove (see
  [Local mode](#local-mode)); on the AWS stack, one read-only line with the deployed pack's
  name and version, or "No organization pack".

**Names.** When a name is in more than one place, a person's own item wins over the pack's,
and the pack's wins over a built-in one. A person cannot give a new style, template or asset
source a name the pack uses, or rename a style or template to one ("Your organization uses
this name. Choose another."). When a pack adds a name that someone already uses for their own
style or template, their item stays in use, and the Styles or Templates page says that it
hides a standard item of the same name. Renaming it makes the pack's item visible.

**Asset references.** `assets:<source>/<key>` looks in the highest place first (a person's own
source, then the pack's, then the built-in one) and falls back to the next when the key is not
there. A reference by name only (`icons:logo`) keeps its earlier answer: it finds the
organisation pack after the built-in sources (see
[Priority order](custom-template.md#priority-order)).

---

## Change and retire items

- Raise `version` in `pack.yaml` for each release of the pack, check it, and install or deploy
  it again. An install of the same content says "already installed".
- **Retire an item by hiding it** in `policy.yaml`, not by deleting it. A hidden item leaves
  every list, search and picker, but a deck that names it still builds. A deck that uses an
  item removed from the pack loses it, as a deck does when its template is deleted.
- To change an item that decks already use, add the new version under a new name, make it
  the default if it should be, and hide the old one.
- A later sdpm release may add a built-in item with the name of one of the pack's items. The
  pack's item keeps being used; `sdpm org status`, `sdpm doctor` and the check report it.
  When a later release no longer has a built-in item the policy hides, reading the pack skips
  the name with a notice; the next install or deploy refuses it until the policy is fixed.

---

## Security model

A pack can come from outside the organisation, and each person installs it on their own
machine. Two things protect them.

**The checks report problems early.** `sdpm org check`, `sdpm org install`, the Web UI's
install and the cloud deploy run the same checks: the zip cannot write outside its folder
(paths, links, sizes and compression ratios are limited); YAML has no anchors or tags; SVGs
are sanitised, and an SVG with scripts is refused; a template with macros, ActiveX controls,
embedded binaries or external links is refused; a theme is a table of colour values and has
to pass the contrast checks; a style may hold no script, no element that loads anything and
no URL other than `#…` or an inline `data:` image. These rules tell the pack's author about a
problem before anyone gets the pack. They are not what keeps a style from running code or
contacting other sites.

**The boundary for style HTML is a Content-Security-Policy.** Every frame that shows a style's
HTML, in the Web UI and in the MCP Apps views, opens its document with the `style-frame`
policy: no scripts, no requests of any kind, inline styles only, `data:` images and fonts
only, no `<base>` and no forms. It applies to built-in, pack and personal styles alike
([HTML Deck Security](architecture.md#html-deck-security)).

Also:

- In an HTML deck, a pack's SVG is placed as an image, never inline, so its CSS cannot reach
  the rest of the deck.
- On the AWS stack the Web UI's API and the MCP server can only read the resource bucket;
  only the `SdpmOrg` deployment writes `org/`. `GET /org-pack` needs a signed-in user.
- In Local mode only `sdpm org install` and `sdpm org remove` (and the same actions in
  Settings) write the pack folder. The Local Web UI listens on `127.0.0.1`, and its install
  route takes `application/zip` from the same origin only.

---

## Related documents

- [Moving organisation assets into a pack](migration/org-pack.md): assets uploaded with
  `scripts/upload_assets.py`
- [Custom templates, styles and assets](custom-template.md): the style, template and manifest
  formats
- [Architecture](architecture.md): colour themes, storage and asset resolution
