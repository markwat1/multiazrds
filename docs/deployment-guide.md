# デプロイメントガイド

## 概要

このガイドでは、AWS RDS Latency Testシステムの詳細なデプロイメント手順を説明します。本システムは複数のCDKスタックで構成されており、適切な順序でデプロイする必要があります。

## 前提条件

### システム要件

- **Node.js**: 18.x 以上
- **npm**: 8.x 以上
- **AWS CLI**: 2.x 以上
- **AWS CDK CLI**: 2.x 以上
- **Python**: 3.9 以上（測定アプリケーション用）

### AWS要件

- **リージョン**: ap-northeast-1（東京）
- **アカウント**: CDKブートストラップ済み
- **権限**: 以下のサービスへの管理者権限
  - EC2（VPC、インスタンス、セキュリティグループ）
  - RDS（インスタンス、サブネットグループ）
  - S3（バケット作成・管理）
  - IAM（ロール・ポリシー作成）
  - Secrets Manager（シークレット管理）
  - CloudFormation（スタック管理）
  - Systems Manager（SSM）

### 必要なIAM権限

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ec2:*",
        "rds:*",
        "s3:*",
        "iam:*",
        "secretsmanager:*",
        "cloudformation:*",
        "ssm:*",
        "logs:*"
      ],
      "Resource": "*"
    }
  ]
}
```

## 事前準備

### 1. 環境の確認

```bash
# Node.jsバージョン確認
node --version  # v18.x.x 以上

# AWS CLI設定確認
aws --version   # aws-cli/2.x.x 以上
aws sts get-caller-identity

# CDK CLI確認
cdk --version   # 2.x.x 以上
```

### 2. プロジェクトのセットアップ

```bash
# リポジトリのクローン
git clone <repository-url>
cd aws-rds-latency-test

# 依存関係のインストール
npm install

# TypeScriptのビルド
npm run build

# 設定ファイルの確認
cat config/default.json
```

### 3. AWS環境の準備

```bash
# AWS認証情報の設定（未設定の場合）
aws configure

# リージョンの確認
aws configure get region  # ap-northeast-1 であることを確認

# CDKブートストラップ（初回のみ）
npm run bootstrap

# または手動で
cdk bootstrap aws://$(aws sts get-caller-identity --query Account --output text)/ap-northeast-1
```

## デプロイメント手順

### オプション1: 自動デプロイ（推奨）

```bash
# 全スタックの自動デプロイ
npm run deploy

# デプロイ状況の確認
npm run outputs
```

### オプション2: 手動デプロイ

#### ステップ1: ネットワークスタックのデプロイ

```bash
# ネットワークインフラの作成
npx cdk deploy RdsLatencyTestNetworkStack

# 作成されるリソース:
# - VPC (10.0.0.0/16)
# - パブリックサブネット (ap-northeast-1c)
# - プライベートサブネット (ap-northeast-1c, ap-northeast-1d)
# - インターネットゲートウェイ
# - ルートテーブル
# - セキュリティグループ
```

#### ステップ2: ストレージスタックのデプロイ

```bash
# S3バケットの作成
npx cdk deploy RdsLatencyTestStorageStack

# 作成されるリソース:
# - S3バケット（測定結果保存用）
# - バケットポリシー
# - 暗号化設定
```

#### ステップ3: データベーススタックのデプロイ

```bash
# RDSインスタンスの作成
npx cdk deploy RdsLatencyTestDatabaseStack

# 作成されるリソース:
# - RDS PostgreSQL (ap-northeast-1c)
# - RDS PostgreSQL (ap-northeast-1d)
# - DBサブネットグループ
# - DBパラメータグループ
# - Secrets Manager（認証情報）

# 注意: RDSインスタンスの作成には10-15分かかります
```

#### ステップ4: コンピュートスタックのデプロイ

```bash
# EC2インスタンスの作成
npx cdk deploy RdsLatencyTestComputeStack

# 作成されるリソース:
# - EC2インスタンス (t3.micro)
# - IAMロール（SSM権限付き）
# - インスタンスプロファイル
# - User Dataスクリプト
```

### デプロイ後の確認

```bash
# 全スタックの状態確認
aws cloudformation list-stacks --stack-status-filter CREATE_COMPLETE

# 出力値の確認
npm run outputs

# または個別確認
aws cloudformation describe-stacks --stack-name RdsLatencyTestComputeStack \
  --query 'Stacks[0].Outputs'
```

## 測定アプリケーションのデプロイ

### 自動デプロイ

```bash
# 測定アプリケーションの自動デプロイ
./scripts/copy-app-to-ec2.sh

# デプロイ内容:
# - Python測定スクリプトのコピー
# - 依存関係のインストール
# - 実行権限の設定
# - ログディレクトリの作成
```

### 手動デプロイ

```bash
# EC2インスタンスIDの取得
INSTANCE_ID=$(aws cloudformation describe-stacks \
  --stack-name RdsLatencyTestComputeStack \
  --query 'Stacks[0].Outputs[?OutputKey==`EC2InstanceId`].OutputValue' \
  --output text)

# SSMセッション開始
aws ssm start-session --target $INSTANCE_ID

# インスタンス内での作業
sudo mkdir -p /opt/latency-test
sudo chown ec2-user:ec2-user /opt/latency-test

# ローカルからファイルをコピー（別ターミナル）
scp -r src/measurement-app/* ec2-user@$INSTANCE_ID:/opt/latency-test/

# 依存関係のインストール（Amazon Linux 2023）
sudo yum update -y
sudo yum install -y python3-pip postgresql15 gcc python3-devel
pip3 install --upgrade pip
pip3 install boto3 psycopg2-binary requests urllib3 botocore
pip3 install certifi charset-normalizer idna

# Python モジュールのインストール確認
python3 -c "import boto3, psycopg2, requests, json, csv, logging, os, time, statistics, asyncio, concurrent.futures; print('All required Python modules are available')"

# 実行権限の設定
chmod +x /opt/latency-test/*.py
```

## 設定のカスタマイズ

### 環境変数による設定

```bash
# デプロイ前に環境変数を設定
export CDK_DEFAULT_REGION=ap-northeast-1
export MEASUREMENT_CYCLES=50
export MEASUREMENTS_PER_CYCLE=5

# カスタム設定でデプロイ
npm run deploy
```

### 設定ファイルの編集

```bash
# 設定ファイルの編集
vim config/default.json

# 設定例
{
  "region": "ap-northeast-1",
  "availabilityZones": ["ap-northeast-1c", "ap-northeast-1d"],
  "instanceType": "t3.small",
  "dbInstanceClass": "db.t3.small",
  "measurementCycles": 200,
  "measurementsPerCycle": 20,
  "testQuery": "SELECT pg_sleep(0.001); SELECT 1;"
}
```

### CDKコンテキストの設定

```bash
# cdk.json の編集
vim cdk.json

# コンテキスト設定例
{
  "context": {
    "region": "ap-northeast-1",
    "availabilityZones": ["ap-northeast-1c", "ap-northeast-1d"],
    "instanceType": "t3.micro"
  }
}
```

## デプロイメント検証

### インフラストラクチャの検証

```bash
# ネットワーク接続性テスト
npm run test:infrastructure

# または手動検証
./scripts/validate-network.py

# 期待される結果:
# ✓ VPC作成済み
# ✓ サブネット作成済み
# ✓ インターネットゲートウェイ設定済み
# ✓ ルートテーブル設定済み
# ✓ セキュリティグループ設定済み
```

### データベース接続の検証

```bash
# RDS接続テスト
aws ssm start-session --target $INSTANCE_ID

# インスタンス内で
python3 /opt/latency-test/simple_test.py

# 期待される結果:
# ✓ AWS S3 connection: OK
# ✓ AWS Secrets Manager connection: OK
# ✓ Database credentials accessible
```

### SSM接続の検証

```bash
# SSM接続テスト
./scripts/test-ssm-connection.py

# または手動テスト
aws ssm describe-instance-information \
  --filters "Key=InstanceIds,Values=$INSTANCE_ID"

# 期待される結果:
# ✓ SSMエージェント接続済み
# ✓ IAMロール設定済み
# ✓ AmazonSSMManagedInstanceCore ポリシー適用済み
```

### エンドツーエンドテスト

```bash
# 統合テスト実行
npm run test:integration

# または手動テスト
aws ssm start-session --target $INSTANCE_ID
sudo -u ec2-user /opt/latency-test/test_orchestrator.py --dry-run

# 期待される結果:
# ✓ データベース接続成功
# ✓ 測定ロジック動作確認
# ✓ S3アップロード権限確認
# ✓ ログ出力確認
```

## トラブルシューティング

### デプロイエラー

#### 1. CDKブートストラップエラー

```bash
# エラー例
Error: Need to perform AWS CDK bootstrap

# 解決方法
cdk bootstrap aws://$(aws sts get-caller-identity --query Account --output text)/ap-northeast-1

# 確認
aws cloudformation describe-stacks --stack-name CDKToolkit
```

#### 2. 権限不足エラー

```bash
# エラー例
AccessDenied: User is not authorized to perform: iam:CreateRole

# 解決方法
# IAMユーザーに管理者権限を付与するか、必要な権限を個別に付与
aws iam attach-user-policy --user-name <username> --policy-arn arn:aws:iam::aws:policy/AdministratorAccess
```

#### 3. リソース制限エラー

```bash
# エラー例
LimitExceeded: You have reached the limit for VPCs

# 解決方法
# 不要なVPCを削除するか、制限緩和を申請
aws ec2 describe-vpcs --query 'Vpcs[?State==`available`]'
```

#### 4. AZ可用性エラー

```bash
# エラー例
InvalidParameterValue: Availability zone ap-northeast-1d is not supported

# 解決方法
# 利用可能なAZを確認して設定を変更
aws ec2 describe-availability-zones --region ap-northeast-1

# config/default.json を更新
{
  "availabilityZones": ["ap-northeast-1a", "ap-northeast-1c"]
}
```

### デプロイ後のトラブルシューティング

#### 1. EC2インスタンスにSSM接続できない

```bash
# 原因確認
aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$INSTANCE_ID"

# 解決方法
# 1. IAMロールの確認
aws iam get-role --role-name EC2InstanceRole
aws iam list-attached-role-policies --role-name EC2InstanceRole

# 2. SSMエージェントの再起動
aws ssm send-command \
  --instance-ids $INSTANCE_ID \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=["sudo systemctl restart amazon-ssm-agent"]'
```

#### 2. RDS接続エラー

```bash
# セキュリティグループの確認
aws ec2 describe-security-groups --group-names RDSSecurityGroup

# RDSインスタンスの状態確認
aws rds describe-db-instances --query 'DBInstances[*].[DBInstanceIdentifier,DBInstanceStatus,Endpoint.Address]'

# 接続テスト
aws ssm start-session --target $INSTANCE_ID
telnet <rds-endpoint> 5432
```

#### 3. S3アップロードエラー

```bash
# IAM権限の確認
aws iam get-role-policy --role-name EC2InstanceRole --policy-name S3AccessPolicy

# S3バケットの確認
aws s3 ls s3://<bucket-name>

# 手動アップロードテスト
aws s3 cp test.txt s3://<bucket-name>/test.txt
```

#### 4. Python モジュールエラー

```bash
# エラー例
ModuleNotFoundError: No module named 'boto3'

# 解決方法
# EC2インスタンス内で
sudo yum install -y python3-pip gcc python3-devel
pip3 install --upgrade pip
pip3 install boto3 psycopg2-binary requests

# モジュールの確認
python3 -c "import boto3; print('boto3 version:', boto3.__version__)"
python3 -c "import psycopg2; print('psycopg2 available')"

# 測定アプリケーションの動作確認
python3 /opt/latency-test/simple_test.py
```

## パフォーマンス最適化

### インスタンスサイズの調整

```bash
# より大きなインスタンスタイプに変更
# config/default.json
{
  "instanceType": "t3.medium",
  "dbInstanceClass": "db.t3.medium"
}

# 再デプロイ
npm run deploy
```

### 測定パラメータの調整

```bash
# 測定回数の調整
export MEASUREMENT_CYCLES=50
export MEASUREMENTS_PER_CYCLE=5

# または設定ファイルで
{
  "measurementCycles": 50,
  "measurementsPerCycle": 5
}
```

### ネットワーク最適化

```bash
# Enhanced Networkingの有効化（対応インスタンスタイプの場合）
# compute-stack.ts で設定
new ec2.Instance(this, 'EC2Instance', {
  // ...
  userData: ec2.UserData.forLinux(),
  // Enhanced Networking設定
});
```

## セキュリティ強化

### セキュリティグループの最適化

```bash
# 最小権限の原則に基づく設定確認
aws ec2 describe-security-groups --group-names EC2SecurityGroup RDSSecurityGroup

# 不要なルールの削除
aws ec2 revoke-security-group-ingress \
  --group-id sg-xxxxxxxxx \
  --protocol tcp \
  --port 22 \
  --cidr 0.0.0.0/0
```

### 暗号化の確認

```bash
# RDS暗号化の確認
aws rds describe-db-instances --query 'DBInstances[*].[DBInstanceIdentifier,StorageEncrypted]'

# S3暗号化の確認
aws s3api get-bucket-encryption --bucket <bucket-name>
```

## モニタリング設定

### CloudWatch Logsの設定

```bash
# ログストリームの確認
aws logs describe-log-groups --log-group-name-prefix "/aws/ec2/latency-test"

# ログの監視
aws logs tail /aws/ec2/latency-test --follow
```

### アラームの設定

```bash
# CloudWatchアラームの作成例
aws cloudwatch put-metric-alarm \
  --alarm-name "RDS-HighLatency" \
  --alarm-description "RDS latency is high" \
  --metric-name DatabaseConnections \
  --namespace AWS/RDS \
  --statistic Average \
  --period 300 \
  --threshold 100 \
  --comparison-operator GreaterThanThreshold
```

## バックアップとリストア

### 設定のバックアップ

```bash
# CDKテンプレートのエクスポート
cdk synth > backup/cloudformation-template.yaml

# 設定ファイルのバックアップ
cp -r config/ backup/config/
cp cdk.json backup/
```

### 災害復旧手順

```bash
# 1. 設定の復元
cp -r backup/config/ config/
cp backup/cdk.json cdk.json

# 2. 依存関係の再インストール
npm install

# 3. 再デプロイ
npm run deploy
```

## 次のステップ

デプロイが完了したら、以下のドキュメントを参照してください：

- [測定結果の解釈ガイド](results-interpretation.md) - 測定結果の分析方法
- [README.md](../README.md) - 基本的な使用方法
- [SSM設定とトラブルシューティング](#ssm設定とトラブルシューティング) - SSM関連の詳細設定

---

**注意**: このガイドは本番環境での使用を想定していません。本番環境にデプロイする場合は、セキュリティ、可用性、パフォーマンスの要件を十分に検討してください。