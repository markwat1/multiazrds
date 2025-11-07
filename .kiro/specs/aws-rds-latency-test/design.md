# 設計書

## 概要

AWS CDKを使用してマルチAZ環境でのRDSアクセス速度検証システムを構築します。システムは東京リージョンにVPC、EC2、RDS、S3を含む完全なテスト環境を自動デプロイし、ネットワーク遅延の測定を実行します。

## アーキテクチャ

### 全体アーキテクチャ

```
ap-northeast-1 (東京リージョン)
├── VPC (10.0.0.0/16)
│   ├── Internet Gateway
│   ├── Public Subnet (ap-northeast-1c) - 10.0.1.0/24
│   │   ├── Route Table (0.0.0.0/0 → Internet Gateway)
│   │   └── EC2 Instance (測定実行)
│   ├── Private Subnet 1 (ap-northeast-1c) - 10.0.2.0/24
│   │   └── RDS PostgreSQL (同一AZ)
│   └── Private Subnet 2 (ap-northeast-1d) - 10.0.3.0/24
│       └── RDS PostgreSQL (異なるAZ)
└── S3 Bucket (測定結果保存)
```

### CDKスタック構成

1. **NetworkStack**: VPC、サブネット、インターネットゲートウェイ、ルートテーブル、ルート設定
2. **DatabaseStack**: RDSインスタンス、サブネットグループ、セキュリティグループ
3. **ComputeStack**: EC2インスタンス、IAMロール、セキュリティグループ、SSMポリシーアタッチメント
4. **StorageStack**: S3バケット、バケットポリシー

## コンポーネントと インターフェース

### 1. インフラストラクチャコンポーネント

#### VPCコンポーネント
- **VPC**: 10.0.0.0/16 CIDR
- **パブリックサブネット**: ap-northeast-1c (10.0.1.0/24)
- **プライベートサブネット1**: ap-northeast-1c (10.0.2.0/24)
- **プライベートサブネット2**: ap-northeast-1d (10.0.3.0/24)
- **インターネットゲートウェイ**: VPCにアタッチされたインターネットアクセス用ゲートウェイ
- **パブリックルートテーブル**: デフォルトルート（0.0.0.0/0）がインターネットゲートウェイを指すルートテーブル
- **ルート関連付け**: パブリックサブネットとパブリックルートテーブルの関連付け

#### RDSコンポーネント
- **RDSインスタンス1**: PostgreSQL 14, db.t3.micro, ap-northeast-1c
- **RDSインスタンス2**: PostgreSQL 14, db.t3.micro, ap-northeast-1d
- **DBサブネットグループ**: プライベートサブネット用
- **セキュリティグループ**: EC2からのPostgreSQL接続許可

#### EC2コンポーネント
- **インスタンスタイプ**: t3.micro
- **AMI**: Amazon Linux 2023
- **配置**: ap-northeast-1c パブリックサブネット
- **IAMロール**: S3書き込み権限とSSM管理権限付き
- **SSMポリシー**: AmazonSSMManagedInstanceCore管理ポリシー

#### S3コンポーネント
- **バケット**: 測定結果保存用
- **バケットポリシー**: EC2からの書き込み許可

#### SSMコンポーネント
- **IAMロール**: EC2インスタンス用のSSM権限付きロール
- **管理ポリシー**: AmazonSSMManagedInstanceCore
- **インスタンスプロファイル**: EC2インスタンスへのロール割り当て
- **SSMエージェント**: Amazon Linux 2023にプリインストール済み

### 2. アプリケーションコンポーネント

#### 測定アプリケーション (Python)
```python
# 主要クラス構成
class DatabaseConnector:
    - connect_to_rds(endpoint, credentials)
    - execute_query(query)
    - close_connection()

class LatencyMeasurer:
    - measure_query_time(db_connector, query)
    - run_measurement_cycle(db_connector, iterations=10)
    - calculate_average(measurements)

class ResultsManager:
    - format_to_csv(results)
    - upload_to_s3(csv_data, bucket_name)
    - generate_filename(timestamp)

class TestOrchestrator:
    - initialize_connections()
    - run_full_test(cycles=100)
    - cleanup_resources()
```

## ネットワークルーティング設計

### ルートテーブル設計

```typescript
// CDKでのルートテーブル設定
const publicRouteTable = new ec2.RouteTable(this, 'PublicRouteTable', {
  vpc: vpc,
  routes: [
    {
      routerId: internetGateway.internetGatewayId,
      destinationCidrBlock: '0.0.0.0/0',
    }
  ]
});

// パブリックサブネットとの関連付け
new ec2.SubnetRouteTableAssociation(this, 'PublicSubnetRouteTableAssociation', {
  subnet: publicSubnet,
  routeTable: publicRouteTable,
});
```

### インターネット接続検証

```python
# Python SDKを使用したインターネット接続確認
import requests
import boto3

class NetworkConnectivityValidator:
    def verify_internet_access(self):
        try:
            response = requests.get('https://aws.amazon.com', timeout=10)
            return response.status_code == 200
        except Exception as e:
            return False
    
    def verify_s3_access(self):
        try:
            s3_client = boto3.client('s3')
            s3_client.list_buckets()
            return True
        except Exception as e:
            return False
    
    def verify_ssm_endpoint_access(self):
        try:
            ssm_client = boto3.client('ssm')
            ssm_client.describe_instance_information()
            return True
        except Exception as e:
            return False
```

### ネットワーク設定検証

```typescript
// CDKでのネットワーク設定検証
export class NetworkValidator {
  static validateRouteTableConfiguration(routeTable: ec2.RouteTable): boolean {
    const routes = routeTable.routes;
    return routes.some(route => 
      route.destinationCidrBlock === '0.0.0.0/0' && 
      route.routerId.includes('igw-')
    );
  }
  
  static validateSubnetAssociation(subnet: ec2.Subnet, routeTable: ec2.RouteTable): boolean {
    return subnet.routeTable?.routeTableId === routeTable.routeTableId;
  }
}
```

## SSM統合設計

### IAMロール設計

```typescript
// CDKでのIAMロール定義
const ec2Role = new iam.Role(this, 'EC2Role', {
  assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
  managedPolicies: [
    iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonSSMManagedInstanceCore'),
    // S3アクセス用のカスタムポリシーも含む
  ]
});

const instanceProfile = new iam.InstanceProfile(this, 'EC2InstanceProfile', {
  role: ec2Role
});
```

### SSM接続検証

```python
# Python SDKを使用したSSM接続確認
import boto3

class SSMValidator:
    def __init__(self):
        self.ssm_client = boto3.client('ssm')
    
    def verify_ssm_connection(self, instance_id):
        try:
            response = self.ssm_client.describe_instance_information(
                Filters=[{'Key': 'InstanceIds', 'Values': [instance_id]}]
            )
            return len(response['InstanceInformationList']) > 0
        except Exception as e:
            return False
    
    def send_test_command(self, instance_id):
        return self.ssm_client.send_command(
            InstanceIds=[instance_id],
            DocumentName='AWS-RunShellScript',
            Parameters={'commands': ['echo "SSM connection successful"']}
        )
```

### ポリシーアタッチメント検証

```typescript
// CDKでのポリシーアタッチメント後の検証
export class SSMPolicyValidator {
  static validatePolicyAttachment(role: iam.Role): boolean {
    const attachedPolicies = role.managedPolicies;
    return attachedPolicies.some(policy => 
      policy.managedPolicyArn.includes('AmazonSSMManagedInstanceCore')
    );
  }
}
```

## データモデル

### 測定結果データ構造

```csv
timestamp,az_combination,cycle_number,measurement_number,query_time_ms,average_cycle_time_ms
2024-11-06T10:00:01.123Z,same_az,1,1,2.5,
2024-11-06T10:00:01.456Z,same_az,1,2,2.3,
...
2024-11-06T10:00:05.789Z,same_az,1,10,2.7,2.45
2024-11-06T10:00:06.123Z,different_az,1,1,5.2,
...
```

### 設定データ構造

```typescript
interface TestConfiguration {
  region: string;
  availabilityZones: string[];
  instanceType: string;
  dbInstanceClass: string;
  measurementCycles: number;
  measurementsPerCycle: number;
  testQuery: string;
}
```

## エラーハンドリング

### 1. インフラストラクチャエラー
- **CDKデプロイエラー**: スタック作成失敗時のロールバック
- **リソース制限エラー**: AZ可用性チェックとフォールバック
- **権限エラー**: IAMポリシー検証とエラーメッセージ
- **SSMポリシーエラー**: ポリシーアタッチメント失敗の検出と修復
- **ネットワークルーティングエラー**: インターネットゲートウェイとルートテーブル設定の検証と修復

### 2. データベース接続エラー
- **接続タイムアウト**: 30秒タイムアウトと再試行ロジック
- **認証エラー**: 接続文字列検証とエラーログ
- **ネットワークエラー**: セキュリティグループ設定確認

### 3. 測定エラー
- **クエリ実行エラー**: SQLエラーのログ記録と継続実行
- **測定値異常**: 極端な値の検出と除外ロジック
- **S3アップロードエラー**: 再試行とローカルバックアップ

### エラー処理戦略
```python
class ErrorHandler:
    def handle_db_error(self, error, retry_count=3):
        # データベースエラーの再試行ロジック
        
    def handle_measurement_error(self, error, measurement_data):
        # 測定エラー時のデータ保護
        
    def handle_s3_error(self, error, csv_data):
        # S3エラー時のローカル保存
```

## テスト戦略

### 1. 単体テスト
- **DatabaseConnector**: モックRDSを使用した接続テスト
- **LatencyMeasurer**: 測定ロジックの精度テスト
- **ResultsManager**: CSV形式とS3アップロードのテスト

### 2. 統合テスト
- **CDKスタック**: テスト環境でのデプロイ検証
- **エンドツーエンド**: 実際のAWS環境での測定実行
- **パフォーマンス**: 大量データ処理の負荷テスト

### 3. インフラテスト
- **リソース作成**: 全リソースの正常作成確認
- **ネットワーク接続**: EC2-RDS間の接続性確認
- **インターネット接続**: EC2からインターネットへのアクセス確認
- **ルーティング設定**: ルートテーブルとサブネット関連付けの検証
- **セキュリティ**: セキュリティグループ設定の検証
- **SSM接続**: EC2インスタンスのSSMエージェント接続確認
- **IAMポリシー**: SSM管理ポリシーのアタッチメント検証

### テスト実行環境
```bash
# 単体テスト
npm run test:unit

# 統合テスト
npm run test:integration

# インフラテスト
npm run test:infrastructure

# 全テスト実行
npm run test:all
```

## セキュリティ考慮事項

### 1. ネットワークセキュリティ
- RDSインスタンスはプライベートサブネットに配置
- セキュリティグループで最小権限の原則を適用
- NACLによる追加のネットワーク制御

### 2. 認証・認可
- EC2インスタンスにはIAMロールを使用
- IAMロールにAmazonSSMManagedInstanceCoreポリシーをアタッチ
- RDS接続には専用のデータベースユーザーを作成
- S3バケットには最小権限のポリシーを適用
- SSM権限は最小権限の原則に従い管理ポリシーのみ使用

### 3. データ保護
- RDS暗号化の有効化
- S3バケット暗号化の有効化
- 測定データに機密情報を含めない

## デプロイメント戦略

### 1. CDKデプロイメント
```bash
# 依存関係インストール
npm install

# CDKブートストラップ
cdk bootstrap

# スタックデプロイ
cdk deploy --all

# スタック削除
cdk destroy --all
```

### 2. 設定管理
- 環境変数による設定の外部化
- CDKコンテキストによるパラメータ管理
- AWS Systems Manager Parameter Storeの活用

### 3. モニタリング
- CloudWatchによるリソース監視
- 測定実行ログの記録
- エラー通知の設定