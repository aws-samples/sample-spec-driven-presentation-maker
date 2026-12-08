[English](../en/cost.md) | [日本語](cost.md)

# コスト見積もり

SDPM をデプロイしたときの AWS コストの目安です。

> 2026 年 4 月時点の公開料金をもとにした見積もりです。AWS の料金は変わることがあります。最新の料金は [Amazon Bedrock の料金](https://aws.amazon.com/bedrock/pricing/)、[AgentCore の料金](https://aws.amazon.com/bedrock/agentcore/pricing/)、[Amazon S3 の料金](https://aws.amazon.com/s3/pricing/)、[DynamoDB の料金](https://aws.amazon.com/dynamodb/pricing/) で確認してください。

## 全体の見積もり

Layer 4 フルスタック（us-east-1）の見積もりです。約 10 人のチームが月に約 20 個のデッキを作る想定です。

### 固定費（常に発生）

| リソース | 月額の目安 |
|---|---|
| CloudFront | ~$1 |
| Cognito User Pool | $0 |
| API Gateway REST + Lambda (API) | ~$1 |
| S3（バケット 3 つ） | ~$1 |
| DynamoDB On-Demand | ~$1 |
| ECR（イメージ 2 つ） | ~$1 |
| CloudWatch Logs | ~$1 |

### 変動費（使った分だけ）

| リソース | 月 20 デッキの目安 |
|---|---|
| AgentCore Runtime (MCP Server + Agent) | ~$5-10 |
| Bedrock Claude Sonnet 4.6 (Agent LLM) | ~$80-130 |
| AgentCore Code Interpreter | ~$1-3 |
| AgentCore Memory | ~$1 |
| スライド検索 (Bedrock KB + Titan Embed V2 + S3 Vectors) | ~$0.01-0.05 |

### 合計

**月 ~$95–145**（使い方によって変わります）

## 固定費を止めるには

固定費は SDPM を使っていないときもかかり続けます。デプロイが不要になったら、[アンインストールガイド](uninstall.md) に沿ってリソースを削除してください。

## 関連ドキュメント

- [開発者ガイド](../en/developer-guide.md)（英語）: ローカルからの CDK デプロイとオプション
- [セキュリティ](../en/security.md)（英語）: AWS スタックが設定するもの
- [デプロイガイド](deploy-cloudshell.md): デプロイ手順（CloudShell またはローカルのシェル）
- [アンインストールガイド](uninstall.md): リソースの削除
