[English](../en/custom-template.md) | [日本語](custom-template.md)

# カスタムテンプレート・スタイル・アセット

spec-driven-presentation-maker は、どの `.pptx` ファイルでもテンプレートとして使えます。
テンプレートのレイアウト、配色、フォント、プレースホルダーを自動で解析するので、手作業の設定は不要です。

テンプレートのほかに、次のリソースをユーザーごとにカスタマイズできます。

- **テンプレート**（`.pptx`）: スライドマスター
- **スタイル**（`.html`）: エージェントが使うデザインガイド
- **アセット**（`.svg`、`.png` などの画像）: アイコン、ロゴ、イラスト
- **設定**（`config.json`）: 出力先ディレクトリ、追加のアセットソースなど

4 つとも、ユーザーごとのローカルな場所に置けます。`pip install --upgrade` やリポジトリの再 clone の
後もカスタマイズが残ります。

---

## テンプレート解析のしくみ

`analyze_template` を呼ぶと、エンジンは .pptx ファイルを調べて次の情報を取り出します。

- **スライドレイアウト**: 名前、寸法、プレースホルダーの位置とサイズ
- **テーマの配色**: 背景、アクセント、文字の色
- **フォント**: 見出しと本文のフォント
- **プレースホルダー**: タイトル、本文、フッターとその正確な座標

エージェントはこの情報を使い、テンプレートのデザインに沿って要素を正確に配置します。

### HTML デッキ

HTML デッキ（`deck.json` の `outputFormat: "html"`）も同じ `.pptx` テンプレートを使います。エンジンは
テンプレートを次の 3 つに変換します。`theme.css`（キャンバスのサイズ、テーマの配色、フォント、
プレースホルダーの位置と文字のスタイル）、`template.json`（レイアウト、プレースホルダー、スライド番号と
フッターの配置）、そしてマスターとレイアウトが描く装飾（ロゴ、帯、背景画像）をレイアウトごとに 1 枚の
SVG にしたもの。結果はテンプレートの内容のハッシュをキーに `sdpm/.cache/template-html/` にキャッシュ
されるので、`.pptx` を編集すると変換がやり直されます。装飾の描画には LibreOffice と poppler が必要です。
無くても構造は変換され、足りないツールをビルドが 1 度だけ伝えます。プレースホルダー以外に何も描かない
テンプレート（同梱の `blank-light` / `blank-dark` など）では、どちらも不要です。

---

## テンプレートを作る

PowerPoint、Google スライド、Keynote でテンプレートをデザインします（.pptx で書き出し）。

1. **スライドレイアウトを定義する**: 少なくとも次を用意します。
   - タイトルスライドのレイアウト
   - コンテンツスライドのレイアウト（タイトルのプレースホルダー + 本文の領域）
   - セクション区切りのレイアウト（任意）
   - 白紙のレイアウト（自由なデザイン用）

2. **テーマの配色を設定する**: スライドマスターのカラーテーマにブランドの色を定義します。エージェントは
   これを読み取り、一貫して使います。

3. **フォントを設定する**: スライドマスターで見出しと本文のフォントを定義します。エージェントが自動で
   取り出します。

4. **余計なものを残さない**: レイアウトからサンプルの内容を消します。エージェントが使うのはプレース
   ホルダーの位置で、サンプルの文字ではありません。

5. **スピーカーノートにレイアウトの使い方を書く**: 各レイアウトのサンプルスライドのスピーカーノートに、
   使い方を書きます。エージェントはテンプレートの解析時にこれを読み、そのレイアウトでスライドを作るときに
   従います。

   例:
   - 「2 列の比較にはこのレイアウトを使う」
   - 「画像は右側にだけ置く」
   - 「タイトルは 1 行に収める」

### ヒント

- レイアウトには内容が分かる名前を付けます（「Content with Image」「Two Column」など）。エージェントは
  この名前を読みます
- 背景と文字のコントラスト比は 4.5:1 以上にします
- `analyze_template` を実行して出力を確認し、テンプレートを試します

### スライドのサイズ（縦横比）

どのスライドサイズでも使えます。16:9、4:3、16:10 などの比率に対応しています。
エンジンはテンプレートの実際の寸法から描画キャンバスを決めます。

座標系は **幅 1920 px、高さは縦横比に合わせる** 形です。

| テンプレートのスライドサイズ | スライド JSON のキャンバス |
|---|---|
| 16:9（13.33 × 7.5 in） | 1920 × 1080 px |
| 4:3（10 × 7.5 in） | 1920 × 1440 px |
| 16:10 | 1920 × 1200 px |

`analyze_template` はキャンバスのサイズを `slide_size` として返し、エージェントはそれを `deck.json` に
`slideSize` として記録します。これでスライドの作成時にキャンバス全体を使えます。

16:9 以外のテンプレートでの既知の制限:

- **アーキテクチャ図のボックス**: #285 で修正済みです。ボックスの自動の高さは `slideSize.ptPerPx`
  （`analyze_template` が返し `deck.json` に保存される pt から px への換算率）で調整されます。細かく
  調整したいときは、明示的な `box.height` も引き続き使えます。
- **スタイルのデモ**: 同梱のスタイルギャラリーの HTML は 16:9 の固定キャンバスです。作られるスライドには
  影響しません（使われるのはデザイントークンだけです）。
- **デッキ一覧のサムネイル**: Web UI のデッキ一覧は、カードの高さをそろえるためにサムネイルを固定の比率で
  切り抜きます。スライドのプレビュー（作業画面、カルーセル）は実際の縦横比で表示されます。

---

## テンプレートを解析する

### Layer 1（CLI）

```bash
# Layouts with their placeholders, theme colors and fonts
uv run python3 scripts/pptx_builder.py analyze_template my-template.pptx
```

### Layer 2（MCP）

エージェントは設計の段階で `analyze_template` を自動で呼びます。直接頼むこともできます。

> 「テンプレートを解析して、使えるレイアウトを見せて」

### Layer 3（リモート）

テンプレートは S3 に保存されます（メタデータは DynamoDB にキャッシュされます）。エージェントは
`list_templates` で使えるテンプレートを確認し、選んだテンプレートの ID で `analyze_template` を呼びます。

---

## テンプレートを登録する

### Layer 2（ローカル MCP）

.pptx ファイルを参照できる場所に置き、デッキの作成時にパスを指定します。

```json
{
  "tool": "init_deck_workspace",
  "arguments": {
    "name": "My Deck"
  }
}
```

または、エージェントに「このプレゼンには my-template.pptx を使って」と伝えるだけでも構いません。

`<user-config>/templates/`（下の「ユーザーローカルのテンプレート」を参照）に置いたテンプレートは、自動で
`list_templates` に表示されます。`sdpm/templates/` は同梱のテンプレートの置き場所です。インストールした SDPM では
`sdpm update` が管理する `~/.sdpm/checkout` の一部なので、自分のテンプレートは置かないでください。

同梱のテンプレート:

```
sdpm/templates/
├── blank-dark.pptx
└── blank-light.pptx
```

#### ユーザーローカルのテンプレート

カスタムテンプレートはパッケージの外にも置けます。そうすると `pip install --upgrade` やリポジトリの
再 clone の後も残ります。Kiro CLI / `pptx_builder.py` は次の場所を順に探し、結果をまとめて
`list_templates` に出します。

1. `$SDPM_TEMPLATES_DIR` に並べたディレクトリ（区切り文字はプラットフォームに従い、Unix は `:`、Windows は `;`。`PATH` と同じ扱い）
2. `<user-config>/templates/`（下の **ユーザーローカルのディレクトリ構成** を参照）
3. `sdpm/templates/`（パッケージに同梱）

同じファイル名なら、ユーザーローカルのテンプレートが同梱のものより優先されます。リポジトリを編集せずに
サンプルのテンプレートを差し替えられます。

#### ユーザーローカルのディレクトリ構成

ユーザーローカルの基準ディレクトリはプラットフォームによって異なります。

| プラットフォーム | 場所 |
|----------|----------|
| macOS / Linux | `$XDG_CONFIG_HOME/sdpm/`（既定: `~/.config/sdpm/`） |
| Windows | `%APPDATA%/sdpm/`（既定: `C:\Users\<you>\AppData\Roaming\sdpm\`） |

構成:

```
<user-config>/sdpm/
├── templates/          # User-local .pptx templates
├── styles/             # User-local style HTMLs (see "Custom Styles" below)
├── prompts/            # Prompt presets from the Web UI (one JSON file each)
├── assets/             # User-local asset sources (see "Custom Assets" below)
│   └── my-company/
│       ├── manifest.json
│       └── logo.svg
└── config.json         # Per-user config overrides (output_dir, extra_sources, …)
```

これらのパスは既定では存在しません。必要なものだけを作ってください（`mkdir -p ~/.config/sdpm/styles` など）。

### Layer 3（リモート MCP）

テンプレートを S3 にアップロードし、DynamoDB に登録します。

```bash
uv run python scripts/upload_template.py \
  --file my-template.pptx \
  --name "Corporate 2026" \
  --bucket <ResourceBucketName> \
  --table <TableName>
```

| パラメータ | 必須 | 説明 |
|-----------|:--------:|-------------|
| `--file` | ✅ | .pptx テンプレートファイルのパス |
| `--name` | ✅ | テンプレートの表示名 |
| `--bucket` | ✅ | S3 バケット名（CDK の出力 `ResourceBucketName`） |
| `--table` | ✅ | Amazon DynamoDB のテーブル名（CDK の出力 `TableName`） |

スクリプトが S3 へのアップロード、テンプレートの解析、Amazon DynamoDB へのメタデータ登録をまとめて行います。

クラウドの Web UI では、各ユーザーが **テンプレート** 画面から組み込みテンプレートと自分のテンプレートに
自分だけのメモを付けられます。エージェントはテンプレートを提案・選択するとき、このメモ（使う場面、好み、
既定で使ってほしいという希望など）を考慮します。
ローカルの Web UI でも同じメモを付けられます。組み込みテンプレートのメモは `state.json`（macOS/Linux は `~/.config/sdpm/state.json`、
Windows は `%APPDATA%/sdpm/state.json`）の `builtin_template_notes` に保存され、CLI とローカルの
MCP サーバーもそこから読みます。

---

## カスタムスタイル

スタイルは 1 つの短い HTML ファイルです。`:root` のトークン（配色、`--fs-*` のフォントサイズ、寸法）は
`apply_style` とビルド時のチェックが機械的に読み取ります。4 つのフレームのコメント（表紙、本文、
セクション区切り、締め）が、その種類のスライドすべてに繰り返し置くものを示し、1 段落のルールが、
そのスタイルらしさ（面、枠線、色の使い方、タイトルの書き方）を書きます。スタイルが決めるのは見た目で、
1 枚に何をいくつ置き、どう並べるかはコンポーザーに任せます。コンポーザーはファイルを
`specs/art-direction.html` として読み、これらからすべての種類のスライドを組み立てます。
ギャラリーに表示されるのは、ファイルにある 1 枚のスライド（スタイルタイル）です。配色、文字、部品、
グラフの印、アイコンを 1 枚に並べた見本です。オーケストレーターは
アウトラインを書く前にフレームとルールを読みます。形式とトークンの約束事は `style` ワークフロー（`start_style()` が返すもの）で定義されています。

### 同梱スタイル

同梱スタイルは 2 種類と、日本語のデッキ向けの 2 つです。**定番** は見た目を考えたくないときのためのもので、どんな題材、聞き手、
明るい・暗いにも合います。**コンセプト** は見た目で選ぶもので、各スタイルが 1 つの視覚的なアイデアに
絞り、それをどこまで押し出してよいかを決めています。目的ごとの構成（授業やワークショップのデッキを
どう組むか）はスタイルではなくアウトラインが担うので、どのコンセプトスタイルでもどんな種類のデッキを
作れます。

**定番: 迷ったらこの中から**

| スタイル | 向いている用途 | 見た目 |
|---|---|---|
| `report` | 1 人で読む文書。数字、表、結論が先 | 白地、セリフ体の結論、深緑のアクセント 1 色、表と小さな図の並び、グレースケールでも読める |
| `briefing` | 会場で話し、後で読み返されるデッキ | 暗い地、ティールのアクセント 1 色、名詞句のタイトルとトピックセンテンス、カードの代わりに見出し帯と罫線 |
| `aws-dark` / `aws-light` | AWS のサービス、アーキテクチャ、コストについてのデッキ。登壇やデモ（dark）、文書や印刷（light） | Squid Ink か白の地、識別のための公式サービスカテゴリー色、公式アイコン、強調は Smile Orange 1 か所 |

**コンセプト: 見た目で選ぶ**

| スタイル | アイデア | 見た目 |
|---|---|---|
| `neo-brutalist` | 磨き上げより率直な階層。「遠慮しない」 | クリーム色の地、6px の黒枠、12px ずらした硬い影、原色のベタ塗り、大文字のラベル、角は四角 |
| `typographic` | 文字そのものが画像。1 枚に 1 つの拍 | 白地、左端からはみ出す 384px の大きな文字、黒と薄いグレーの重ね、赤い語か数字は多くて 1 つ、図形も罫線も一切なし |
| `signal` | 警告表示の語彙。1 つのものだけを目立たせる | ほぼ黒の地、1 枚に 1 つの安全黄色のパネル、直立した極太の見出し、大きな数字、等幅のメタ情報、ハザードの縞 1 本 |
| `racing` | 勢い。どのスライドも次へつなぐ | ほぼ黒の地、斜体の詰まった見出し、上端に青・紫・赤の帯、細い白のスピード線、赤い要素 1 つ |
| `bento` | 1 タイル 1 事実。モジュール式の製品紹介のリズム | 柔らかいグレーの地、24px のグリッドに角丸 20px の白いタイル、1 枚に暗いタイルちょうど 1 つと青いアクセントのタイル多くて 1 つ、かすかな影 |
| `newspaper` | 新聞の紙面。読むためのデッキ | 古びた紙、ほぼ黒のセリフ体の見出し、3px の題字下の罫と 1px の細罫、2〜3 段の両端そろえ、ドロップキャップ、赤い数字か罫 1 つ |
| `swiss-poster` | 赤い幾何学図形 1 つが紙面を支える | 白地、はみ出さないポスターサイズの黒い文字、赤い円・棒・帯・四角をちょうど 1 つ（はみ出してよい）、グリッド線 1〜2 本、縦書きのラベル |
| `duotone` | 硬い境目 1 本と 2 つの面。片方に主張、もう片方に根拠 | ほぼ黒と鮮やかなオレンジ、50/50 か 33/67 の分割（縦か横）。オレンジの上はほぼ黒の文字、ほぼ黒の上は白とオレンジの文字、グレーはメタ情報だけ。白い棒 1 本を含む棒グラフ |
| `agent-spectrum` | 見られるためのデッキ（画面録画、アニメーションのプレビュー、README の静止画）。色は図の部品を見分けるためだけに使う | フラットなほぼ黒の地、明るい文字、5 つのビルダー色（青、ティール、紫、琥珀、ピンク）を常にこの順で使う、全スライドに 5 色の帯、等幅のラベルとタグ、破線の領域枠。グラデーション、発光、影はなし |
| `prism-dark` | グラデーションは指し示すもの。タイトルが語る 1 点だけに使い、ほかはすべてフラット | ほぼ黒の地、紫からピンクへのグラデーション 1 種類を、要の数字のグラデーション文字、選んだカードの 4px の枠 + 塗りのピル 1 つ、またはグラデーションの棒 1 本に使う。左端に下りる 40px のグラデーションの帯だけが常にある。グラデーションのパネル、ぼかし、発光はなし |
| `prism-light` | `prism-dark` と同じルールを、明るい部屋と印刷向けに | 白地、ほぼ黒の文字、1px の枠のフラットな白いカード、同じ紫からピンクへのグラデーションを同じ指し示す役割で使う |
| `aws-console` | デッキが AWS マネジメントコンソールの画面。画面の部品すべてがデッキの情報を運ぶ | 2 本の暗い見出し帯（aws のロゴ、デッキのタイトルとスライド番号を表示する検索ボックス、未対応のアクション数を示す通知バッジ、リージョンとアカウントの位置に日付と発表者。章ごとの番号付きチップが並ぶお気に入りの行で、現在の章が点灯）の下に白いツールバー。Info リンク付きのページタイトルと、枠線ボタンとオレンジのボタンの組。ドラッグハンドル、Info、ケバブメニュー、リサイズハンドル付きの 2px の枠の白いコンテナ。青いリンクと青い指標、固定の状態色 3 つ、56px の詰まった行、文章なし |

**日本語: 見本の文とタイトルの文法が日本語**

| スタイル | 向いている用途 | 見た目 |
|---|---|---|
| `gradient-card` | 画面共有で技術を順に説明する。聞き手が今どの項目の話かを追える | 黒い地に罫線、帯、丸のアイコンのノード、つなぐ線。青から紫への細いグラデーションを線とノードの縁に使う。枠は境界のあるものだけ、主題にマゼンタの枠を 1 つ。体言止めのタイトルとリード文 |
| `mono-blue` | 社内向けやお客様向けの説明で、一度見せた後に資料として一人で読まれる | 白地に墨一色、濃いスレートの番号と枠線のカード、「です・ます」で終わる文のタイトル、全スライドにグレーのまとめの帯、青い枠か淡い青の帯をちょうど 1 つ |

### ユーザーローカルのスタイル

新しいスタイルの HTML は `style` ワークフロー（エージェントが進める）で作ります。
ワークフローは `<user-config>/styles/{name}.html`、つまり macOS / Linux なら `~/.config/sdpm/styles/`、
Windows なら `%APPDATA%/sdpm/styles/` に書き出します。

既存のスタイルを手でコピーすることもできます。

```bash
mkdir -p ~/.config/sdpm/styles
cp sdpm/references/examples/styles/report.html \
   ~/.config/sdpm/styles/my-style.html
```

探す順序（同じファイル名なら先に見つかったものを使う）:

1. `$SDPM_STYLES_DIR` に並べたディレクトリ（区切り文字はプラットフォームに従う。`PATH` と同じ）
2. `<user-config>/styles/`
3. `sdpm/references/examples/styles/`（パッケージに同梱のサンプル）

`list_styles`（MCP のツールと CLI のコマンド）は 3 か所すべてを読み、1 つの一覧で返します。
MCP Apps に対応したクライアントでは、ツールの結果がチャットの中のスタイルギャラリーとして表示されます。同じ名前なら、ユーザーローカルのスタイルが同梱のものより優先されるので、
リポジトリに触れずにサンプルを差し替えられます。Web UI のスタイルやテンプレートのページで非表示にした同梱のものは、
表示し直すまでこれらの一覧（とエージェントが読む一覧）に出ません。名前で指定すれば使えます。

---

### 組み込みのアセットソース

spec-driven-presentation-maker には、3 つのアイコンセットのダウンロードスクリプトが付いています。

```bash
# AWS Architecture Icons
uv run python3 scripts/download_aws_icons.py

# Material Symbols (Google)
uv run python3 scripts/download_material_icons.py

# Lucide
uv run python3 scripts/download_lucide_icons.py
```

アイコンは `sdpm/assets/` に、ソースごとの `manifest.json` と一緒に保存されます。

```
sdpm/assets/
├── config.json          # Optional: user settings (gitignored, see config.example.json)
├── config.example.json  # Example config (git-managed)
├── aws/
│   ├── manifest.json    # sdpm-assets/2（下を参照）
│   └── *.svg
├── material/
│   ├── manifest.json
│   └── *.svg
└── lucide/
    ├── manifest.json
    ├── LICENSE.txt      # Lucide のライセンス（ISC。Feather 由来のアイコンは MIT）
    └── *.svg
```

| ソース | アイコン | ライセンス |
|---|---|---|
| `aws` | AWS Architecture Icons | AWS の利用条件（aws.amazon.com/architecture/icons） |
| `material` | Material Symbols（outlined、ウェイト 400） | Apache-2.0 |
| `lucide` | Lucide の線のアイコン | ISC。Feather 由来のアイコンは MIT（`lucide/LICENSE.txt`） |

ダウンロードスクリプトは、配布元ごとの取り込みスクリプト（`sdpm.knowledge.assets.importers`）でカタログを
書きます。AWS の取り込みは、AWS 自身のファイル名の `_Dark` / `_Light`（そのアイコンを置く背景を表す）から
`background` を入れ、アイコンを取り出したカテゴリのフォルダをタグにします。Material の取り込みは、Google Fonts の
メタデータから読んだ Material Symbols のカテゴリをタグにします。各カタログの最上位の `attrs` に取り込みの記録
（`attrs.sdpm.importer`、取り込みスクリプトの版）が残り、今の版でないカタログは次の起動のときに入れ直されます。

Google Fonts のメタデータを取得できなかったときは、Material のアイコンはカテゴリなしで入り、失敗は manifest の
`attrs.material.categories.error` に残ります。Material のダウンロードスクリプトをもう一度実行すると取得し直します。

Lucide の取り込みは、固定した Lucide のリリース（`importers/lucide.py` のタグとそのコミット。タグが別のコミットを
指していれば取り込みを止めます）のアイコンを取り、SVG はそのまま写します。各アイコンのタグは Lucide のカテゴリ、
別の呼び名（aliases）はキーのあとに Lucide が記録しているこれまでの名前で、ラベルはキーのままです。Lucide 自身の
キーワードは使いません。カタログには Lucide のライセンスが `LICENSE.txt` として入ります。セットは ISC（manifest の
`license`）で、Lucide が Feather 由来と記しているアイコンには `license: "MIT"` と MIT の著作権表示が付きます。

ほかの組み込みのソースが入っていて 1 つだけ欠けているときは、次の起動か `sdpm update` で欠けたソースが入ります。
新しい組み込みのソースは既存のインストールにもこうして入ります。要らないソースは Assets ページのスイッチで隠せます。
同じ名前が複数の組み込みのソースにあるときは、名前だけの参照と検索の同点では先に組み込まれたソース（`aws`、
`material`、`lucide` の順）が先になります。

#### manifest の形式（`sdpm-assets/2`）

`manifest.json` は形式を名乗り、アセットを参照キーの下に置きます。

```json
{
  "$schema": "https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json",
  "format": "sdpm-assets/2",
  "source": "my-company",
  "kind": "logo",
  "assets": {
    "logo": {"file": "logo.svg", "aliases": ["Company logo"], "tags": ["brand"], "background": "light"},
    "logo-white": {"file": "logo-white.svg", "aliases": ["Company logo (white)"], "background": "dark"}
  }
}
```

`assets` のキーがスライドから参照する名前（`assets:my-company/logo`）で、ファイル名とは別です。最上位の
`source`・`description`・`license`・`kind`・`recolor`・`attrs` は任意で、`kind` と `recolor` は全項目の既定値、
`attrs` はソース固有の値（名前空間ごと。組み込みのカタログは取り込みの記録をここに置きます）です。各項目の中身:

| 項目 | 意味 |
|---|---|
| キー（プロパティ名） | 参照キー。200 文字まで。区切りの `/` は使え、`:`・`\` は使えず、画像の拡張子で終われない |
| `file`（必須） | manifest からの相対パス |
| `aliases` | 人がこのアセットを呼ぶ名前（略称・旧称）。1 つ 200 文字まで。先頭がアセットのラベルとして表示され、ないときはキー。検索語が当たる。参照には使わない |
| `description` | エージェントが検索のときに読む説明。何が写っていて、どんなときに使うか |
| `tags` | アセットのカテゴリ。`search_assets` の `tag_filter` がこれで選ぶ。検索語は当たらない |
| `kind` | `icon`・`logo`・`photo`・`illustration`・`diagram` のどれか。`search_assets` の `kind_filter` はこれと照合する |
| `background` | 置くことを想定した背景。`dark`・`light`・`both`（どちらでも）のどれか。決めていないときは書かない |
| `aspectRatio` | 幅 / 高さ。ないときは 1 |
| `recolor` | `false` にすると、ビルダーがテーマの色に塗り替えない |
| `license` | SPDX のライセンス式 |
| `creditText` | 表示が求められるクレジット |
| `copyrightHolder` | 著作権者 |
| `attrs` | 配布元固有の値（名前空間ごと）。`attrs.<source>.type` は `search_assets` の結果に `type` として出る |

規則の全体は JSON Schema
[`sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json`](../../sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json)
にあります。エンジンが読めない項目（キーや `file` が規則に合わないもの）は警告を出して飛ばします。

以前の形式（リスト、`{"icons": [...]}`、`{"assets": [...]}`。参照キーはファイル名から拡張子を除いたもの）も
引き続き読みます。項目の `name`（ないときはファイル名）は、キーと違えば先頭の alias になり、`tags` はタグのままです。
そのため `tag_filter` で選ばれ、検索語は当たりません。`kind` と `background` を持たないので、`search_assets` の
`theme_filter` では絞られません。

### スライドからアセットを参照する

```json
{
  "type": "image",
  "src": "assets:aws/Lambda",
  "x": 100, "y": 200, "width": 64, "height": 64
}
```

参照の書き方:
- `assets:{source}/{key}`: 特定のソースから（例: `assets:aws/Lambda`）
- `icons:{name}`: 名前だけで探す（後方互換）。名前だけの参照は `extra_sources`、組み込みのソース、
  手で置いたソースを探し、Web UI の Assets ページで作ったソースは探しません（**優先順位** を参照）

### Assets ページ（Web UI）

Web UI の **Assets** ページ（Local モードと AWS スタックの両方）で、自分のロゴ・アイコン・画像を追加し、
エージェントが使えるものを確かめられます。

- 左に **ソース** が並びます。自分のソース、組み込みのソース、Local モードでは手で置いたソース（**外部**）です。
  ソースを選ぶとアセットが並び、アセットを選ぶと明・暗・市松の背景で確かめて参照
  （`assets:<source>/<key>`）をコピーできます。
- **エージェントが見つけるもの** は、エージェントの `search_assets` と同じ検索です。
- **アセットを追加** で大きなダイアログが開きます。ファイル・フォルダ・ZIP をドロップするか選ぶか、画像を
  貼り付けます。ページに直接ドロップ（または貼り付け）すると、ファイルが入った状態で開きます。5 MB までの
  SVG・PNG・JPEG（1 回 500 件まで）がタイルで並びます。ほかのファイルは一覧の最後に薄く並び、保存には
  入りません。先に入れたファイルとバイト列が同じファイルには、名前の下にそう出ます。保存先は 1 つで、自分の
  ソースか、その場で名前を付けた新しいソースです（ソース名の規則をそのまま満たすフォルダ名は、新しいソースとして
  提案します）。フォルダ名（とサブフォルダ名。種類の言葉は除く）は、そこから来た全件のタグになります。保存先の
  横に 1 度だけ出て、外せます。フォルダ直下に sdpm 形式の `manifest.json` があれば、名前・キー・タグ・説明は
  そこから入ります。
- ファイル名は日本語も含めて先頭の alias（表示されるラベル）に残り、エージェントはそれでも検索します。参照キー
  （`assets:<source>/<key>`）は保存のときに決まります。ASCII の文字（英字・数字・空白・記号）だけで
  書かれ、英字を 1 文字以上含む名前は、小文字にし、それ以外の文字の並びを `-` にしてキーになります
  （`logo_final(2)` → `logo_final-2`）。それ以外の名前（`2026`、日本語の名前など）は `asset-<番号>` です。番号は保存先にある
  `asset-<番号>` の最大の次から、ファイルの届いた順に付きます。すでにあるキーには `-2` が付きます。キーは
  1 件を開くと見られます。
- タイルを選ぶと（Shift で範囲、⌘A / Ctrl+A か **すべて選択** で全部）、下に出るバーで名前の型
  （`office-{番号}`）でまとめて名前を付け、種類と背景を 1 クリックで決め、タグを付け、外せます。1 件を開くと
  キーボードで名前を付けられます。Enter で名前を確定して次へ進みます。タグの候補は保存先のタグとこの追加で
  付けたタグです。種類や背景の言葉を打つと、その値の候補が出ます。
- 保存すると、ページに 1 行で追加した件数と、追加できなかった件数（赤）が出ます。理由は開いたときに見られ、
  保存し直して直せる理由なら **もう一度追加** できます。スクリプト（または無害化できない CSS）を含む SVG は
  取り込めません。コメント・メタデータ・外部の画像・外部の CSS 参照は除去し、除去で見た目が変わった SVG は
  この行から変更前後を見られます。
- 説明はエージェントが検索のときに読みます。何が写っていて、どんなときに使うかを書いてください。
- 種類（アイコン・ロゴ・写真・イラスト・図）と想定する背景は、ダイアログ（1 件ずつか、選んだものにまとめて）と、
  自分のアセットの詳細パネルで選べます。背景は「暗い背景」「明るい背景」の 2 つのボタンを別々に押します。
  両方を押すとどちらの背景でも使えるアセット、どちらも押さないと指定なしです。`search_assets` の
  `theme_filter` は背景に従います。`dark` は暗い背景用とどちらでも使えるものを、`light` も同じように返し、
  背景を持たないアセットは常に返します。
- ソースごとにスイッチがあります。無効にしたソースはエージェントの検索に出ません。そのアセットを使って
  いる既存のデッキはそのまま表示されます。
- 自分のソースのアセットは参照キー・タグ・説明を変えたり削除したりできます。キーの変更や削除をすると、古い参照を
  使っているデッキでは表示されなくなります。組み込みと手で置いたソースはここでは閲覧のみです。

名前（alias）は 200 文字までの自由な文字列です。参照キーは小文字・数字・`-`・`_` の 1〜64 文字、ソース名は小文字・数字・`-` の 1〜32 文字です。組み込みの
ソース名といくつかのルートの語（`items`、`names`、`tags`、`search`、`sources` など）は予約されています。

アセットの置き場所:

- **Local モード:** `<user-config>/assets/<source>/`。`manifest.json` に `"managedBy": "sdpm"` が付きます。
  これらのソースは Web UI が書くので、手で編集しないでください。無効にしたソースは
  `<user-config>/state.json` の `disabled_asset_sources` に入ります。
- **AWS スタック:** ユーザーごとに pptx バケット（`user-assets/{userId}/...`）と DynamoDB テーブルに置きます。
  各ユーザーには自分のアセットだけが見えます。エージェントのビルドは、デッキが参照するアセットを取り出します。

### カスタムのアセットソースを追加する

カスタムのアセットソース（自社のロゴなど）を追加する方法は 2 つあります。

#### 方法 A: `<user-config>/assets/` に置く（自動で検出）

ソースのディレクトリをユーザーローカルのアセットの場所に置きます。実行時に自動で読み込まれ、設定の
変更は要りません。手で置いたソース（`manifest.json` に `managedBy` キーがないもの）は Assets ページに
**外部** として出ます。そこでは閲覧と有効・無効の切り替えだけができ、編集は手で行います。

```
~/.config/sdpm/assets/my-company/     # (Windows: %APPDATA%/sdpm/assets/my-company/)
├── manifest.json
└── logo.svg
```

`manifest.json` は組み込みのものと同じ形式です（上の **manifest の形式** を参照）。

```json
{
  "format": "sdpm-assets/2",
  "source": "my-company",
  "assets": {
    "logo": {"file": "logo.svg", "aliases": ["my-logo"], "tags": ["brand"], "kind": "logo"}
  }
}
```

`slides.json` からの参照:

```json
{ "type": "image", "src": "assets:my-company/logo", "x": 100, "y": 200, "width": 64, "height": 64 }
```

#### 方法 B: `config.json` で明示的に登録する

ファイルがディスク上の任意の場所（共有のネットワークドライブなど）にある場合や、既存のディレクトリを
動かさずに指したい場合に使います。

```json
{
  "extra_sources": [
    {
      "source": "mybrand",
      "manifest": "/path/to/my-icons/manifest.json",
      "files_dir": "/path/to/my-icons/"
    }
  ]
}
```

`<user-config>/config.json` として保存します（下の **ユーザー設定** を参照）。

### 優先順位

同じ名前のアセットが複数のソースにある場合は、先のソースが優先されます。

1. `config.json` の `extra_sources`: 明示的な上書き
2. `sdpm/assets/`: 組み込みのソース（aws、material、lucide）
3. 旧来の `icons/` ディレクトリ（ある場合のみ）
4. `<user-config>/assets/`: ユーザーローカルのソース

名前だけの参照（`icons:logo`、`assets:logo`、`logo`）は Assets ページで作ったソースを探しません。そこで
追加したアセットが組み込みの名前を横取りすることはないので、`assets:<source>/<key>` で参照してください。
手で置いたユーザーローカルのソースは、組み込みにない名前なら今までどおり名前だけで解決します。組み込みの
名前を `extra_sources` に登録すれば、同梱のアイコンを意図的に自分のものに差し替えられます。

`disabled_asset_sources`（`<user-config>/state.json`。Assets ページのスイッチが書きます）に入ったソースは、
`search_assets` とエージェントが読むソース一覧に出ません。解決はされるので、既存のデッキのアセットは
そのまま表示されます。

---

## ユーザー設定

ユーザーごとの設定は `<user-config>/config.json`（macOS / Linux なら `~/.config/sdpm/config.json`、
Windows なら `%APPDATA%/sdpm/config.json`）に置きます。このファイルは任意で、無いキーは既定値になります。

既定値を含む全体の形:

```json
{
  "output_dir": "~/Documents/SDPM-Presentations",
  "extra_sources": []
}
```

- `output_dir`: デッキの保存先。CLI と MCP サーバーがデッキと生成した PPTX ファイルをここに書き出し、
  ローカルの Web UI はここにあるデッキを一覧に出します。`~` を展開し、空ならデフォルトを使います。
  `$SDPM_DECK_ROOT`、次に `$SDPM_OUTPUT_DIR` を設定すると、そちらが優先されます。
- `extra_sources`: 追加のアセットのマニフェスト（上の **方法 B** を参照）。

以前同梱していた `sdpm/assets/config.json` は、もう読み込まれません。`pip install --upgrade` で
失われていたため、上のユーザーローカルの場所に置き換えました。

---

### アセットを S3 にアップロードする（Layer 3）

```bash
uv run python scripts/upload_assets.py \
  --dir ./my-icons/ \
  --bucket <ResourceBucketName> \
  --source my-brand
```

スクリプトはファイルを `assets/<source>/` の下に、`sdpm-assets/2` の manifest と一緒に上げます。
ディレクトリに `manifest.json` があれば検査し（以前の形式なら変換し）、なければ各ファイルのパスから拡張子を
除いたものを参照キーにして作ります。エンジンが飛ばすキーや `file` があると、問題を 1 件 1 行で出し、何も
上げずに終了コード 1 で止まります。ファイル名か manifest を直して、もう一度実行してください。

`--source` はリソースバケットの `assets/` の下のフォルダー名です。同梱カタログの名前
（`aws`、`material`、`lucide`）は使えません。SdpmData のデプロイがこれらのフォルダーの中身を毎回置き換えるためです。

---

## 関連ドキュメント

- [はじめに](getting-started.md): SDPM のインストールと使い方
- [Developer guide](../en/developer-guide.md)（英語）: CDK でのデプロイとテンプレートのアップロード
- [Architecture](../en/architecture.md)（英語）: アセットの解決のしくみ
