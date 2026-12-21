[English](../en/org-pack.md) | [日本語](org-pack.md)

# 組織パック

組織パックは、組織の全員に同じスタイル・テンプレート・配色・アセットのソースを配るための 1 つのフォルダー
（またはその zip）です。方針（`policy.yaml`）で組み込みのアイテムを隠し、既定のスタイル・テンプレート・配色を
決められます。同じパックが Local モードでも AWS スタックでも使えます。Local モードでは各自が自分のマシンに
インストールし、AWS スタックでは運用者が全員のために 1 回デプロイします。

パックのアイテムは組み込みのアイテムと並んで見えます。Web UI は両方をまとめて **標準** と表示し、エージェントの
ツールはパックのアイテムに `kind: "org"` を付けます。

- [パックの中身](#パックの中身)
- [パックを検査する](#パックを検査する)
- [Local モード](#local-モード)
- [AWS スタック](#aws-スタック)
- [使う人に見えるもの](#使う人に見えるもの)
- [アイテムを変える・引退させる](#アイテムを変える引退させる)
- [セキュリティの考え方](#セキュリティの考え方)

---

## パックの中身

```
acme-pack/
├── pack.yaml                    必須: パックの名前と版
├── policy.yaml                  任意: 隠すもの、既定
├── styles/<name>.html           スタイル
├── templates/<name>.pptx        テンプレート
├── templates/<name>.md          任意: テンプレートの説明（ただの文字）
├── themes/<id>.json             配色（形式 1）
├── assets/<source>/manifest.json  アセットのソース（sdpm-assets/2）と、そこに載ったファイル
└── README.md, LICENSE*, NOTICE*  任意。読まず、配りません
```

パックの直下にこれ以外の名前があると断ります（`unknown entry 'scripts/'`）。`.` で始まる名前（`.git/`、
`.DS_Store`）と `__MACOSX/` は読みません。使わないフォルダーはなくて構いません。`pack.yaml` と `policy.yaml`
だけで組み込みのアイテムを隠すパックも正しい形です。zip は、直下に `pack.yaml` があるか、ただ 1 つのフォルダーの
直下に `pack.yaml` があるもの（GitHub の **Download ZIP** で作った zip）を受け付けます。

### `pack.yaml`

```yaml
format: 1
name: Acme
version: "2026.12.1"
description: Acme's standard decks
```

| キー | 規則 |
|---|---|
| `format` | 必須。`1`。これより大きい数は「update sdpm」で断ります |
| `name` | 必須。1〜60 文字、制御文字なし |
| `version` | 必須。`0-9`、`A-Z`、`a-z`、`.`、`+`、`-` の 1〜32 文字。sdpm は書いたとおりに読みます。ほかの YAML のツールでも読むなら引用符で囲んでください |
| `description` | 任意。500 文字まで。改行は使えます |

ほかのキーは断ります（`pack.yaml: homepage: is not a key of format 1`）。sdpm はパックを「Acme v2026.12.1」と
表示します。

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

| キー | 規則 |
|---|---|
| `format` | 必須。`1` |
| `hide.styles`、`hide.templates`、`hide.themes` | 組み込みかこのパックのアイテムの名前。それぞれ 200 個まで、同じ名前は 1 回だけ |
| `hide.assetSources` | 組み込みのソース（`aws`、`material`、`lucide`）かこのパックのソースの名前。50 個まで |
| `hide.assets` | アセット 1 つずつの `<source>/<key>`。2,000 個まで。このパックのソースなら、そのアセットがあること。組み込みのソースなら、そのカタログが入っている環境でだけキーを確かめ、ないキーはお知らせにします |
| `defaultStyle`、`defaultTemplate`、`defaultTheme` | 見えたままのスタイル・テンプレート・配色。このパックのものか、方針で隠していない組み込みのもの |

隠したあとに、スタイル・テンプレート・配色が少なくとも 1 つずつ見えたまま残る必要があります。方針が知らない
名前は断るので、打ち間違いで「隠したつもり」のアイテムが残ることはありません。

YAML の値はすべて文字として読みます。`no` は `no` のまま、日付も文字のままです。アンカー・エイリアス・タグ・
重複したキーは断ります。

### ファイル・名前・上限

| アイテム | 名前 | 上限 | 中身 |
|---|---|---|---|
| スタイル `styles/<name>.html` | `A-Z`、`a-z`、`0-9`、`_`、`-` の 1〜64 文字 | 1 ファイル 512 KiB、200 個 | [スタイルの形式](custom-template.md#カスタムスタイル)の UTF-8 の HTML。`<title>` が説明になります。下の[スタイルの規則](#セキュリティの考え方)がかかります |
| テンプレート `templates/<name>.pptx` | `A-Z`、`a-z`、`0-9`、`_ . ( ) -` と空白の 1〜64 文字。英数字で始まり、空白で終わらない | 1 ファイル 50 MiB、100 個 | マクロ、ActiveX コントロール、埋め込みのバイナリ、ハイパーリンク以外の外部リンクがないこと。`analyze_template` で読めること |
| テンプレートの説明 `templates/<name>.md` | テンプレートと同じ名前 | 4 KiB | UTF-8 のただの文字で 500 文字まで。HTML や Markdown にはせず、文字として表示します |
| 配色 `themes/<id>.json` | 配色の `id`（`[a-z][a-z0-9-]{0,31}`）。ファイル名と中の `id` が同じ | 1 ファイル 32 KiB、16 個 | [配色の形式 1](../en/architecture.md#colour-themes)（英語）。同梱の配色と同じ検査を通ること |
| アセットのソース `assets/<source>/` | `a-z`、`0-9`、`-` の 1〜32 文字。英数字で始まり英数字で終わる。`icons-legacy` とルートの語（`items`、`sources`、`names`、`tags`、`search`、`upload-url`、`file`、`enable`）は断ります | 50 個 | [`sdpm-assets/2` の manifest](custom-template.md#manifest-の形式sdpm-assets2)。`source` を書くならフォルダー名と同じ。`managedBy` は書かない |
| アセットのファイル | manifest の `file` | 1 ファイル 5 MiB、4,000 万画素 | SVG・PNG・JPEG。フォルダーの中のファイルはすべて manifest に載っていること。SVG は無害化します |
| `pack.yaml`、`policy.yaml` | | 16 KiB、64 KiB | |
| パック全体 | | 5,000 ファイル、展開後 500 MiB、zip で 200 MiB | |

パックのアイテムは組み込みのアイテムと同じ名前でも構いません。その場合は検査がお知らせを出し、組み込みの
代わりにパックのアイテムが使われます。組み込みのアイテムを組織向けに変えるときのおすすめは、別の名前で
コピーし、元のものを `policy.yaml` で隠すことです。組み込みのものを使っている既存のデッキはそのまま変わりません。

---

## パックを検査する

`sdpm org check` は、インストールするときやデプロイするときと同じ検査をすべて行い、何も書きません。新しい版を配る前に
実行してください。

```console
$ sdpm org check acme-pack
notice: assets/acme/logo.svg: sanitising changes the SVG (removes changes); the sanitised SVG is used; read through org_dir this SVG is left out, and --clean rewrites it
Acme v2026.12.1: passes
```

フォルダーも zip も受け付けます。終了コードは、通れば 0、問題があれば 1、コマンドラインが違えば 2 です。
**problem**（問題）はパックを断る理由で、最初の 1 つだけでなく全部を出します。

```console
$ sdpm org check broken-pack
problem: styles/acme-report.html: <script> is not accepted
problem: policy.yaml: hide.styles: 'acme-reprot' is neither a built-in style nor one of this pack's
problem: policy.yaml: defaultStyle: 'racing' is not a visible style
notice: assets/acme/logo.svg: sanitising changes the SVG (removes changes); the sanitised SVG is used; read through org_dir this SVG is left out, and --clean rewrites it
Acme v2026.12.1: 3 problems
```

**notice**（お知らせ）でパックが止まることはありません。よく出るのは次の 2 つです。

- 組み込みと同じ名前のアイテム:
  `notice: styles/report.html: 'report' is also a built-in style; the organisation's one is used`
- 無害化でバイトが変わる SVG。インストールするときとデプロイするときは無害化した SVG を保存するので、zip ではお知らせ
  だけです。[`org_dir`](#自分で管理するフォルダーorg_dir) で読むフォルダーはそのまま配るので、その SVG は
  外れます。`--clean` はフォルダーの中のその SVG を書き換えます（フォルダーだけ。zip に `--clean` を付けると
  終了コード 2）。変更は `git diff` で確かめられます。

  ```console
  $ sdpm org check --clean acme-work
  cleaned: assets/acme/logo.svg
  Acme v2026.12.1: passes
  ```

`sdpm` コマンドのない環境（このリポジトリの checkout があるデプロイ用のマシンなど）では、checkout の中で
`uv run python -m sdpm.knowledge.orgpack check <pack>` が同じ検査です。

---

## Local モード

### zip からインストールする

```console
$ sdpm org install acme-pack.zip
Installed Acme v2026.12.1 (1 style, 1 template, 1 theme, 1 asset source)
notice: assets/acme/logo.svg: sanitising changes the SVG (removes changes); the sanitised SVG is used
```

zip はまず作業用のフォルダーで検査とビルドをします。通ったパックだけがインストール済みのパックと入れ替わるので、
断られた zip ではインストール済みのパックがそのまま残ります。

```console
$ sdpm org install broken-pack.zip
problem: styles/acme-report.html: <script> is not accepted
problem: policy.yaml: hide.styles: 'acme-reprot' is neither a built-in style nor one of this pack's
problem: policy.yaml: defaultStyle: 'racing' is not a visible style
pack_invalid: broken-pack.zip: 3 problems; nothing was installed
```

同じパックをもう一度インストールすると `Acme v2026.12.1 is already installed` と出ます。新しい版も同じ方法で
インストールします。
パックは `<user-config>/org/`（macOS と Linux は `~/.config/sdpm/org/`、Windows は `%APPDATA%\sdpm\org\`）に
入ります。MCP サーバーと Web UI は数秒のうちにそれを使い、再起動は要りません。

Web UI では **設定** → **組織パック** で同じことができます。「組織パックの zip をここにドロップ」の欄に zip を
ドロップするか、**ファイルを選択** を使います。パックがインストールしてあると、名前・版・説明・インストール
した日と、**新しい zip で差し替え**、**削除** が出ます。zip が断られた理由と、インストール済みのパックの問題と
お知らせもここに並びます。Web UI もコマンドと同じく 200 MiB までの zip を受け付けます。

### 状態の確認と削除

```console
$ sdpm org status
Acme v2026.12.1 (installed 2026-12-21)
  location /Users/you/.config/sdpm/org
  mode installed
```

`sdpm org status --json` は同じ内容を JSON で出します。`mode` は `installed`、`folder`（`org_dir` から読む）、
`unmarked`、`none` のどれかです。`sdpm org status` はパックに問題があっても終了コード 0 で終わります。問題は
`sdpm doctor` が **Organisation pack** の節に出し、そのときは終了コード 1 になります。

```console
$ sdpm doctor
...
Organisation pack:
  ✓ Acme v2026.12.1 — /Users/you/.config/sdpm/org
```

`<user-config>/org/` に手で展開したフォルダーは読みません。zip を検査して SVG を無害化するのは
`sdpm org install` だけだからです。

```console
$ sdpm org status
No organisation pack.
  location /Users/you/.config/sdpm/org
  mode unmarked
notice: /Users/you/.config/sdpm/org was not installed with sdpm org install and is not read; install the pack with: sdpm org install <zip>
```

`sdpm org remove` は端末では先に確かめます。端末がなければ `--yes` が要ります。

```console
$ sdpm org remove --yes
Removed the organisation pack.
```

削除すると、パックのアイテムを使っているデッキはそれを見つけられなくなります（[アイテムを変える・引退させる](#アイテムを変える引退させる)）。

### 自分で管理するフォルダー（`org_dir`）

パックを作る人は、zip をインストールする代わりに作業コピー（git の clone など）から直接読めます。
`<user-config>/config.json` にフォルダーをフルパスで書きます。

```json
{
  "org_dir": "/Users/you/src/acme-pack"
}
```

sdpm はそのフォルダーを読み、変わるたびに検査し、問題のあるアイテムだけを外します（残りは使います）。
相対パスは問題になります。sdpm のプロセスはそれぞれ別のフォルダーで動くためです。編集は数秒のうちに反映されます。

```console
$ sdpm org status
Acme v2026.12.1
  location /Users/you/src/acme-pack
  mode folder
problem: assets/acme/logo.svg: the SVG would be changed by sanitising; run `sdpm org check --clean <dir>` and commit the cleaned file
```

`org_dir` を設定している間は、インストールを断ります（パックをインストールするには `org_dir` を外します）。
Web UI の節には「<path> から読み込み中」と、そのフォルダーの問題とお知らせが出ます。インストール・差し替え・
削除の操作は出ません。

```console
$ sdpm org install acme-pack.zip
managed_elsewhere: This machine reads its organisation pack from /Users/you/src/acme-pack (org_dir in config.json); remove org_dir to install a pack
```

---

## AWS スタック

### パックをデプロイする

1. パック（フォルダーか zip）をこのリポジトリの外に置き、`infra/config.yaml` に書きます。

   ```yaml
   org:
     dir: ../acme-sdpm-pack        # relative to the repository root, or absolute; ~ is expanded
   ```

2. 検査します。`sdpm org check ../acme-sdpm-pack`、または checkout の中で
   `uv run python -m sdpm.knowledge.orgpack check ../acme-sdpm-pack` です。
3. デプロイします。

   ```bash
   bash scripts/deploy.sh --stack "SdpmOrg --exclusively"
   ```

`deploy.sh` でパックをデプロイする方法はこれだけです。`deploy.sh` は、`--stack` が `SdpmOrg` を名指ししたときだけパックを
CodeBuild に送ります。`--stack` なしの `deploy.sh`（全スタック）や、ほかのスタックを名指ししたデプロイは、
デプロイ済みのパックに触りません。リポジトリの更新がパックのせいで止まることはありません。リポジトリを
更新したら、パックもデプロイし直してください。新しいリリースは検査が増えていることがあります。

`deploy.sh` は、何かを送る前に次の場合に止まります（終了コード 1）。`org.dir` がない、その場所がないか
フォルダーでも `.zip` でもない、パックのフォルダーにシンボリックリンクがある、パックを含むソースの zip が
900 MB を超える（CloudShell は 1 GB）。

```console
$ bash scripts/deploy.sh --stack "SdpmOrg --exclusively"
ERROR: --stack names SdpmOrg, but org.dir is not set in infra/config.yaml.
Nothing was uploaded.
```

CodeBuild の中では、synth が `sdpm org check` と同じコードでパックを検査してビルドします。通らないパックは
何かが書かれる前にデプロイを止めます。そのあと `SdpmOrg` スタックが、ビルドしたパックをリソースバケットの
`org/` に同期し（新しい版にないファイルは消します）、最後に `org/version.json` を書きます。Web UI の API と
MCP サーバーは `org/version.json` を 15 秒に 1 回まで確かめ、変わっていればパックを読み直します。新しい版は
デプロイから 15 秒ほどで全員に届き、ほかのスタックを出し直す必要はありません。`SdpmOrg` は SdpmData の
リソースバケットを使い、SdpmData は変えません。

**手元の CDK コマンド。** `org.dir` があると、全部のスタックをバンドルする CDK コマンド（`cdk deploy --all`、
`cdk synth`、`cdk diff`、`--exclusively` のない `cdk deploy <stack>`）もパックを検査・ビルドし、通らなければ
止まります。パックを外すには、`--exclusively` でスタックを名指しするか、`SDPM_ORG_PACK` を空の値にします。

```console
$ SDPM_ORG_PACK= npx cdk ls
SdpmAuth
SdpmData
SdpmRuntime
```

`org.dir` があって `SDPM_ORG_PACK` がなければ、同じ一覧に `SdpmOrg` が加わります。
`SDPM_ORG_PACK=<path>` は `org.dir` の代わりになります。パックのビルドには [uv](https://docs.astral.sh/uv/)
が要ります。

### AWS スタックからパックを外す

`SdpmOrg` スタックを消しても、リソースバケットの `org/` は残ります。デプロイのリソースが置き換わったときに、
新しい中身まで消さないための意図した動きです。パックを外すときは、次の順で行います。

1. `infra/config.yaml` から `org:` を外します。後で `cdk deploy --all` を実行しても `SdpmOrg` が作り直されません。
2. スタックを消します。synth をしないので、パックが今の検査に通らなくても消せます。

   ```bash
   aws cloudformation delete-stack --stack-name SdpmOrg
   aws cloudformation wait stack-delete-complete --stack-name SdpmOrg
   ```

3. リソースバケットを調べ、先に目印を消します。15 秒以内に読む側がそれに気づき、パックを使わなくなります。

   ```bash
   BUCKET=$(aws cloudformation describe-stacks --stack-name SdpmData \
     --query "Stacks[0].Outputs[?OutputKey=='ResourceBucketName'].OutputValue" --output text)
   aws s3 rm "s3://${BUCKET}/org/version.json"
   ```

4. 残りを消します。

   ```bash
   aws s3 rm "s3://${BUCKET}/org/" --recursive
   ```

`deploy.sh --destroy` は、先に `SdpmOrg` を消してから、ほかのスタックを消します。

---

## 使う人に見えるもの

**エージェント。** `list_styles`、`list_templates`、`start_presentation` と `start_style` の一覧は、パックの
スタイルとテンプレートに `kind: "org"` を付けて出します。方針の既定のスタイルとテンプレートは
`default: true` で先頭に来て、エージェントはブリーフや使う人がほかを指定しない限りそれを使います。
`search_assets` はパックのアセットに `owner: "org"` を付けます。隠したアイテムは、これらの一覧にも検索の結果にも
出ません。

**Web UI**（Local モードと AWS スタック）:

- スタイル・テンプレート・アセットの画面と MCP Apps のスタイルギャラリーは、パックのアイテムと組み込みの
  アイテムを 1 つの群 **標準**（**標準スタイル**、**標準テンプレート**）にまとめて出します。並びは既定
  （**既定** の印付き）、パックのほかのアイテム、組み込みの順です。手で置いたアセットのソースは **外部** の
  ままです。
- `/` のピッカーには **標準** の群がなく、種類ごと（**プロンプト**、**テンプレート**、**スタイル**、**形式**）に並びます。
  種類の中では、既定（**既定** の印付き）、自分のアイテム（テンプレートとスタイルには **カスタム** の印）、
  パックのもの、組み込みのものの順です。
- パックのアイテムはそこで編集も削除もできません。組み込みのアイテムと同じく各自が自分の一覧から隠せ、
  パックのテンプレートにメモも付けられます。テンプレートの説明は、自分のメモがあればメモ、なければパックの
  `templates/<name>.md` です。
- **設定** → **外観** では、パックの配色が先頭に並びます。方針の既定の配色は、自分で選ぶまで使われます。選んだ
  配色はブラウザーに保存されます。初めて Web UI を開いたブラウザーでは、パックを読むまで製品の既定の配色で
  描き、そのあとパックの既定に替わります。
- **設定** → **組織パック**: Local モードではインストール・差し替え・削除（[Local モード](#local-モード)）。
  AWS スタックでは、デプロイされたパックの名前と版か「組織パックはありません」の 1 行だけです（読み取り専用）。

**名前。** 同じ名前が複数の層にあるときは、自分のアイテムがパックのものより、パックのものが組み込みのものより
優先されます。パックが使っている名前で、新しいスタイル・テンプレート・アセットのソースを作ることや、スタイル・
テンプレートの名前をそれに変えることはできません（「この名前は組織が使っています。別の名前にしてください」）。
自分のスタイルやテンプレートがすでに使っている名前を後からパックが足したときは、自分のものが使われ続け、
スタイルやテンプレートの画面に、同じ名前の標準のアイテムが隠れていると出ます。名前を変えるとパックのものが
見えます。

**アセットの参照。** `assets:<source>/<key>` は上の層から探し（自分のソース、パックのソース、組み込みのソース）、
そのキーがなければ次の層を探します。名前だけの参照（`icons:logo`）の結果は今までと変わりません。組織パックは
組み込みのソースの後に探します（[優先順位](custom-template.md#優先順位)）。

---

## アイテムを変える・引退させる

- パックを出すたびに `pack.yaml` の `version` を上げ、検査してから、インストールし直すかデプロイし直します。中身が同じ
  なら「already installed」と出ます。
- **アイテムを引退させるときは、消さずに `policy.yaml` で隠します。** 隠したアイテムは一覧・検索・ピッカーから
  外れますが、名前で指定しているデッキはビルドできます。パックから消したアイテムを使うデッキは、テンプレートを
  消したときと同じく、そのアイテムを失います。
- デッキがすでに使っているアイテムを変えるときは、新しい版を別の名前で足し、必要なら既定にして、古いものを
  隠します。
- 後の sdpm のリリースが、パックのアイテムと同じ名前の組み込みのアイテムを足すことがあります。そのときも
  パックのアイテムが使われ続け、`sdpm org status`、`sdpm doctor`、検査がそれを知らせます。方針が隠している
  組み込みのアイテムが後のリリースでなくなったときは、読むときはお知らせを出してその名前を飛ばし、次にインストール・
  デプロイするときは方針を直すまで断ります。

---

## セキュリティの考え方

パックは組織の外から届くことがあり、各自が自分のマシンにインストールします。守りは 2 つです。

**検査は問題を早く知らせます。** `sdpm org check`、`sdpm org install`、Web UI でのインストール、クラウドへの
デプロイは同じ検査を行います。zip はフォルダーの外に書けません（パス、リンク、大きさ、圧縮率を制限します）。
YAML にアンカーやタグは使えません。SVG は無害化し、スクリプトを含む SVG は断ります。マクロ、ActiveX
コントロール、埋め込みのバイナリ、外部リンクを含むテンプレートは断ります。配色は色の値の表で、コントラストの
検査を通る必要があります。スタイルには、スクリプト、何かを読み込む要素、`#…` とインラインの `data:` の画像
以外の URL を置けません。これらの規則は、パックが誰かに届く前に作者へ問題を知らせるためのものです。スタイルが
コードを動かしたり外部と通信したりするのを止めているのは、これらの規則ではありません。

**スタイルの HTML の守りの境目は Content-Security-Policy です。** Web UI と MCP Apps のビューでスタイルの
HTML を表示するすべての枠は、文書の先頭に `style-frame` のポリシーを持ちます。スクリプトなし、どんな種類の
リクエストもなし、インラインのスタイルだけ、画像とフォントは `data:` だけ、`<base>` とフォームなしです。
組み込み・パック・自分のスタイルのどれにも同じようにかかります
（[HTML Deck Security](../en/architecture.md#html-deck-security)、英語）。

ほかに:

- HTML デッキでは、パックの SVG はインラインにせず画像として置くので、その CSS がデッキのほかの部分に届きません。
- AWS スタックでは、Web UI の API と MCP サーバーはリソースバケットを読むことしかできず、`org/` に書くのは
  `SdpmOrg` のデプロイだけです。`GET /org-pack` はサインインした人だけが呼べます。
- Local モードでは、パックのフォルダーに書くのは `sdpm org install` と `sdpm org remove`（と設定の画面の同じ操作）
  だけです。Local の Web UI は `127.0.0.1` で待ち受け、インストールのためのルートは同じオリジンからの
  `application/zip` だけを受け付けます。

---

## 関連ドキュメント

- [Moving organisation assets into a pack](../en/migration/org-pack.md)（英語）: `scripts/upload_assets.py` で上げたアセットの移行
- [カスタムテンプレート・スタイル・アセット](custom-template.md): スタイル・テンプレート・manifest の形式
- [Architecture](../en/architecture.md)（英語）: 配色、保存先、アセットの解決
