# AWS RDS Latency Test

AWS CDKを使用してマルチAZ環境でのRDSアクセス速度を検証するためのテストシステムです。

## 概要

このプロジェクトは、東京リージョン（ap-northeast-1）において、異なるアベイラビリティゾーン間でのRDS PostgreSQLへのアクセス遅延を測定し、結果をS3に保存するシステムを構築します。

EC2インスタンス（ap-northeast-1c）から、同一AZ（ap-northeast-1c）と異なるAZ（ap-northeast-1d）のRDSインスタンスに対してクエリを実行し、レスポンス時間を測定します。

## アーキテクチャ

```
ap-northeast-1 (東京リージョン)
├── VPC (10.0.0.0/16)
│   ├── Public Subnet (ap-northeast-1c) - 10.0.1.0/24
│   │   └── EC2 Instance (測定実行)
│   ├── Private Subnet 1 (ap-northeast-1c) - 10.0.2.0/24
│   │   └── RDS PostgreSQL (同一AZ)
│   └── Private Subnet 2 (ap-northeast-1d) - 10.0.3.0/24
│       └── RDS PostgreSQL (異なるAZ)
└── S3 Bucket (測定結果保存)
```

### コンポーネント

- **VPC**: 10.0.0.0/16 CIDR
- **EC2インスタンス**: t3.micro、ap-northeast-1c（測定実行用）
- **RDS PostgreSQL**: db.t3.micro、ap-northeast-1c と ap-northeast-1d
- **S3バケット**: 測定結果保存用（暗号化有効）
- **セキュリティグループ**: 最小権限の原則に基づく設定

## 前提条件

- Node.js 18.x 以上
- AWS CLI設定済み（適切な権限を持つIAMユーザー）
- AWS CDK CLI (`npm install -g aws-cdk`)
- 東京リージョン（ap-northeast-1）へのアクセス権限

### 必要なAWS権限

- EC2: インスタンス作成・管理
- RDS: インスタンス作成・管理
- VPC: ネットワーク作成・管理
- S3: バケット作成・オブジェクト操作
- IAM: ロール・ポリシー作成
- Secrets Manager: シークレット作成・読み取り
- CloudFormation: スタック作成・管理

## クイックスタート

### 1. プロジェクトのセットアップ

```bash
# リポジトリのクローン
git clone <repository-url>
cd aws-rds-latency-test

# 依存関係のインストール
npm install

# TypeScriptのビルド
npm run build
```

### 2. AWS環境の準備

```bash
# AWS認証情報の確認
aws sts get-caller-identity

# CDKブートストラップ（初回のみ）
npm run bootstrap
```

### 3. インフラのデプロイ

```bash
# 全スタックのデプロイ（推奨）
npm run deploy

# または個別デプロイ
npm run deploy:quick
```

### 4. 測定アプリケーションのデプロイ

```bash
# EC2インスタンスに測定アプリケーションをコピー
./scripts/copy-app-to-ec2.sh
```

### 5. テストの実行

```bash
# EC2インスタンスに接続
aws ssm start-session --target <instance-id>

# 依存関係の確認
sudo -u ec2-user python3 /opt/latency-test/check_dependencies.py

# テストの実行
sudo -u ec2-user /opt/latency-test/run_test.sh
```

## 詳細な使用方法

### デプロイメント

#### 全体デプロイ
```bash
# 推奨：スクリプトを使用した安全なデプロイ
npm run deploy

# 出力値の確認
npm run outputs

# 前提条件のチェック
npm run check
```

#### 個別スタックデプロイ
```bash
# ネットワークスタック
npx cdk deploy RdsLatencyTestNetworkStack

# ストレージスタック
npx cdk deploy RdsLatencyTestStorageStack

# データベーススタック
npx cdk deploy RdsLatencyTestDatabaseStack

# コンピュートスタック
npx cdk deploy RdsLatencyTestComputeStack
```

### 測定の実行

#### 手動実行
```bash
# EC2インスタンスに接続
INSTANCE_ID=$(aws cloudformation describe-stacks \
  --stack-name RdsLatencyTestComputeStack \
  --query 'Stacks[0].Outputs[?OutputKey==`EC2InstanceId`].OutputValue' \
  --output text)

aws ssm start-session --target $INSTANCE_ID

# インスタンス内でテスト実行
sudo -u ec2-user /opt/latency-test/run_test.sh
```

#### 設定のカスタマイズ
```bash
# 環境変数で設定を変更
export MEASUREMENT_CYCLES=50
export MEASUREMENTS_PER_CYCLE=5
sudo -u ec2-user -E /opt/latency-test/run_test.sh
```

### 結果の確認

#### S3での結果確認
```bash
# S3バケット名の取得
BUCKET_NAME=$(aws cloudformation describe-stacks \
  --stack-name RdsLatencyTestStorageStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ResultsBucketName`].OutputValue' \
  --output text)

# 結果ファイルの一覧
aws s3 ls s3://$BUCKET_NAME/

# 結果ファイルのダウンロード
aws s3 cp s3://$BUCKET_NAME/ ./results/ --recursive
```

#### 結果ファイルの形式

1. **詳細結果** (`rds_latency_test_detailed_YYYYMMDD_HHMMSS.csv`)
   - 全測定データの詳細
   - タイムスタンプ、AZ組み合わせ、測定値など

2. **サマリー結果** (`rds_latency_test_summary_YYYYMMDD_HHMMSS.csv`)
   - 統計サマリー
   - 平均、最小、最大、標準偏差など

3. **JSONレポート** (`rds_latency_test_report_YYYYMMDD_HHMMSS.json`)
   - 構造化されたレポート
   - メタデータと統計情報

## テスト

### 単体テスト
```bash
npm run test:unit
```

### 統合テスト
```bash
npm run test:integration
```

### インフラテスト
```bash
npm run test:infrastructure
```

### 全テスト実行
```bash
npm run test:all
```

## トラブルシューティング

### よくある問題

#### 1. CDKブートストラップエラー
```bash
# 解決方法
aws configure list
cdk bootstrap aws://ACCOUNT-ID/ap-northeast-1
```

#### 2. RDS接続エラー
```bash
# セキュリティグループの確認
aws ec2 describe-security-groups --group-names RDSSecurityGroup

# RDSインスタンスの状態確認
aws rds describe-db-instances
```

#### 3. S3アップロードエラー
```bash
# IAMロールの権限確認
aws iam get-role-policy --role-name EC2InstanceRole --policy-name S3AccessPolicy
```

#### 4. EC2接続エラー
```bash
# Session Managerの設定確認
aws ssm describe-instance-information
```

### 詳細なトラブルシューティング

問題の詳細な解決方法については、以下のガイドを参照してください：

- **[SSM設定とトラブルシューティング](docs/ssm-troubleshooting.md)** - Session Manager接続の問題
- **[ネットワーク設定とトラブルシューティング](docs/network-troubleshooting.md)** - VPC、サブネット、ルーティングの問題
- **[デプロイメントガイド](docs/deployment-guide.md)** - デプロイ時の問題と詳細手順

### ログの確認

#### CloudWatch Logs
```bash
# ロググループの確認
aws logs describe-log-groups --log-group-name-prefix "/aws/ec2/latency-test"

# ログの表示
aws logs tail /aws/ec2/latency-test --follow
```

#### EC2インスタンスのローカルログ
```bash
# インスタンス内で
sudo tail -f /var/log/latency-test/test_orchestrator.log
```

## クリーンアップ

### 安全なクリーンアップ
```bash
# 推奨：スクリプトを使用
npm run destroy
```

### 手動クリーンアップ
```bash
# S3バケットを空にしてからスタック削除
./scripts/destroy.sh empty-bucket
npx cdk destroy --all
```

### 確認
```bash
# リソースの削除確認
./scripts/destroy.sh check
```

## 設定

### 環境変数

| 変数名 | デフォルト値 | 説明 |
|--------|-------------|------|
| `AWS_DEFAULT_REGION` | `ap-northeast-1` | AWSリージョン |
| `MEASUREMENT_CYCLES` | `100` | 測定サイクル数 |
| `MEASUREMENTS_PER_CYCLE` | `10` | サイクルあたりの測定回数 |
| `TEST_QUERY` | `SELECT 1;` | 測定用クエリ |

### 設定ファイル

設定は `config/default.json` で管理されています：

```json
{
  "region": "ap-northeast-1",
  "availabilityZones": ["ap-northeast-1c", "ap-northeast-1d"],
  "measurementCycles": 100,
  "measurementsPerCycle": 10,
  "testQuery": "SELECT 1;"
}
```

## プロジェクト構造

```
├── src/
│   ├── app.ts                    # CDKアプリケーションエントリーポイント
│   ├── config/
│   │   └── test-config.ts        # テスト設定
│   ├── stacks/                   # CDKスタック定義
│   │   ├── network-stack.ts      # VPC、サブネット、セキュリティグループ
│   │   ├── storage-stack.ts      # S3バケット
│   │   ├── database-stack.ts     # RDSインスタンス
│   │   └── compute-stack.ts      # EC2インスタンス、IAMロール
│   └── measurement-app/          # 測定アプリケーション（Python）
│       ├── database_connector.py # データベース接続管理
│       ├── latency_measurer.py   # 遅延測定ロジック
│       ├── results_manager.py    # 結果管理・S3アップロード
│       └── test_orchestrator.py  # テスト全体制御
├── test/                         # テストファイル
│   ├── unit/                     # 単体テスト
│   ├── integration/              # 統合テスト
│   └── infrastructure/           # インフラテスト
├── scripts/                      # デプロイメント・管理スクリプト
│   ├── deploy.sh                 # デプロイスクリプト
│   ├── destroy.sh                # 削除スクリプト
│   └── copy-app-to-ec2.sh       # アプリケーションデプロイ
├── config/                       # 設定ファイル
│   └── default.json              # デフォルト設定
└── README.md                     # このファイル
```

## セキュリティ

### 実装されているセキュリティ対策

- **ネットワーク分離**: RDSインスタンスはプライベートサブネットに配置
- **最小権限**: IAMロールは必要最小限の権限のみ付与
- **暗号化**: S3バケットとRDSインスタンスで暗号化を有効化
- **アクセス制御**: セキュリティグループで厳格なアクセス制御
- **認証情報管理**: Secrets Managerでデータベース認証情報を管理

### セキュリティのベストプラクティス

1. **定期的な権限見直し**: IAMロールの権限を定期的に確認
2. **ログ監視**: CloudWatch Logsでアクセスログを監視
3. **ネットワーク監視**: VPC Flow Logsでネットワークトラフィックを監視
4. **定期的な更新**: 依存関係とAMIの定期的な更新

## ドキュメント

### 詳細ガイド

- **[デプロイメントガイド](docs/deployment-guide.md)** - 詳細なデプロイ手順と前提条件
- **[測定結果の解釈ガイド](docs/results-interpretation.md)** - 測定結果の読み方と分析方法
- **[SSM設定とトラブルシューティング](docs/ssm-troubleshooting.md)** - Systems Manager の設定と問題解決
- **[ネットワーク設定とトラブルシューティング](docs/network-troubleshooting.md)** - VPC、ネットワーク関連の設定と問題解決

### 設計ドキュメント

- **[要件書](.kiro/specs/aws-rds-latency-test/requirements.md)** - システム要件の詳細
- **[設計書](.kiro/specs/aws-rds-latency-test/design.md)** - アーキテクチャと技術設計
- **[実装計画](.kiro/specs/aws-rds-latency-test/tasks.md)** - 実装タスクの詳細

## 貢献

### 開発環境のセットアップ

```bash
# 開発依存関係のインストール
npm install

# プリコミットフックの設定
npm run prepare

# コードフォーマット
npm run format

# リント
npm run lint
```

### テストの実行

```bash
# 全テスト
npm run test:all

# ウォッチモード
npm run test:watch

# カバレッジ
npm run test:coverage
```

## ライセンス

このプロジェクトはMITライセンスの下で公開されています。

## サポート

問題や質問がある場合は、以下のリソースを参照してください：

1. **[トラブルシューティングガイド](#トラブルシューティング)** - よくある問題の解決方法
2. **[詳細ドキュメント](#ドキュメント)** - 各種設定と運用ガイド
3. **GitHubのIssues** - 新しい問題や機能要求

---

**注意**: このシステムはテスト目的で設計されています。本番環境での使用前に、セキュリティとパフォーマンスの要件を十分に検討してください。