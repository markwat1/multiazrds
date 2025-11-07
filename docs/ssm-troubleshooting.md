# SSM設定とトラブルシューティングガイド

## 概要

このガイドでは、AWS Systems Manager (SSM) を使用したEC2インスタンス管理の設定方法と、よくある問題のトラブルシューティング手順を説明します。

## SSMの基本概念

### Systems Manager とは

AWS Systems Manager は、AWSリソースの運用データを表示し、運用タスクを自動化するためのサービスです。主な機能：

- **Session Manager**: ブラウザベースのシェルアクセス
- **Run Command**: リモートでのコマンド実行
- **Parameter Store**: 設定データの安全な保存
- **Patch Manager**: パッチ管理の自動化

### Session Manager の利点

- **セキュリティ**: SSH鍵やバスティオンホストが不要
- **監査**: 全セッションがCloudTrailに記録
- **アクセス制御**: IAMによる細かい権限制御
- **ネットワーク**: インバウンドポートの開放が不要

## 前提条件

### 必要なコンポーネント

1. **EC2インスタンス**: SSMエージェントがインストール済み
2. **IAMロール**: AmazonSSMManagedInstanceCore ポリシー付き
3. **ネットワーク**: SSMエンドポイントへのアクセス
4. **AWS CLI**: ローカル環境での操作用

### サポートされるOS

- Amazon Linux 2/2023 (プリインストール)
- Ubuntu 16.04/18.04/20.04/22.04
- CentOS 7/8
- RHEL 7/8/9
- Windows Server 2012-2022

## CDKでのSSM設定

### IAMロールの設定

```typescript
// src/stacks/compute-stack.ts
import * as iam from 'aws-cdk-lib/aws-iam';

const ec2Role = new iam.Role(this, 'EC2InstanceRole', {
  assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
  managedPolicies: [
    // SSM管理に必要な基本ポリシー
    iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonSSMManagedInstanceCore'),
    
    // CloudWatchエージェント用（オプション）
    iam.ManagedPolicy.fromAwsManagedPolicyName('CloudWatchAgentServerPolicy'),
  ],
  inlinePolicies: {
    // カスタムポリシー（必要に応じて）
    S3Access: new iam.PolicyDocument({
      statements: [
        new iam.PolicyStatement({
          effect: iam.Effect.ALLOW,
          actions: [
            's3:GetObject',
            's3:PutObject',
            's3:DeleteObject'
          ],
          resources: [`${s3Bucket.bucketArn}/*`]
        })
      ]
    })
  }
});

// インスタンスプロファイルの作成
const instanceProfile = new iam.InstanceProfile(this, 'EC2InstanceProfile', {
  role: ec2Role
});
```

### EC2インスタンスの設定

```typescript
// EC2インスタンスの作成
const ec2Instance = new ec2.Instance(this, 'EC2Instance', {
  instanceType: ec2.InstanceType.of(ec2.InstanceClass.T3, ec2.InstanceSize.MICRO),
  machineImage: ec2.MachineImage.latestAmazonLinux2023(),
  vpc: vpc,
  vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
  securityGroup: ec2SecurityGroup,
  role: ec2Role, // IAMロールの割り当て
  userData: ec2.UserData.forLinux(),
  // SSMエージェントは Amazon Linux 2023 にプリインストール済み
});

// User Dataでの追加設定（必要に応じて）
ec2Instance.addUserData(
  '#!/bin/bash',
  'yum update -y',
  
  // SSMエージェントの状態確認と再起動
  'systemctl status amazon-ssm-agent',
  'systemctl enable amazon-ssm-agent',
  'systemctl restart amazon-ssm-agent',
  
  // CloudWatchエージェントのインストール（オプション）
  'yum install -y amazon-cloudwatch-agent',
  
  // ログ設定
  'mkdir -p /var/log/ssm',
  'chmod 755 /var/log/ssm'
);
```

### ネットワーク設定

```typescript
// VPCエンドポイントの作成（プライベートサブネット用）
const ssmEndpoint = new ec2.VpcEndpoint(this, 'SSMEndpoint', {
  vpc: vpc,
  service: ec2.VpcEndpointService.SSM,
  vpcEndpointType: ec2.VpcEndpointType.INTERFACE,
  subnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
  securityGroups: [endpointSecurityGroup]
});

const ssmMessagesEndpoint = new ec2.VpcEndpoint(this, 'SSMMessagesEndpoint', {
  vpc: vpc,
  service: ec2.VpcEndpointService.SSM_MESSAGES,
  vpcEndpointType: ec2.VpcEndpointType.INTERFACE,
  subnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
  securityGroups: [endpointSecurityGroup]
});

const ec2MessagesEndpoint = new ec2.VpcEndpoint(this, 'EC2MessagesEndpoint', {
  vpc: vpc,
  service: ec2.VpcEndpointService.EC2_MESSAGES,
  vpcEndpointType: ec2.VpcEndpointType.INTERFACE,
  subnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
  securityGroups: [endpointSecurityGroup]
});
```

## SSM接続の確認

### 基本的な接続確認

```bash
# インスタンス一覧の確認
aws ssm describe-instance-information

# 特定のインスタンスの確認
aws ssm describe-instance-information \
  --filters "Key=InstanceIds,Values=i-1234567890abcdef0"

# インスタンスの詳細情報
aws ssm describe-instance-information \
  --instance-information-filter-list key=InstanceIds,valueSet=i-1234567890abcdef0 \
  --query 'InstanceInformationList[0]'
```

### 接続テスト

```bash
# Session Manager での接続テスト
aws ssm start-session --target i-1234567890abcdef0

# コマンド実行テスト
aws ssm send-command \
  --instance-ids i-1234567890abcdef0 \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=["echo Hello SSM"]'

# コマンド実行結果の確認
aws ssm get-command-invocation \
  --command-id "command-id-here" \
  --instance-id i-1234567890abcdef0
```

### 自動化スクリプト

```bash
#!/bin/bash
# scripts/test-ssm-connection.py

import boto3
import sys
import time
from botocore.exceptions import ClientError

def test_ssm_connection():
    """SSM接続をテストする"""
    ssm_client = boto3.client('ssm')
    ec2_client = boto3.client('ec2')
    
    try:
        # EC2インスタンスの取得
        print("EC2インスタンスを検索中...")
        instances = ec2_client.describe_instances(
            Filters=[
                {'Name': 'tag:Name', 'Values': ['*LatencyTest*']},
                {'Name': 'instance-state-name', 'Values': ['running']}
            ]
        )
        
        if not instances['Reservations']:
            print("❌ 対象のEC2インスタンスが見つかりません")
            return False
            
        instance_id = instances['Reservations'][0]['Instances'][0]['InstanceId']
        print(f"✓ EC2インスタンス発見: {instance_id}")
        
        # SSMエージェントの接続確認
        print("SSMエージェントの接続を確認中...")
        response = ssm_client.describe_instance_information(
            Filters=[{'Key': 'InstanceIds', 'Values': [instance_id]}]
        )
        
        if not response['InstanceInformationList']:
            print("❌ SSMエージェントが接続されていません")
            return False
            
        instance_info = response['InstanceInformationList'][0]
        print(f"✓ SSMエージェント接続済み")
        print(f"  - プラットフォーム: {instance_info.get('PlatformName', 'Unknown')}")
        print(f"  - エージェントバージョン: {instance_info.get('AgentVersion', 'Unknown')}")
        print(f"  - 最終Ping: {instance_info.get('LastPingDateTime', 'Unknown')}")
        
        # テストコマンドの実行
        print("テストコマンドを実行中...")
        command_response = ssm_client.send_command(
            InstanceIds=[instance_id],
            DocumentName='AWS-RunShellScript',
            Parameters={'commands': ['echo "SSM connection test successful"', 'date', 'whoami']}
        )
        
        command_id = command_response['Command']['CommandId']
        print(f"✓ コマンド送信完了: {command_id}")
        
        # 実行結果の確認
        print("実行結果を確認中...")
        for i in range(10):  # 最大10秒待機
            try:
                result = ssm_client.get_command_invocation(
                    CommandId=command_id,
                    InstanceId=instance_id
                )
                
                if result['Status'] == 'Success':
                    print("✓ テストコマンド実行成功")
                    print("出力:")
                    print(result['StandardOutputContent'])
                    return True
                elif result['Status'] in ['Failed', 'Cancelled', 'TimedOut']:
                    print(f"❌ テストコマンド実行失敗: {result['Status']}")
                    print("エラー:")
                    print(result.get('StandardErrorContent', 'No error details'))
                    return False
                else:
                    print(f"実行中... ({result['Status']})")
                    time.sleep(1)
                    
            except ClientError as e:
                if 'InvocationDoesNotExist' in str(e):
                    time.sleep(1)
                    continue
                else:
                    raise
        
        print("❌ テストコマンドがタイムアウトしました")
        return False
        
    except ClientError as e:
        print(f"❌ AWS API エラー: {e}")
        return False
    except Exception as e:
        print(f"❌ 予期しないエラー: {e}")
        return False

if __name__ == "__main__":
    success = test_ssm_connection()
    sys.exit(0 if success else 1)
```

## トラブルシューティング

### 1. インスタンスがSSMに表示されない

#### 症状
```bash
aws ssm describe-instance-information
# 結果が空または対象インスタンスが表示されない
```

#### 原因と解決方法

**原因1: IAMロールが設定されていない**
```bash
# 確認方法
aws ec2 describe-instances --instance-ids i-1234567890abcdef0 \
  --query 'Reservations[0].Instances[0].IamInstanceProfile'

# 解決方法: IAMロールをアタッチ
aws ec2 associate-iam-instance-profile \
  --instance-id i-1234567890abcdef0 \
  --iam-instance-profile Name=EC2InstanceProfile
```

**原因2: AmazonSSMManagedInstanceCore ポリシーが不足**
```bash
# 確認方法
aws iam list-attached-role-policies --role-name EC2InstanceRole

# 解決方法: ポリシーをアタッチ
aws iam attach-role-policy \
  --role-name EC2InstanceRole \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
```

**原因3: SSMエージェントが動作していない**
```bash
# インスタンス内での確認
sudo systemctl status amazon-ssm-agent

# 解決方法: エージェントの再起動
sudo systemctl restart amazon-ssm-agent
sudo systemctl enable amazon-ssm-agent
```

**原因4: ネットワーク接続の問題**
```bash
# インターネット接続の確認
curl -I https://ssm.ap-northeast-1.amazonaws.com

# DNS解決の確認
nslookup ssm.ap-northeast-1.amazonaws.com

# 解決方法: セキュリティグループやNACLの確認
aws ec2 describe-security-groups --group-ids sg-xxxxxxxxx
```

### 2. Session Manager接続エラー

#### 症状
```bash
aws ssm start-session --target i-1234567890abcdef0
# SessionManagerPlugin is not found. Please refer to SessionManager Documentation here: ...
```

#### 解決方法

**Session Manager プラグインのインストール**

Linux/macOS:
```bash
# macOS (Homebrew)
brew install --cask session-manager-plugin

# Linux (Ubuntu/Debian)
curl "https://s3.amazonaws.com/session-manager-downloads/plugin/latest/ubuntu_64bit/session-manager-plugin.deb" -o "session-manager-plugin.deb"
sudo dpkg -i session-manager-plugin.deb

# Linux (Amazon Linux/CentOS/RHEL)
curl "https://s3.amazonaws.com/session-manager-downloads/plugin/latest/linux_64bit/session-manager-plugin.rpm" -o "session-manager-plugin.rpm"
sudo yum install -y session-manager-plugin.rpm
```

Windows:
```powershell
# PowerShell (管理者権限)
Invoke-WebRequest -Uri "https://s3.amazonaws.com/session-manager-downloads/plugin/latest/windows/SessionManagerPluginSetup.exe" -OutFile "SessionManagerPluginSetup.exe"
.\SessionManagerPluginSetup.exe
```

### 3. コマンド実行エラー

#### 症状
```bash
aws ssm send-command --instance-ids i-1234567890abcdef0 --document-name "AWS-RunShellScript" --parameters 'commands=["ls -la"]'
# コマンドは送信されるが実行に失敗する
```

#### 原因と解決方法

**原因1: 権限不足**
```bash
# 確認方法
aws ssm get-command-invocation --command-id command-id --instance-id i-1234567890abcdef0

# 解決方法: 適切な権限でコマンドを実行
aws ssm send-command \
  --instance-ids i-1234567890abcdef0 \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=["sudo ls -la /root"]'
```

**原因2: コマンドの構文エラー**
```bash
# 正しい形式
aws ssm send-command \
  --instance-ids i-1234567890abcdef0 \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=["echo \"Hello World\"","date +%Y-%m-%d"]'
```

### 4. ログの確認と分析

#### SSMエージェントログ

```bash
# Amazon Linux/CentOS/RHEL
sudo tail -f /var/log/amazon/ssm/amazon-ssm-agent.log

# Ubuntu
sudo tail -f /var/log/amazon/ssm/amazon-ssm-agent.log

# Windows
Get-Content "C:\ProgramData\Amazon\SSM\Logs\amazon-ssm-agent.log" -Tail 50 -Wait
```

#### CloudWatch Logs

```bash
# ロググループの確認
aws logs describe-log-groups --log-group-name-prefix "/aws/ssm"

# ログストリームの確認
aws logs describe-log-streams --log-group-name "/aws/ssm/AWS-RunShellScript"

# ログの表示
aws logs tail "/aws/ssm/AWS-RunShellScript" --follow
```

### 5. パフォーマンス問題

#### 症状
- Session Manager接続が遅い
- コマンド実行に時間がかかる

#### 解決方法

**ネットワーク最適化**
```bash
# VPCエンドポイントの使用（プライベートサブネット）
# CDKでの設定例は上記参照

# MTUサイズの最適化
sudo ip link set dev eth0 mtu 9000  # Jumbo frames（対応環境のみ）
```

**リージョン最適化**
```bash
# 最寄りのリージョンを使用
export AWS_DEFAULT_REGION=ap-northeast-1

# エンドポイントの確認
aws ssm describe-instance-information --region ap-northeast-1
```

## セキュリティのベストプラクティス

### 1. 最小権限の原則

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ssm:UpdateInstanceInformation",
        "ssm:SendCommand",
        "ssm:ListCommands",
        "ssm:ListCommandInvocations",
        "ssm:DescribeInstanceInformation",
        "ssm:GetDeployablePatchSnapshotForInstance",
        "ssm:GetDefaultPatchBaseline",
        "ssm:GetManifest",
        "ssm:GetParameter",
        "ssm:GetParameters",
        "ssm:ListAssociations",
        "ssm:ListInstanceAssociations",
        "ssm:PutInventory",
        "ssm:PutComplianceItems",
        "ssm:PutConfigurePackageResult",
        "ssm:UpdateAssociationStatus",
        "ssm:UpdateInstanceAssociationStatus"
      ],
      "Resource": "*"
    }
  ]
}
```

### 2. セッション監査

```bash
# CloudTrail でのSSMアクティビティ監視
aws logs filter-log-events \
  --log-group-name CloudTrail/SSMSessions \
  --start-time 1640995200000 \
  --filter-pattern "{ $.eventName = StartSession }"

# Session Manager セッションログの有効化
aws ssm put-parameter \
  --name "/aws/ssm/session-manager/preferences" \
  --value '{
    "s3BucketName": "my-session-logs-bucket",
    "s3KeyPrefix": "session-logs/",
    "s3EncryptionEnabled": true,
    "cloudWatchLogGroupName": "/aws/ssm/session-logs",
    "cloudWatchEncryptionEnabled": true
  }' \
  --type "String"
```

### 3. アクセス制御

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ssm:StartSession"
      ],
      "Resource": [
        "arn:aws:ec2:*:*:instance/*"
      ],
      "Condition": {
        "StringEquals": {
          "ssm:resourceTag/Environment": "test"
        }
      }
    }
  ]
}
```

## 監視とアラート

### CloudWatch メトリクス

```bash
# カスタムメトリクスの送信
aws cloudwatch put-metric-data \
  --namespace "SSM/Agent" \
  --metric-data MetricName=ConnectionStatus,Value=1,Unit=Count

# アラームの作成
aws cloudwatch put-metric-alarm \
  --alarm-name "SSM-Agent-Disconnected" \
  --alarm-description "SSM Agent is disconnected" \
  --metric-name ConnectionStatus \
  --namespace SSM/Agent \
  --statistic Sum \
  --period 300 \
  --threshold 0 \
  --comparison-operator LessThanThreshold \
  --evaluation-periods 2
```

### 自動復旧スクリプト

```bash
#!/bin/bash
# scripts/ssm-health-check.sh

INSTANCE_ID=$(curl -s http://169.254.169.254/latest/meta-data/instance-id)
REGION=$(curl -s http://169.254.169.254/latest/meta-data/placement/region)

# SSMエージェントの状態確認
if ! systemctl is-active --quiet amazon-ssm-agent; then
    echo "SSM Agent is not running. Restarting..."
    sudo systemctl restart amazon-ssm-agent
    
    # CloudWatchにメトリクス送信
    aws cloudwatch put-metric-data \
      --region $REGION \
      --namespace "SSM/Agent" \
      --metric-data MetricName=RestartCount,Value=1,Unit=Count,Dimensions=Name=InstanceId,Value=$INSTANCE_ID
fi

# 接続テスト
if ! aws ssm describe-instance-information --region $REGION --instance-information-filter-list key=InstanceIds,valueSet=$INSTANCE_ID | grep -q $INSTANCE_ID; then
    echo "SSM connection failed. Checking network..."
    
    # ネットワーク診断
    if ! curl -s --connect-timeout 5 https://ssm.$REGION.amazonaws.com > /dev/null; then
        echo "Network connectivity issue detected"
        # 追加の診断処理
    fi
fi
```

## よくある質問 (FAQ)

### Q1: SSMエージェントのバージョンを確認するには？

```bash
# インスタンス内で
sudo yum list installed | grep amazon-ssm-agent
# または
/usr/bin/amazon-ssm-agent --version

# AWS CLIから
aws ssm describe-instance-information \
  --query 'InstanceInformationList[*].[InstanceId,AgentVersion]' \
  --output table
```

### Q2: プライベートサブネットでSSMを使用するには？

VPCエンドポイントが必要です：
- com.amazonaws.region.ssm
- com.amazonaws.region.ssmmessages  
- com.amazonaws.region.ec2messages

### Q3: Session Managerでファイル転送はできますか？

直接的なファイル転送機能はありませんが、以下の方法があります：
- S3を経由したファイル転送
- Run Commandでのスクリプト実行
- AWS CLIでのS3同期

### Q4: SSMの料金はかかりますか？

基本的なSSM機能（Session Manager、Run Command、Parameter Store）は無料です。
ただし、以下は課金対象：
- Parameter Store Advanced parameters
- CloudWatch Logs（ログ保存）
- S3（セッションログ保存）

このガイドを参考に、SSMを適切に設定・運用してください。問題が発生した場合は、ログを確認し、段階的にトラブルシューティングを行うことが重要です。