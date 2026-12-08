[English](../en/deploy-cloudshell.md) | [日本語](deploy-cloudshell.md)

# デプロイガイド

このガイドでは、SDPM をチームサーバーとして自分の AWS アカウントにデプロイします。既定（`layer4`）は
Web UI と MCP サーバーで、Amazon Cognito でサインインします。`layer3` は MCP サーバーだけをデプロイします。
自分の AI エージェントをつなぐチーム向けです（[Connecting Agents](../en/add-to-gateway.md)（英語））。
自分のコンピューターで SDPM を動かす場合は [はじめに](getting-started.md) を参照してください。

---

## ワンクリックデプロイ（おすすめ）

ボタン 1 つで SDPM を AWS アカウントにデプロイします。ローカルのツールや CLI の準備は不要です。AWS コンソールにサインインし、ボタンを押し、パラメータを入力して、完了を待つだけです。

### 前提条件

- [AWS マネジメントコンソール](https://console.aws.amazon.com/) にサインインしていること
- デプロイ先アカウントで **AdministratorAccess** または同等の権限があること
- `ModelId` に指定したモデル（既定は Anthropic Claude モデル）を Amazon Bedrock で使えること。
  Bedrock はモデルを初回利用時に有効にしますが、Anthropic はアカウントごとに一度だけユースケースの
  詳細を求めます。そのアカウントで Claude モデルを使ったことがない場合は、デプロイ前に Bedrock
  コンソールの **Model catalog** で Anthropic のモデルを開き、フォームを送信してください。
  送信しないと、30～40 分のデプロイが終わった後の最初のチャットで初めて問題が分かります。

### ステップ 1: Launch Stack ボタンを押す

近いリージョンを選んでください。

| リージョン | デプロイ |
|--------|--------|
| 東京 (ap-northeast-1) | [![Launch Stack](https://s3.amazonaws.com/cloudformation-examples/cloudformation-launch-stack.png)](https://ap-northeast-1.console.aws.amazon.com/cloudformation/home#/stacks/create/review?stackName=SdpmDeploymentStack&templateURL=https://aws-ml-jp.s3.ap-northeast-1.amazonaws.com/asset-deployments/SdpmDeploymentStack.yaml) |
| バージニア北部 (us-east-1) | [![Launch Stack](https://s3.amazonaws.com/cloudformation-examples/cloudformation-launch-stack.png)](https://us-east-1.console.aws.amazon.com/cloudformation/home#/stacks/create/review?stackName=SdpmDeploymentStack&templateURL=https://aws-ml-jp.s3.ap-northeast-1.amazonaws.com/asset-deployments/SdpmDeploymentStack.yaml) |
| オレゴン (us-west-2) | [![Launch Stack](https://s3.amazonaws.com/cloudformation-examples/cloudformation-launch-stack.png)](https://us-west-2.console.aws.amazon.com/cloudformation/home#/stacks/create/review?stackName=SdpmDeploymentStack&templateURL=https://aws-ml-jp.s3.ap-northeast-1.amazonaws.com/asset-deployments/SdpmDeploymentStack.yaml) |

### ステップ 2: パラメータを入力する

CloudFormation コンソールにパラメータの入力フォームが表示されます。次の項目を入力してください。

| パラメータ | 説明 | 既定値 |
|-----------|-------------|---------|
| **NotificationEmailAddress** | デプロイの開始・完了の通知を受け取るメールアドレス | *（必須）* |
| **DeploymentLayer** | `layer3` = MCP Server のみ、`layer4` = フルスタック（Agent + Web UI） | `layer4` |
| **ModelId** | Agent が使う Bedrock のモデル ID（例: `global.anthropic.claude-sonnet-4-6`） | `global.anthropic.claude-sonnet-4-6` |
| **EnableInvocationLogging** | Bedrock Model Invocation Logging を有効にする（`true` / `false`） | `false` |
| **AllowedIpV4AddressRanges** | WAF で許可する IPv4 CIDR 範囲（カンマ区切り。空欄なら制限なし） | *（空）* |
| **AllowedIpV6AddressRanges** | WAF で許可する IPv6 CIDR 範囲（カンマ区切り。空欄なら制限なし） | *（空）* |

> **💡 ヒント:** アクセスを制限するため、`AllowedIpV4AddressRanges` の指定をおすすめします。今のパブリック IP は [https://checkip.amazonaws.com/](https://checkip.amazonaws.com/) で確認できます。IP を制限しない場合、アプリはインターネットから到達できますが、ログイン（Cognito）は必要です。

### ステップ 3: デプロイする

1. **「AWS CloudFormation によってカスタム名のついた IAM リソースが作成される場合があることを承認します。」** にチェックを入れる
2. **スタックの作成** を押す
3. スタックの完了を待つ（約 30～40 分）。完了するとメールで通知されます。

### ステップ 4: サインインする

デプロイが完了すると、指定した **NotificationEmailAddress** に一時パスワードが届きます。Web UI の URL（通知メールに記載。CloudFormation の Outputs の `SdpmWebUi` → `SiteUrl` でも確認できます）を開き、そのメールアドレスと一時パスワードでサインインして、初回ログイン時に新しいパスワードを設定します。これで完了です。すぐにスライドを作り始められます。ほかの人も使えるようにするには、一人ずつ [Cognito ユーザーを作成](#cognito-ユーザーの作成layer-4) してください。

AWS 上の Web UI は [Web UI でできること](getting-started.md#web-ui-でできること) と同じように動きます。
Fast path と Review path、`/` でのテンプレートとスタイルの選択、[スライドへのコメント](getting-started.md#スライドへのコメント)
が使えます。Kiro CLI のセッションからの続きは、ローカルの Web UI でだけ使えます。

---

## CloudShell でデプロイする

ワンクリックのパラメータでは足りない **デプロイオプションのカスタマイズ** が必要なときに使います（外部 IdP、config.yaml での上書き、deploy.sh の特定のフラグなど）。

ビルドとデプロイは CodeBuild が実行するので、ローカルに CDK や Docker を入れる必要はありません。次のどちらの環境でも同じ手順で動きます。

- **AWS CloudShell**（ブラウザだけで完結）
- ローカルの **Linux / macOS / WSL**（`bash` と `aws` CLI が必要）

> Windows には標準の Bash がないので、**CloudShell** か **WSL** を使ってください。

> **📌 メモ:** デプロイ設定は `infra/config.yaml` に保存でき、再デプロイの設定をそろえやすくなります。ローカルからの CDK の直接デプロイ（`npx cdk deploy`）は開発とデバッグ用です。

### 前提条件

- AWS マネジメントコンソールにサインインしていること
- デプロイ先アカウントで **AdministratorAccess** または同等の権限があること（初回デプロイ時）
- 次のどちらかの作業環境
    - AWS CloudShell（デプロイ先リージョンで開いたもの）
    - `bash`、`git`、`aws` CLI（v2 2.34.8 以降）と有効な AWS 認証情報があるローカルの Linux / macOS / WSL

### クイックスタート

CloudShell の場合は AWS コンソールから CloudShell を開きます。ローカルの場合は任意のシェルを使います。次のブロックをコピーして貼り付けると、**Layer 4（Agent + Web UI、既定）** を `us-east-1` にデプロイします。

```bash
cd ~
git clone https://github.com/aws-samples/sample-spec-driven-presentation-maker.git
cd sample-spec-driven-presentation-maker
chmod +x scripts/deploy.sh
./scripts/deploy.sh --region us-east-1
```

> **💡 ヒント:** CloudShell のホームディレクトリ（1 GB）はセッションをまたいで残ります。2 回目以降は `cd ~/sample-spec-driven-presentation-maker && git pull && ./scripts/deploy.sh --region us-east-1` で更新して再デプロイできます。

> **📝 メモ:** ワンクリックデプロイと違い、この方法では Cognito ユーザーは自動で作られません。デプロイ後、Web UI にサインインするために [Cognito ユーザーを手動で作成](#cognito-ユーザーの作成layer-4) してください。

### ほかの構成

既定（Layer 4、`us-east-1`）以外にする場合は、クイックスタートの `./scripts/deploy.sh ...` の行を次のどれかに置き換えます。

**Layer 3（MCP Server のみ）:**

```bash
./scripts/deploy.sh --region us-east-1 --layer3
```

**Bedrock Model Invocation Logging を有効にする:**

```bash
./scripts/deploy.sh --region us-east-1 --enable-invocation-logging
```

> **メモ:** `--enable-invocation-logging` は Bedrock Model Invocation Logging（MIL）をアカウント・リージョン単位で設定します。MIL がすでに設定されている場合、スクリプトは警告を出し、既存の設定を守るために MIL の設定を自動でスキップします。

**外部 IdP を使う:**

```bash
./scripts/deploy.sh --region us-east-1 \
  --oidc-url "https://your-idp.example.com/.well-known/openid-configuration" \
  --allowed-clients "client-id-1,client-id-2"
```

**WAF で IP アドレスを制限する:**

```bash
# IPv4 only (⚠ this blocks all IPv6 access — see note below)
./scripts/deploy.sh --region us-east-1 --waf-ipv4 "203.0.113.0/24,198.51.100.0/24"

# IPv4 + IPv6 (recommended for dual-stack networks)
./scripts/deploy.sh --region us-east-1 \
  --waf-ipv4 "203.0.113.0/24" \
  --waf-ipv6 "2001:db8::/32"
```

> **⚠ IPv6 の注意:** `--waf-ipv6` なしで `--waf-ipv4` だけを指定すると、IPv6 のアクセスはすべてブロックされます。最近のブラウザは IPv6 を優先することが多く、Web UI が止まったように見えることがあります。ネットワークがデュアルスタックなら、必ず両方を指定してください。

**`infra/config.yaml` を使う:**

`infra/config.yaml` があると、`deploy.sh` はそれを既定値として読み込みます。CLI 引数は設定ファイルの値より優先されます。毎回 CLI フラグを書かずに、デプロイの設定を残しておけます。

```bash
cp infra/config.example.yaml infra/config.yaml
# Edit config.yaml to set stacks, features, WAF, etc.
./scripts/deploy.sh --region us-east-1
```

**すべてのスタックを削除する:**

```bash
./scripts/deploy.sh --region us-east-1 --destroy
```

### ソースバケット

`deploy.sh` はリポジトリを zip にして S3 バケットにアップロードし、CodeBuild はそこからソースを読みます。
バケット名は `sdpm-deploy-<account-id>-<region>-an` で、
[S3 のアカウントリージョナル名前空間](https://docs.aws.amazon.com/AmazonS3/latest/userguide/gpbucketnamespaces.html)
にあります。この名前のバケットを作れるのは自分のアカウントだけです。`deploy.sh` がこのバケットに対して行う
S3 の呼び出しにはすべて `--expected-bucket-owner <account-id>` が付きます。バケットがほかのアカウントのもの
だったり、作成できなかったりした場合、スクリプトは何もアップロードせずに止まります。

`deploy.sh` がバケットを作るときは、S3 ブロックパブリックアクセスの 4 つの設定をすべてオンにし、ソースの zip
（`source/`）を 7 日後に削除するライフサイクルルールを追加します。すでにあるバケットの設定はそのままです。
7 日で消えるため、7 日より古いビルドを CodeBuild コンソールの **Retry build** で再実行すると失敗します。
代わりに `deploy.sh` をもう一度実行してください。

バケットの作成には AWS CLI v2 2.34.8 以降が必要です。アカウントリージョナル名前空間は中東（バーレーン）と
中東（UAE）では使えません。これらのリージョンでは `deploy.sh` は止まり、別のバケット名には切り替えません。

ワンクリックデプロイは CodeBuild の中でリポジトリをクローンするので、ソースバケットを使いません。

#### アカウント単位のソースバケットより前に deploy.sh でデプロイした場合

以前のバージョンは、バケットの所有者を確認せずに `sdpm-deploy-<account-id>-<region>`（`-an` なし）に
ソースをアップロードしていました。

- デプロイ済みのスタックには影響がなく、再デプロイは不要です。ソースバケットは `deploy.sh` の実行中にだけ
  使われます。
- 次に `deploy.sh` を実行すると、新しい `-an` バケットが作られ、古いバケットは使われなくなります。
- 自分やチームが実行する `deploy.sh` のコピーがすべて更新されるまで、古いバケットは残しておいてください。
  この変更より前のコピーは、今も古いバケット名にアップロードします。そのバケットを削除すると、その名前は
  どのアカウントでも作れるようになります。自分がバケットを持っている間は、古いコピーのアップロード先は
  自分のバケットだけです。
- 古いバケットの所有者を確認します。

  ```bash
  aws s3api head-bucket --bucket sdpm-deploy-<account-id>-<region> --expected-bucket-owner <account-id>
  ```

  - 成功: バケットは自分のものです。古い `deploy.sh` のコピーを誰も実行しなくなったら、空にして削除できます
    （`aws s3 rb s3://sdpm-deploy-<account-id>-<region> --force`）。
  - `403 Forbidden`: バケットがほかのアカウントのものかもしれません。`sdpm-deploy` CodeBuild プロジェクトの
    ビルド履歴（各ビルドのソースの場所）と、`sdpm-deploy-role` IAM ロールの CloudTrail のアクティビティを
    確認し、必要に応じて認証情報をローテーションしてください。
  - `404 Not Found`: そのバケットはありません。対応は不要です。

## デプロイの進み具合を見る

スクリプトは CodeBuild のログをリアルタイムで表示します。
CloudShell のセッションがタイムアウトしても、CodeBuild のビルドは AWS 側で続きます。

セッションが切れた場合は、次の場所で結果を確認してください。

- **CodeBuild コンソール**: プロジェクト `sdpm-deploy` のビルド履歴
- **CloudFormation コンソール**: スタックの状態と Outputs

## デプロイ後の確認

ビルドが `SUCCEEDED` になると、CodeBuild のログの最後に CloudFormation の Outputs が表示されます。
見逃した場合は CloudFormation コンソールで確認してください。

### エンドポイント URL を探す

1. [CloudFormation コンソール](https://console.aws.amazon.com/cloudformation/) を開く
2. デプロイしたリージョンを選ぶ

**Layer 3（MCP Server のみ）:**

| スタック | Output Key | 説明 |
|---|---|---|
| `SdpmRuntime` | `RuntimeArn` | MCP Server Runtime の ARN |
| `SdpmRuntime` | `EndpointId` | Runtime Endpoint の ID |

**Layer 4（フルスタック）:**

| スタック | Output Key | 説明 |
|---|---|---|
| `SdpmAuth` | `UserPoolId` | Cognito User Pool の ID |
| `SdpmAuth` | `UserPoolClientId` | Cognito App Client の ID |
| `SdpmRuntime` | `RuntimeArn` | MCP Server Runtime の ARN |
| `SdpmAgent` | `AgentRuntimeArn` | Agent Runtime の ARN |
| `SdpmWebUi` | `SiteUrl` | Web UI の CloudFront URL |
| `SdpmWebUi` | `ApiUrl` | REST API の URL |

### Cognito ユーザーの作成（Layer 4）

セルフサインアップは既定でオフなので、管理者がユーザーを一人ずつ作ります。ワンクリックデプロイは
**NotificationEmailAddress** の最初のユーザーを作ります。ほかのデプロイ方法では、ユーザープールは空の状態から
始まります。ここで作ったユーザーは、Web UI と、スタックの Cognito サインインでつなぐ MCP クライアントに
サインインできます（[Connecting Agents](../en/add-to-gateway.md)（英語））。

1. [Cognito コンソール](https://console.aws.amazon.com/cognito/) を開く
2. User Pool の一覧から **sdpm-users** を選ぶ
3. **Users** タブで **Create user** を押す
4. 次の項目を入力する
   - **Email address**: ログインに使うメールアドレス
   - **Temporary password**: 初期パスワード（8 文字以上。大文字と数字を含む）
   - **Mark email address as verified** にチェックを入れる
5. **Create user** を押す

### Web UI にサインインする

1. `SdpmWebUi` スタックの Outputs にある `SiteUrl` をブラウザで開く
2. 作成したメールアドレスと一時パスワードでサインインする
3. 初回ログイン時にパスワードの変更を求められる
4. サインインするとチャット画面が表示される

### CLI でユーザーを作る

CloudShell から直接ユーザーを作ることもできます。

```bash
REGION="us-east-1"
EMAIL="user@example.com"
TEMP_PASSWORD="<YOUR_TEMPORARY_PASSWORD>"  # 8+ chars, uppercase + number required

USER_POOL_ID=$(aws cloudformation describe-stacks \
  --stack-name SdpmAuth \
  --query 'Stacks[0].Outputs[?OutputKey==`UserPoolId`].OutputValue' \
  --output text --region "$REGION")

aws cognito-idp admin-create-user \
  --user-pool-id "$USER_POOL_ID" \
  --username "$EMAIL" \
  --user-attributes Name=email,Value="$EMAIL" Name=email_verified,Value=true \
  --temporary-password "$TEMP_PASSWORD" \
  --region "$REGION"

SITE_URL=$(aws cloudformation describe-stacks \
  --stack-name SdpmWebUi \
  --query 'Stacks[0].Outputs[?OutputKey==`SiteUrl`].OutputValue' \
  --output text --region "$REGION")

echo ""
echo "========================================="
echo "  User created"
echo "========================================="
echo "  URL:      $SITE_URL"
echo "  Email:    $EMAIL"
echo "  Password: $TEMP_PASSWORD (change on first login)"
echo "========================================="
echo ""
echo "Open the URL above to sign in."
```

一時パスワードを Cognito に生成させてユーザーにメールで送る場合は、`--temporary-password` を外して
`--desired-delivery-mediums EMAIL` を付けます。どちらの場合も、ユーザーは最初のサインインで新しい
パスワードを設定します。

### ユーザー自身にサインアップしてもらう

サインインページから自分でアカウントを作れるようにするには、`infra/config.yaml` で `auth.selfSignUp: true`
を設定し（一部のメールドメインだけを受け付けるなら `auth.allowedEmailDomains` も）、`deploy.sh` で
もう一度デプロイします（`deploy.sh` は `config.yaml` もアップロードします）。ドメインの確認の仕組みは
[Developer guide — Default: Amazon Cognito User Pool](../en/developer-guide.md#default-amazon-cognito-user-pool)（英語）
を参照してください。ワンクリックデプロイにはこの設定のパラメータがなく、既定（オフ）になります。

## オプション一覧

| オプション | 説明 | 既定値 |
|---|---|---|
| `--region REGION` | デプロイ先リージョン | `us-east-1` |
| `--profile PROFILE` | AWS CLI のプロファイル | — |
| `--layer3` | Layer 3 のみ（MCP Server） | — |
| `--layer4` | Layer 4 フルスタック | 既定 |
| `--enable-invocation-logging` | Bedrock Model Invocation Logging を有効にする | 無効 |
| `--oidc-url URL` | 外部 IdP の OIDC Discovery URL | — |
| `--allowed-clients IDS` | JWT で許可するクライアント ID（カンマ区切り） | — |
| `--waf-ipv4 CIDRS` | WAF で許可する IPv4 CIDR 範囲（カンマ区切り） | — |
| `--waf-ipv6 CIDRS` | WAF で許可する IPv6 CIDR 範囲（カンマ区切り） | — |
| `--destroy` | すべてのスタックを削除する | — |

## トラブルシューティング

**CodeBuild がタイムアウトする**

既定のタイムアウトは 60 分です。初回のデプロイは ECR イメージのビルドで時間がかかることがあります。Docker のレイヤーキャッシュが効くので、再実行は速くなります。

**権限エラーになる**

`deploy.sh` は CodeBuild のサービスロールに `AdministratorAccess` を付けます。IAM ロールを作る権限がない場合は、管理者に `sdpm-deploy-role` ロールを先に作ってもらってください。

**CloudShell のストレージがいっぱい**

CloudShell のホームディレクトリは 1 GB です。不要なファイルを削除してください。

```bash
# To re-clone from scratch
rm -rf ~/sample-spec-driven-presentation-maker
```

**--enable-invocation-logging で「already configured」の警告が出る**

Bedrock Model Invocation Logging は、アカウント・リージョンごとに 1 つしか設定できません。既存の設定が見つかると、`deploy.sh` は既存のロググループ名を含む警告を出し、MIL の設定を自動でスキップします。既存の設定を守るため、デプロイは Invocation Logging なしで続きます。SDPM の Invocation Logging を使うには、先に既存の MIL 設定を手動で削除してから、`--enable-invocation-logging` を付けて再実行してください。

**deploy.sh が「Source bucket … is not owned by account … or cannot be accessed.」で止まる**

[ソースバケット](#ソースバケット) への `head-bucket` が 404 以外のエラーで失敗したため、`deploy.sh` は
アップロード前に止まりました。`403` は、バケットがほかのアカウントのものか、今の認証情報で読めないことを
意味します。意図したアカウントにサインインしているか、ロールに `sdpm-deploy-<account-id>-<region>-an` への
S3 の権限があるかを確認してください。

**deploy.sh が、アカウントリージョナル名前空間にソースバケットを作れずに止まる**

- `The AWS CLI is too old to create a bucket in the S3 account regional namespace.`: AWS CLI v2 2.34.8 以降に
  更新し（入っている版は `aws --version` で分かります）、`deploy.sh` をもう一度実行してください。
- `Could not create source bucket … in the S3 account regional namespace in <region>.`: その次の行が S3 の
  エラーです。この名前空間は中東（バーレーン）と中東（UAE）では使えません。別のリージョンにデプロイして
  ください。

## 月額コストの目安

内訳と固定費を止める方法は [コスト見積もり](cost.md) を参照してください。

## 関連ドキュメント

- [開発者ガイド](../en/developer-guide.md)（英語）: ローカルからの CDK デプロイと checkout の準備
- [セキュリティ](../en/security.md)（英語）: AWS スタックが設定するものと確認すること
- [アーキテクチャ](../en/architecture.md)（英語）: 4 レイヤー構成、データフロー、認証モデル、MCP ツール一覧
- [カスタムテンプレート](custom-template.md): テンプレートとアセットの追加
- [Connecting Agents](../en/add-to-gateway.md)（英語）: MCP クライアントの接続ガイド
- [Teams & Slack Integration](../en/teams-slack-integration.md)（英語）: チャットツールとの連携
