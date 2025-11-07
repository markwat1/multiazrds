# ネットワーク設定とトラブルシューティングガイド

## 概要

このガイドでは、AWS RDS Latency Testシステムのネットワーク設定と、ネットワーク関連の問題のトラブルシューティング手順を説明します。

## ネットワークアーキテクチャ

### 全体構成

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
└── Security Groups
    ├── EC2 Security Group (SSH, HTTPS outbound)
    └── RDS Security Group (PostgreSQL from EC2)
```

### ネットワークコンポーネント

#### 1. VPC (Virtual Private Cloud)
- **CIDR**: 10.0.0.0/16
- **DNS解決**: 有効
- **DNSホスト名**: 有効
- **テナンシー**: デフォルト

#### 2. サブネット構成

| サブネット | AZ | CIDR | タイプ | 用途 |
|-----------|-----|------|-------|------|
| Public Subnet | ap-northeast-1c | 10.0.1.0/24 | パブリック | EC2インスタンス |
| Private Subnet 1 | ap-northeast-1c | 10.0.2.0/24 | プライベート | RDS (同一AZ) |
| Private Subnet 2 | ap-northeast-1d | 10.0.3.0/24 | プライベート | RDS (異なるAZ) |

#### 3. ルーティング

**パブリックルートテーブル**
| 宛先 | ターゲット | 説明 |
|------|-----------|------|
| 10.0.0.0/16 | Local | VPC内通信 |
| 0.0.0.0/0 | Internet Gateway | インターネット通信 |

**プライベートルートテーブル**
| 宛先 | ターゲット | 説明 |
|------|-----------|------|
| 10.0.0.0/16 | Local | VPC内通信のみ |

## CDKでのネットワーク設定

### VPCとサブネットの作成

```typescript
// src/stacks/network-stack.ts
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as cdk from 'aws-cdk-lib';

export class NetworkStack extends cdk.Stack {
  public readonly vpc: ec2.Vpc;
  public readonly publicSubnet: ec2.Subnet;
  public readonly privateSubnet1: ec2.Subnet;
  public readonly privateSubnet2: ec2.Subnet;

  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // VPCの作成
    this.vpc = new ec2.Vpc(this, 'RdsLatencyTestVpc', {
      ipAddresses: ec2.IpAddresses.cidr('10.0.0.0/16'),
      enableDnsHostnames: true,
      enableDnsSupport: true,
      subnetConfiguration: [], // 手動でサブネットを作成
    });

    // インターネットゲートウェイの作成
    const internetGateway = new ec2.CfnInternetGateway(this, 'InternetGateway');
    
    // インターネットゲートウェイをVPCにアタッチ
    new ec2.CfnVPCGatewayAttachment(this, 'VpcGatewayAttachment', {
      vpcId: this.vpc.vpcId,
      internetGatewayId: internetGateway.ref,
    });

    // パブリックサブネットの作成
    this.publicSubnet = new ec2.Subnet(this, 'PublicSubnet', {
      vpc: this.vpc,
      cidrBlock: '10.0.1.0/24',
      availabilityZone: 'ap-northeast-1c',
      mapPublicIpOnLaunch: true,
    });

    // プライベートサブネット1の作成 (ap-northeast-1c)
    this.privateSubnet1 = new ec2.Subnet(this, 'PrivateSubnet1', {
      vpc: this.vpc,
      cidrBlock: '10.0.2.0/24',
      availabilityZone: 'ap-northeast-1c',
      mapPublicIpOnLaunch: false,
    });

    // プライベートサブネット2の作成 (ap-northeast-1d)
    this.privateSubnet2 = new ec2.Subnet(this, 'PrivateSubnet2', {
      vpc: this.vpc,
      cidrBlock: '10.0.3.0/24',
      availabilityZone: 'ap-northeast-1d',
      mapPublicIpOnLaunch: false,
    });

    // パブリックルートテーブルの作成
    const publicRouteTable = new ec2.RouteTable(this, 'PublicRouteTable', {
      vpc: this.vpc,
    });

    // デフォルトルートの追加 (0.0.0.0/0 → Internet Gateway)
    new ec2.Route(this, 'PublicRoute', {
      routeTable: publicRouteTable,
      destination: '0.0.0.0/0',
      target: ec2.RouterType.gateway(internetGateway.ref),
    });

    // パブリックサブネットとルートテーブルの関連付け
    new ec2.SubnetRouteTableAssociation(this, 'PublicSubnetRouteTableAssociation', {
      subnet: this.publicSubnet,
      routeTable: publicRouteTable,
    });

    // プライベートルートテーブルの作成
    const privateRouteTable = new ec2.RouteTable(this, 'PrivateRouteTable', {
      vpc: this.vpc,
    });

    // プライベートサブネットとルートテーブルの関連付け
    new ec2.SubnetRouteTableAssociation(this, 'PrivateSubnet1RouteTableAssociation', {
      subnet: this.privateSubnet1,
      routeTable: privateRouteTable,
    });

    new ec2.SubnetRouteTableAssociation(this, 'PrivateSubnet2RouteTableAssociation', {
      subnet: this.privateSubnet2,
      routeTable: privateRouteTable,
    });
  }
}
```

### セキュリティグループの設定

```typescript
// EC2用セキュリティグループ
const ec2SecurityGroup = new ec2.SecurityGroup(this, 'EC2SecurityGroup', {
  vpc: vpc,
  description: 'Security group for EC2 instance',
  allowAllOutbound: true, // 全てのアウトバウンド通信を許可
});

// HTTPSアウトバウンド（明示的に定義する場合）
ec2SecurityGroup.addEgressRule(
  ec2.Peer.anyIpv4(),
  ec2.Port.tcp(443),
  'HTTPS outbound for AWS API calls'
);

// PostgreSQLアウトバウンド（RDS接続用）
ec2SecurityGroup.addEgressRule(
  ec2.Peer.ipv4('10.0.0.0/16'),
  ec2.Port.tcp(5432),
  'PostgreSQL outbound to RDS'
);

// RDS用セキュリティグループ
const rdsSecurityGroup = new ec2.SecurityGroup(this, 'RDSSecurityGroup', {
  vpc: vpc,
  description: 'Security group for RDS instances',
  allowAllOutbound: false, // アウトバウンド通信を制限
});

// EC2からのPostgreSQL接続を許可
rdsSecurityGroup.addIngressRule(
  ec2SecurityGroup,
  ec2.Port.tcp(5432),
  'PostgreSQL from EC2'
);
```

## ネットワーク接続の検証

### 自動検証スクリプト

```python
#!/usr/bin/env python3
# scripts/validate-network.py

import boto3
import requests
import socket
import subprocess
import sys
from botocore.exceptions import ClientError

class NetworkValidator:
    def __init__(self):
        self.ec2_client = boto3.client('ec2')
        self.ssm_client = boto3.client('ssm')
        
    def validate_vpc_configuration(self):
        """VPC設定の検証"""
        print("=== VPC設定の検証 ===")
        
        try:
            # VPCの確認
            vpcs = self.ec2_client.describe_vpcs(
                Filters=[{'Name': 'tag:Name', 'Values': ['*RdsLatencyTest*']}]
            )
            
            if not vpcs['Vpcs']:
                print("❌ 対象VPCが見つかりません")
                return False
                
            vpc = vpcs['Vpcs'][0]
            vpc_id = vpc['VpcId']
            print(f"✓ VPC発見: {vpc_id} ({vpc['CidrBlock']})")
            
            # DNS設定の確認
            if vpc.get('EnableDnsHostnames') and vpc.get('EnableDnsSupport'):
                print("✓ DNS設定: 有効")
            else:
                print("⚠️  DNS設定: 無効（問題の可能性あり）")
            
            return True
            
        except ClientError as e:
            print(f"❌ VPC確認エラー: {e}")
            return False
    
    def validate_subnet_configuration(self):
        """サブネット設定の検証"""
        print("\n=== サブネット設定の検証 ===")
        
        try:
            subnets = self.ec2_client.describe_subnets(
                Filters=[{'Name': 'tag:Name', 'Values': ['*RdsLatencyTest*']}]
            )
            
            subnet_types = {}
            for subnet in subnets['Subnets']:
                subnet_id = subnet['SubnetId']
                cidr = subnet['CidrBlock']
                az = subnet['AvailabilityZone']
                
                # ルートテーブルの確認
                route_tables = self.ec2_client.describe_route_tables(
                    Filters=[{'Name': 'association.subnet-id', 'Values': [subnet_id]}]
                )
                
                is_public = False
                if route_tables['RouteTables']:
                    for route in route_tables['RouteTables'][0]['Routes']:
                        if route.get('DestinationCidrBlock') == '0.0.0.0/0' and 'GatewayId' in route:
                            if route['GatewayId'].startswith('igw-'):
                                is_public = True
                                break
                
                subnet_type = "パブリック" if is_public else "プライベート"
                subnet_types[subnet_type] = subnet_types.get(subnet_type, 0) + 1
                
                print(f"✓ {subnet_type}サブネット: {subnet_id} ({cidr}) in {az}")
            
            # 期待される構成の確認
            if subnet_types.get("パブリック", 0) >= 1 and subnet_types.get("プライベート", 0) >= 2:
                print("✓ サブネット構成: 正常")
                return True
            else:
                print("❌ サブネット構成: 不正（パブリック1個、プライベート2個が必要）")
                return False
                
        except ClientError as e:
            print(f"❌ サブネット確認エラー: {e}")
            return False
    
    def validate_internet_gateway(self):
        """インターネットゲートウェイの検証"""
        print("\n=== インターネットゲートウェイの検証 ===")
        
        try:
            # VPCの取得
            vpcs = self.ec2_client.describe_vpcs(
                Filters=[{'Name': 'tag:Name', 'Values': ['*RdsLatencyTest*']}]
            )
            
            if not vpcs['Vpcs']:
                print("❌ 対象VPCが見つかりません")
                return False
                
            vpc_id = vpcs['Vpcs'][0]['VpcId']
            
            # インターネットゲートウェイの確認
            igws = self.ec2_client.describe_internet_gateways(
                Filters=[{'Name': 'attachment.vpc-id', 'Values': [vpc_id]}]
            )
            
            if not igws['InternetGateways']:
                print("❌ インターネットゲートウェイが見つかりません")
                return False
            
            igw = igws['InternetGateways'][0]
            igw_id = igw['InternetGatewayId']
            
            # アタッチメント状態の確認
            attachment = igw['Attachments'][0]
            if attachment['State'] == 'available':
                print(f"✓ インターネットゲートウェイ: {igw_id} (アタッチ済み)")
                return True
            else:
                print(f"❌ インターネットゲートウェイ: {igw_id} (状態: {attachment['State']})")
                return False
                
        except ClientError as e:
            print(f"❌ インターネットゲートウェイ確認エラー: {e}")
            return False
    
    def validate_route_tables(self):
        """ルートテーブルの検証"""
        print("\n=== ルートテーブルの検証 ===")
        
        try:
            # VPCの取得
            vpcs = self.ec2_client.describe_vpcs(
                Filters=[{'Name': 'tag:Name', 'Values': ['*RdsLatencyTest*']}]
            )
            
            if not vpcs['Vpcs']:
                print("❌ 対象VPCが見つかりません")
                return False
                
            vpc_id = vpcs['Vpcs'][0]['VpcId']
            
            # ルートテーブルの確認
            route_tables = self.ec2_client.describe_route_tables(
                Filters=[{'Name': 'vpc-id', 'Values': [vpc_id]}]
            )
            
            public_route_found = False
            private_route_found = False
            
            for rt in route_tables['RouteTables']:
                rt_id = rt['RouteTableId']
                
                # ルートの確認
                has_igw_route = False
                for route in rt['Routes']:
                    if route.get('DestinationCidrBlock') == '0.0.0.0/0':
                        if 'GatewayId' in route and route['GatewayId'].startswith('igw-'):
                            has_igw_route = True
                            public_route_found = True
                            print(f"✓ パブリックルートテーブル: {rt_id}")
                            break
                
                if not has_igw_route:
                    # サブネット関連付けがあるかチェック
                    if rt['Associations']:
                        private_route_found = True
                        print(f"✓ プライベートルートテーブル: {rt_id}")
            
            if public_route_found and private_route_found:
                print("✓ ルートテーブル設定: 正常")
                return True
            else:
                print("❌ ルートテーブル設定: 不正")
                return False
                
        except ClientError as e:
            print(f"❌ ルートテーブル確認エラー: {e}")
            return False
    
    def validate_security_groups(self):
        """セキュリティグループの検証"""
        print("\n=== セキュリティグループの検証 ===")
        
        try:
            # VPCの取得
            vpcs = self.ec2_client.describe_vpcs(
                Filters=[{'Name': 'tag:Name', 'Values': ['*RdsLatencyTest*']}]
            )
            
            if not vpcs['Vpcs']:
                print("❌ 対象VPCが見つかりません")
                return False
                
            vpc_id = vpcs['Vpcs'][0]['VpcId']
            
            # セキュリティグループの確認
            security_groups = self.ec2_client.describe_security_groups(
                Filters=[
                    {'Name': 'vpc-id', 'Values': [vpc_id]},
                    {'Name': 'group-name', 'Values': ['*EC2*', '*RDS*']}
                ]
            )
            
            ec2_sg_found = False
            rds_sg_found = False
            
            for sg in security_groups['SecurityGroups']:
                sg_id = sg['GroupId']
                sg_name = sg['GroupName']
                
                if 'EC2' in sg_name:
                    ec2_sg_found = True
                    print(f"✓ EC2セキュリティグループ: {sg_id}")
                    
                    # アウトバウンドルールの確認
                    has_https_out = any(
                        rule.get('IpProtocol') == 'tcp' and 
                        rule.get('FromPort') == 443
                        for rule in sg['IpPermissionsEgress']
                    )
                    
                    if has_https_out or any(rule.get('IpProtocol') == '-1' for rule in sg['IpPermissionsEgress']):
                        print("  ✓ HTTPS アウトバウンド: 許可")
                    else:
                        print("  ⚠️  HTTPS アウトバウンド: 制限あり")
                
                elif 'RDS' in sg_name:
                    rds_sg_found = True
                    print(f"✓ RDSセキュリティグループ: {sg_id}")
                    
                    # PostgreSQLインバウンドルールの確認
                    has_pg_in = any(
                        rule.get('IpProtocol') == 'tcp' and 
                        rule.get('FromPort') == 5432
                        for rule in sg['IpPermissions']
                    )
                    
                    if has_pg_in:
                        print("  ✓ PostgreSQL インバウンド: 許可")
                    else:
                        print("  ❌ PostgreSQL インバウンド: 未設定")
            
            if ec2_sg_found and rds_sg_found:
                print("✓ セキュリティグループ設定: 正常")
                return True
            else:
                print("❌ セキュリティグループ設定: 不正")
                return False
                
        except ClientError as e:
            print(f"❌ セキュリティグループ確認エラー: {e}")
            return False
    
    def validate_connectivity_from_ec2(self):
        """EC2からの接続性テスト"""
        print("\n=== EC2からの接続性テスト ===")
        
        try:
            # EC2インスタンスの取得
            instances = self.ec2_client.describe_instances(
                Filters=[
                    {'Name': 'tag:Name', 'Values': ['*LatencyTest*']},
                    {'Name': 'instance-state-name', 'Values': ['running']}
                ]
            )
            
            if not instances['Reservations']:
                print("❌ 実行中のEC2インスタンスが見つかりません")
                return False
            
            instance_id = instances['Reservations'][0]['Instances'][0]['InstanceId']
            print(f"✓ EC2インスタンス: {instance_id}")
            
            # SSMコマンドでネットワークテスト
            test_commands = [
                'curl -s --connect-timeout 5 https://aws.amazon.com > /dev/null && echo "Internet: OK" || echo "Internet: NG"',
                'curl -s --connect-timeout 5 https://s3.ap-northeast-1.amazonaws.com > /dev/null && echo "S3: OK" || echo "S3: NG"',
                'curl -s --connect-timeout 5 https://ssm.ap-northeast-1.amazonaws.com > /dev/null && echo "SSM: OK" || echo "SSM: NG"',
                'nslookup aws.amazon.com > /dev/null && echo "DNS: OK" || echo "DNS: NG"'
            ]
            
            response = self.ssm_client.send_command(
                InstanceIds=[instance_id],
                DocumentName='AWS-RunShellScript',
                Parameters={'commands': test_commands}
            )
            
            command_id = response['Command']['CommandId']
            print(f"接続テストを実行中... (コマンドID: {command_id})")
            
            # 結果の確認（最大30秒待機）
            import time
            for i in range(30):
                try:
                    result = self.ssm_client.get_command_invocation(
                        CommandId=command_id,
                        InstanceId=instance_id
                    )
                    
                    if result['Status'] == 'Success':
                        print("接続テスト結果:")
                        for line in result['StandardOutputContent'].strip().split('\n'):
                            if line.strip():
                                if 'OK' in line:
                                    print(f"  ✓ {line}")
                                else:
                                    print(f"  ❌ {line}")
                        return 'NG' not in result['StandardOutputContent']
                    elif result['Status'] in ['Failed', 'Cancelled', 'TimedOut']:
                        print(f"❌ 接続テスト失敗: {result['Status']}")
                        if result.get('StandardErrorContent'):
                            print(f"エラー: {result['StandardErrorContent']}")
                        return False
                    else:
                        time.sleep(1)
                        
                except ClientError as e:
                    if 'InvocationDoesNotExist' in str(e):
                        time.sleep(1)
                        continue
                    else:
                        raise
            
            print("❌ 接続テストがタイムアウトしました")
            return False
            
        except ClientError as e:
            print(f"❌ 接続テストエラー: {e}")
            return False
    
    def run_all_validations(self):
        """全ての検証を実行"""
        print("AWS RDS Latency Test - ネットワーク設定検証")
        print("=" * 50)
        
        validations = [
            self.validate_vpc_configuration,
            self.validate_subnet_configuration,
            self.validate_internet_gateway,
            self.validate_route_tables,
            self.validate_security_groups,
            self.validate_connectivity_from_ec2
        ]
        
        results = []
        for validation in validations:
            try:
                result = validation()
                results.append(result)
            except Exception as e:
                print(f"❌ 検証中にエラーが発生しました: {e}")
                results.append(False)
        
        print("\n" + "=" * 50)
        print("検証結果サマリー:")
        
        validation_names = [
            "VPC設定",
            "サブネット設定", 
            "インターネットゲートウェイ",
            "ルートテーブル",
            "セキュリティグループ",
            "EC2接続性"
        ]
        
        for i, (name, result) in enumerate(zip(validation_names, results)):
            status = "✓ 正常" if result else "❌ 異常"
            print(f"{name}: {status}")
        
        overall_result = all(results)
        print(f"\n全体結果: {'✓ 全て正常' if overall_result else '❌ 問題あり'}")
        
        return overall_result

if __name__ == "__main__":
    validator = NetworkValidator()
    success = validator.run_all_validations()
    sys.exit(0 if success else 1)
```

## トラブルシューティング

### 1. インターネット接続の問題

#### 症状
```bash
# EC2インスタンス内で
curl https://aws.amazon.com
# curl: (7) Failed to connect to aws.amazon.com port 443: Connection timed out
```

#### 原因と解決方法

**原因1: インターネットゲートウェイが未設定**
```bash
# 確認方法
aws ec2 describe-internet-gateways --filters "Name=attachment.vpc-id,Values=vpc-xxxxxxxxx"

# 解決方法: CDKで再デプロイ
npm run deploy
```

**原因2: ルートテーブルの設定不備**
```bash
# 確認方法
aws ec2 describe-route-tables --filters "Name=vpc-id,Values=vpc-xxxxxxxxx"

# 期待される結果: 0.0.0.0/0 → igw-xxxxxxxxx のルートが存在

# 手動修正（緊急時のみ）
aws ec2 create-route \
  --route-table-id rtb-xxxxxxxxx \
  --destination-cidr-block 0.0.0.0/0 \
  --gateway-id igw-xxxxxxxxx
```

**原因3: セキュリティグループの制限**
```bash
# 確認方法
aws ec2 describe-security-groups --group-ids sg-xxxxxxxxx

# アウトバウンドルールの確認
# 期待される結果: 0.0.0.0/0:443 (HTTPS) または 0.0.0.0/0:all が許可

# 手動修正（緊急時のみ）
aws ec2 authorize-security-group-egress \
  --group-id sg-xxxxxxxxx \
  --protocol tcp \
  --port 443 \
  --cidr 0.0.0.0/0
```

### 2. RDS接続の問題

#### 症状
```bash
# EC2インスタンス内で
psql -h rds-endpoint.ap-northeast-1.rds.amazonaws.com -U testuser -d testdb
# psql: error: connection to server at "rds-endpoint..." failed: Connection timed out
```

#### 原因と解決方法

**原因1: セキュリティグループの設定不備**
```bash
# RDSセキュリティグループの確認
aws ec2 describe-security-groups --group-ids sg-rds-xxxxxxxxx

# 期待される結果: EC2セキュリティグループからのポート5432が許可

# 手動修正
aws ec2 authorize-security-group-ingress \
  --group-id sg-rds-xxxxxxxxx \
  --protocol tcp \
  --port 5432 \
  --source-group sg-ec2-xxxxxxxxx
```

**原因2: サブネットグループの設定不備**
```bash
# DBサブネットグループの確認
aws rds describe-db-subnet-groups

# 期待される結果: 複数のAZにまたがるプライベートサブネット

# 手動修正（CDKで再デプロイ推奨）
aws rds modify-db-subnet-group \
  --db-subnet-group-name my-subnet-group \
  --subnet-ids subnet-xxxxxxxxx subnet-yyyyyyyyy
```

**原因3: NACLの制限**
```bash
# ネットワークACLの確認
aws ec2 describe-network-acls --filters "Name=vpc-id,Values=vpc-xxxxxxxxx"

# デフォルトNACLは通常問題ないが、カスタムNACLがある場合は確認
```

### 3. DNS解決の問題

#### 症状
```bash
# EC2インスタンス内で
nslookup aws.amazon.com
# ;; connection timed out; no servers could be reached
```

#### 原因と解決方法

**原因1: VPCのDNS設定が無効**
```bash
# 確認方法
aws ec2 describe-vpcs --vpc-ids vpc-xxxxxxxxx \
  --query 'Vpcs[0].[EnableDnsHostnames,EnableDnsSupport]'

# 期待される結果: [true, true]

# 手動修正
aws ec2 modify-vpc-attribute --vpc-id vpc-xxxxxxxxx --enable-dns-hostnames
aws ec2 modify-vpc-attribute --vpc-id vpc-xxxxxxxxx --enable-dns-support
```

**原因2: DHCPオプションセットの問題**
```bash
# 確認方法
aws ec2 describe-dhcp-options

# デフォルトのDHCPオプションセットを使用していることを確認
```

### 4. パフォーマンスの問題

#### 症状
- 遅延が期待値より大幅に高い
- 接続が不安定

#### 診断方法

**ネットワーク遅延の測定**
```bash
# EC2インスタンス内で
# 同一AZ内のRDSへの遅延
time psql -h same-az-rds-endpoint -U user -d db -c "SELECT 1;" > /dev/null

# 異なるAZのRDSへの遅延  
time psql -h different-az-rds-endpoint -U user -d db -c "SELECT 1;" > /dev/null

# ネットワーク層での遅延測定
ping -c 10 same-az-rds-endpoint
ping -c 10 different-az-rds-endpoint
```

**MTU設定の確認**
```bash
# 現在のMTU確認
ip link show eth0

# MTU Discovery テスト
ping -M do -s 1472 aws.amazon.com  # 1500 - 28 = 1472
ping -M do -s 8972 aws.amazon.com  # 9000 - 28 = 8972 (Jumbo frames)

# 最適なMTUサイズの発見
for size in 1500 1400 1300 1200; do
  echo "Testing MTU $size"
  ping -M do -s $((size-28)) -c 1 aws.amazon.com && echo "MTU $size: OK" || echo "MTU $size: NG"
done
```

**Enhanced Networkingの確認**
```bash
# EC2インスタンスでの確認
ethtool -i eth0 | grep driver
# 期待される結果: ena (Elastic Network Adapter)

# SR-IOVの確認
lspci | grep -i ethernet
```

### 5. VPCエンドポイントの設定（プライベートサブネット用）

#### VPCエンドポイントが必要なサービス

```typescript
// プライベートサブネットのEC2からAWSサービスにアクセスする場合
const vpcEndpoints = [
  // S3用（Gateway型）
  new ec2.VpcEndpoint(this, 'S3Endpoint', {
    vpc: vpc,
    service: ec2.VpcEndpointService.S3,
    vpcEndpointType: ec2.VpcEndpointType.GATEWAY,
    routeTableIds: [privateRouteTable.routeTableId]
  }),
  
  // SSM用（Interface型）
  new ec2.VpcEndpoint(this, 'SSMEndpoint', {
    vpc: vpc,
    service: ec2.VpcEndpointService.SSM,
    vpcEndpointType: ec2.VpcEndpointType.INTERFACE,
    subnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }
  }),
  
  // SSM Messages用
  new ec2.VpcEndpoint(this, 'SSMMessagesEndpoint', {
    vpc: vpc,
    service: ec2.VpcEndpointService.SSM_MESSAGES,
    vpcEndpointType: ec2.VpcEndpointType.INTERFACE,
    subnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }
  }),
  
  // EC2 Messages用
  new ec2.VpcEndpoint(this, 'EC2MessagesEndpoint', {
    vpc: vpc,
    service: ec2.VpcEndpointService.EC2_MESSAGES,
    vpcEndpointType: ec2.VpcEndpointType.INTERFACE,
    subnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }
  })
];
```

## 監視とログ

### VPC Flow Logs

```bash
# VPC Flow Logsの有効化
aws ec2 create-flow-logs \
  --resource-type VPC \
  --resource-ids vpc-xxxxxxxxx \
  --traffic-type ALL \
  --log-destination-type cloud-watch-logs \
  --log-group-name VPCFlowLogs

# Flow Logsの確認
aws logs filter-log-events \
  --log-group-name VPCFlowLogs \
  --filter-pattern "{ $.action = \"REJECT\" }"
```

### CloudWatch メトリクス

```bash
# ネットワークメトリクスの確認
aws cloudwatch get-metric-statistics \
  --namespace AWS/EC2 \
  --metric-name NetworkIn \
  --dimensions Name=InstanceId,Value=i-xxxxxxxxx \
  --start-time 2024-01-01T00:00:00Z \
  --end-time 2024-01-01T01:00:00Z \
  --period 300 \
  --statistics Average
```

### カスタムメトリクス

```python
# ネットワーク遅延のカスタムメトリクス送信
import boto3
import time
import subprocess

cloudwatch = boto3.client('cloudwatch')

def measure_network_latency(host):
    """ネットワーク遅延を測定"""
    try:
        result = subprocess.run(
            ['ping', '-c', '1', host],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode == 0:
            # ping結果から遅延を抽出
            output = result.stdout
            for line in output.split('\n'):
                if 'time=' in line:
                    latency = float(line.split('time=')[1].split(' ms')[0])
                    return latency
        return None
    except:
        return None

def send_latency_metric(host, latency):
    """CloudWatchにメトリクスを送信"""
    cloudwatch.put_metric_data(
        Namespace='Network/Latency',
        MetricData=[
            {
                'MetricName': 'PingLatency',
                'Dimensions': [
                    {
                        'Name': 'Host',
                        'Value': host
                    }
                ],
                'Value': latency,
                'Unit': 'Milliseconds',
                'Timestamp': time.time()
            }
        ]
    )

# 使用例
hosts = ['aws.amazon.com', 'rds-endpoint.amazonaws.com']
for host in hosts:
    latency = measure_network_latency(host)
    if latency:
        send_latency_metric(host, latency)
```

## セキュリティのベストプラクティス

### 1. ネットワークセグメンテーション

```typescript
// 階層化されたセキュリティ設計
const webTierSG = new ec2.SecurityGroup(this, 'WebTierSG', {
  vpc: vpc,
  description: 'Web tier security group'
});

const appTierSG = new ec2.SecurityGroup(this, 'AppTierSG', {
  vpc: vpc,
  description: 'Application tier security group'
});

const dbTierSG = new ec2.SecurityGroup(this, 'DBTierSG', {
  vpc: vpc,
  description: 'Database tier security group'
});

// Web → App
appTierSG.addIngressRule(webTierSG, ec2.Port.tcp(8080), 'Web to App');

// App → DB
dbTierSG.addIngressRule(appTierSG, ec2.Port.tcp(5432), 'App to DB');
```

### 2. NACLによる追加保護

```typescript
// カスタムNetwork ACL
const customNacl = new ec2.NetworkAcl(this, 'CustomNACL', {
  vpc: vpc,
  subnetSelection: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }
});

// インバウンドルール
customNacl.addEntry('AllowHTTPSInbound', {
  ruleNumber: 100,
  protocol: ec2.AclProtocol.tcp(),
  ruleAction: ec2.AclTrafficDirection.INGRESS,
  cidr: ec2.AclCidr.ipv4('10.0.0.0/16'),
  portRange: { from: 443, to: 443 }
});

// アウトバウンドルール
customNacl.addEntry('AllowHTTPSOutbound', {
  ruleNumber: 100,
  protocol: ec2.AclProtocol.tcp(),
  ruleAction: ec2.AclTrafficDirection.EGRESS,
  cidr: ec2.AclCidr.anyIpv4(),
  portRange: { from: 443, to: 443 }
});
```

## パフォーマンス最適化

### 1. Placement Groups

```typescript
// クラスター配置グループ（低遅延用）
const placementGroup = new ec2.PlacementGroup(this, 'ClusterPG', {
  strategy: ec2.PlacementGroupStrategy.CLUSTER
});

const ec2Instance = new ec2.Instance(this, 'EC2Instance', {
  // ... 他の設定
  placementGroup: placementGroup
});
```

### 2. Enhanced Networking

```typescript
// Enhanced Networkingの有効化
const ec2Instance = new ec2.Instance(this, 'EC2Instance', {
  instanceType: ec2.InstanceType.of(ec2.InstanceClass.M5, ec2.InstanceSize.LARGE),
  // Enhanced Networkingは対応インスタンスタイプで自動的に有効
});
```

### 3. ネットワーク最適化設定

```bash
# EC2インスタンス内での最適化
# TCP設定の調整
echo 'net.core.rmem_max = 134217728' >> /etc/sysctl.conf
echo 'net.core.wmem_max = 134217728' >> /etc/sysctl.conf
echo 'net.ipv4.tcp_rmem = 4096 87380 134217728' >> /etc/sysctl.conf
echo 'net.ipv4.tcp_wmem = 4096 65536 134217728' >> /etc/sysctl.conf

# 設定の適用
sysctl -p

# ネットワークインターフェースの最適化
ethtool -G eth0 rx 4096 tx 4096  # リングバッファサイズの調整
ethtool -K eth0 gso on gro on    # セグメンテーションオフロードの有効化
```

このガイドを参考に、ネットワーク設定を適切に構成し、問題が発生した場合は段階的にトラブルシューティングを行ってください。ネットワークの問題は複数の要因が絡むことが多いため、体系的なアプローチが重要です。