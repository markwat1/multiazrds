# デプロイメントガイド

このドキュメントでは、AWS RDS Latency Testシステムの詳細なデプロイメント手順を説明します。

## 前提条件の確認

### 1. AWS環境の準備

#### AWS CLIの設定確認
```bash
# AWS認証情報の確認
aws sts get-caller-identity

# 出力例:
# {
#     "UserId": "AIDACKCEVSQ6C2EXAMPLE",
#     "Account": "123456789012",
#     "Arn": "arn:aws:iam::123456789012:user/username"
# }
```

#### 必要な権限の確認
以下の権限が必要です：
- `ec2:*` - EC2リソースの作成・管理
- `rds:*` - RDSリソースの作成・管理
- `s3:*` - S3バケットの作成・管理
- `iam:*` - IAMロール・ポリシーの作成
- `secretsmanager:*` - Secrets Managerの操作
- `cloudformation:*` - CloudFormationスタックの管理

### 2. 開発環境の準備

#### Node.jsのバージョン確認
```bash
node --version  # v18.0.0以上が必要
npm --version   # v8.0.0以上が必要
```

#### CDK CLIのインストール
```bash
npm install -g aws-cdk
cdk --version
```

## ステップバイステップデプロイメント

### Step 1: プロジェクトのセットアップ

```bash
# プロジェクトディレクトリに移動
cd aws-rds-latency-test

# 依存関係のインストール
npm install

# TypeScriptのコンパイル
npm run build
```

### Step 2: CDKブートストラップ

```bash
# ブートストラップの実行（初回のみ）
npm run bootstrap

# または手動で
cdk bootstrap aws://ACCOUNT-ID/ap-northeast-1
```

### Step 3: 設定の確認・カスタマイズ

#### デフォルト設定の確認
```bash
cat config/default.json
```

#### 必要に応じて設定をカスタマイズ
```json
{
  "region": "ap-northeast-1",
  "availabilityZones": ["ap-northeast-1c", "ap-northeast-1d"],
  "instanceType": "t3.micro",
  "dbInstanceClass": "db.t3.micro",
  "measurementCycles": 100,
  "measurementsPerCycle": 10,
  "testQuery": "SELECT 1;"
}
```

### Step 4: インフラストラクチャのデプロイ

#### 推奨：自動デプロイスクリプトの使用
```bash
# 全スタックの自動デプロイ
npm run deploy
```

#### 手動デプロイ（詳細制御が必要な場合）
```bash
# 1. ネットワークスタック
npx cdk deploy RdsLatencyTestNetworkStack

# 2. ストレージスタック
npx cdk deploy RdsLatencyTestStorageStack

# 3. データベーススタック
npx cdk deploy RdsLatencyTestDatabaseStack

# 4. コンピュートスタック
npx cdk deploy RdsLatencyTestComputeStack
```

### Step 5: デプロイメント結果の確認

#### スタック出力値の確認
```bash
# 全スタックの出力値を表示
npm run outputs

# または個別確認
aws cloudformation describe-stacks --stack-name RdsLatencyTestNetworkStack \
  --query 'Stacks[0].Outputs'
```

#### 重要な出力値
- **VpcId**: 作成されたVPCのID
- **EC2InstanceId**: 測定用EC2インスタンスのID
- **RDSInstance1Endpoint**: 同一AZのRDSエンドポイント
- **RDSInstance2Endpoint**: 異なるAZのRDSエンドポイント
- **ResultsBucketName**: 結果保存用S3バケット名

### Step 6: RDSインスタンスの起動待ち

```bash
# RDSインスタンスの状態確認
aws rds describe-db-instances \
  --query 'DBInstances[*].[DBInstanceIdentifier,DBInstanceStatus]' \
  --output table

# 両方のインスタンスが'available'になるまで待機（5-10分程度）
```

### Step 7: 測定アプリケーションのデプロイ

```bash
# EC2インスタンスに測定アプリケーションをコピー
./scripts/copy-app-to-ec2.sh
```

## デプロイメント後の検証

### 1. インフラストラクチャの検証

#### VPCとサブネットの確認
```bash
# VPCの確認
aws ec2 describe-vpcs --filters "Name=tag:Project,Values=RdsLatencyTest"

# サブネットの確認
aws ec2 describe-subnets --filters "Name=tag:Project,Values=RdsLatencyTest"
```

#### セキュリティグループの確認
```bash
# セキュリティグループの確認
aws ec2 describe-security-groups --filters "Name=tag:Project,Values=RdsLatencyTest"
```

#### EC2インスタンスの確認
```bash
# インスタンスの状態確認
INSTANCE_ID=$(aws cloudformation describe-stacks \
  --stack-name RdsLatencyTestComputeStack \
  --query 'Stacks[0].Outputs[?OutputKey==`EC2InstanceId`].OutputValue' \
  --output text)

aws ec2 describe-instances --instance-ids $INSTANCE_ID
```

### 2. データベース接続の検証

#### RDSインスタンスの状態確認
```bash
# RDSインスタンスの詳細確認
aws rds describe-db-instances \
  --query 'DBInstances[*].[DBInstanceIdentifier,DBInstanceStatus,AvailabilityZone,Endpoint.Address]' \
  --output table
```

#### 接続テスト
```bash
# EC2インスタンスに接続
aws ssm start-session --target $INSTANCE_ID

# インスタンス内で接続テスト
python3 -c "
import psycopg2
import boto3
import json

# Secrets Managerから認証情報を取得
secrets_client = boto3.client('secretsmanager', region_name='ap-northeast-1')
response = secrets_client.get_secret_value(SecretId='DBCredentials')
credentials = json.loads(response['SecretString'])

# RDS接続テスト
try:
    conn = psycopg2.connect(
        host='RDS_ENDPOINT',  # 実際のエンドポイントに置き換え
        database='latencytest',
        user=credentials['username'],
        password=credentials['password']
    )
    print('Connection successful')
    conn.close()
except Exception as e:
    print(f'Connection failed: {e}')
"
```

### 3. S3バケットの検証

```bash
# S3バケットの確認
BUCKET_NAME=$(aws cloudformation describe-stacks \
  --stack-name RdsLatencyTestStorageStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ResultsBucketName`].OutputValue' \
  --output text)

aws s3 ls s3://$BUCKET_NAME/
```

## 初回テスト実行

### 1. 測定アプリケーションの実行

```bash
# EC2インスタンスに接続
aws ssm start-session --target $INSTANCE_ID

# テスト実行（小規模テスト）
export MEASUREMENT_CYCLES=2
export MEASUREMENTS_PER_CYCLE=3
sudo -u ec2-user -E /opt/latency-test/run_test.sh
```

### 2. 結果の確認

```bash
# S3に結果がアップロードされているか確認
aws s3 ls s3://$BUCKET_NAME/ --recursive

# 結果ファイルのダウンロード
mkdir -p ./test-results
aws s3 cp s3://$BUCKET_NAME/ ./test-results/ --recursive

# 結果の確認
ls -la ./test-results/
head ./test-results/rds_latency_test_detailed_*.csv
```

## トラブルシューティング

### よくある問題と解決方法

#### 1. CDKデプロイエラー

**エラー**: `Need to perform AWS calls for account XXX, but no credentials configured`
```bash
# 解決方法
aws configure
# または
export AWS_ACCESS_KEY_ID=your-access-key
export AWS_SECRET_ACCESS_KEY=your-secret-key
export AWS_DEFAULT_REGION=ap-northeast-1
```

**エラー**: `This stack uses assets, so the toolkit stack must be deployed`
```bash
# 解決方法
cdk bootstrap
```

#### 2. RDS接続エラー

**エラー**: `could not connect to server: Connection timed out`
```bash
# セキュリティグループの確認
aws ec2 describe-security-groups --group-ids sg-xxxxx

# RDSインスタンスの状態確認
aws rds describe-db-instances --db-instance-identifier your-instance-id
```

#### 3. S3アクセスエラー

**エラー**: `Access Denied`
```bash
# IAMロールの権限確認
aws iam get-role-policy --role-name EC2InstanceRole --policy-name S3AccessPolicy

# バケットポリシーの確認
aws s3api get-bucket-policy --bucket $BUCKET_NAME
```

#### 4. Session Manager接続エラー

**エラー**: `TargetNotConnected`
```bash
# SSMエージェントの状態確認
aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$INSTANCE_ID"

# EC2インスタンスの再起動
aws ec2 reboot-instances --instance-ids $INSTANCE_ID
```

### ログの確認方法

#### CloudWatch Logs
```bash
# ロググループの確認
aws logs describe-log-groups --log-group-name-prefix "/aws/ec2/latency-test"

# 最新のログを表示
aws logs tail /aws/ec2/latency-test --follow
```

#### EC2インスタンスのローカルログ
```bash
# Session Managerで接続後
sudo tail -f /var/log/latency-test/test_orchestrator.log
sudo tail -f /var/log/cloud-init-output.log
```

## パフォーマンス最適化

### 1. インスタンスタイプの調整

より高いパフォーマンスが必要な場合：
```json
{
  "instanceType": "t3.small",  // または t3.medium
  "dbInstanceClass": "db.t3.small"
}
```

### 2. 測定パラメータの調整

```bash
# より詳細な測定
export MEASUREMENT_CYCLES=200
export MEASUREMENTS_PER_CYCLE=20

# より高速な測定
export MEASUREMENT_CYCLES=50
export MEASUREMENTS_PER_CYCLE=5
```

### 3. 並列実行の最適化

測定アプリケーションは自動的に両方のRDSインスタンスに対して並列実行しますが、必要に応じてコードを調整できます。

## セキュリティ強化

### 1. ネットワークアクセスの制限

```bash
# 特定のIPからのSSHアクセスのみ許可
aws ec2 authorize-security-group-ingress \
  --group-id sg-xxxxx \
  --protocol tcp \
  --port 22 \
  --cidr YOUR_IP/32
```

### 2. 暗号化の確認

```bash
# RDS暗号化の確認
aws rds describe-db-instances \
  --query 'DBInstances[*].[DBInstanceIdentifier,StorageEncrypted]'

# S3暗号化の確認
aws s3api get-bucket-encryption --bucket $BUCKET_NAME
```

## 本番環境への適用

### 1. 環境分離

```bash
# 本番環境用の設定ファイル作成
cp config/default.json config/production.json

# 本番環境固有の設定を適用
# - より大きなインスタンスタイプ
# - 追加のセキュリティ設定
# - バックアップ設定
```

### 2. 監視とアラート

```bash
# CloudWatchアラームの設定
aws cloudwatch put-metric-alarm \
  --alarm-name "RDS-HighLatency" \
  --alarm-description "RDS latency is too high" \
  --metric-name "DatabaseConnections" \
  --namespace "AWS/RDS" \
  --statistic Average \
  --period 300 \
  --threshold 100 \
  --comparison-operator GreaterThanThreshold
```

### 3. 自動化

```bash
# 定期実行のためのcronジョブ設定
# EC2インスタンス内で
echo "0 */6 * * * /opt/latency-test/run_test.sh" | sudo crontab -u ec2-user -
```

このガイドに従って、AWS RDS Latency Testシステムを安全かつ効率的にデプロイできます。