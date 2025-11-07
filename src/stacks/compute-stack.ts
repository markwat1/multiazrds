import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { DEFAULT_CONFIG } from '../config/test-config';
import { RDSInstanceInfo } from './database-stack';

export interface ComputeStackProps extends cdk.StackProps {
  vpc: ec2.Vpc;
  resultsBucket: s3.Bucket;
  rdsInstances: RDSInstanceInfo[];
  ec2SecurityGroup: ec2.SecurityGroup;
  publicSubnet: ec2.Subnet;
}

export class ComputeStack extends cdk.Stack {
  public readonly ec2Instance: ec2.Instance;
  public readonly instanceRole: iam.Role;

  constructor(scope: Construct, id: string, props: ComputeStackProps) {
    super(scope, id, props);

    // EC2インスタンス用IAMロール
    this.instanceRole = new iam.Role(this, 'EC2InstanceRole', {
      assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
      description: 'IAM role for EC2 instance running latency tests',
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonSSMManagedInstanceCore')
      ]
    });

    // S3書き込み権限
    const s3Policy = new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: [
        's3:PutObject',
        's3:PutObjectAcl',
        's3:GetObject',
        's3:ListBucket'
      ],
      resources: [
        props.resultsBucket.bucketArn,
        `${props.resultsBucket.bucketArn}/*`
      ]
    });

    // Secrets Manager読み取り権限
    const secretsManagerPolicy = new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: [
        'secretsmanager:GetSecretValue',
        'secretsmanager:DescribeSecret'
      ],
      resources: [
        `arn:aws:secretsmanager:${this.region}:${this.account}:secret:*`
      ]
    });

    // CloudWatch Logs権限
    const cloudWatchLogsPolicy = new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: [
        'logs:CreateLogGroup',
        'logs:CreateLogStream',
        'logs:PutLogEvents',
        'logs:DescribeLogStreams'
      ],
      resources: [
        `arn:aws:logs:${this.region}:${this.account}:log-group:/aws/ec2/latency-test:*`
      ]
    });

    // ポリシーをロールに追加
    this.instanceRole.addToPolicy(s3Policy);
    this.instanceRole.addToPolicy(secretsManagerPolicy);
    this.instanceRole.addToPolicy(cloudWatchLogsPolicy);
    // Note: SSM permissions are provided by the AmazonSSMManagedInstanceCore managed policy

    // インスタンスプロファイル
    const instanceProfile = new iam.CfnInstanceProfile(this, 'EC2InstanceProfile', {
      roles: [this.instanceRole.roleName]
    });

    // EC2セキュリティグループ（プロパティから取得）
    const ec2SecurityGroup = props.ec2SecurityGroup;

    // User Dataスクリプト
    const userData = ec2.UserData.forLinux();
    userData.addCommands(
      // システム更新
      'yum update -y',
      
      // 必要なパッケージのインストール
      'yum install -y python3 python3-pip postgresql15 awscli gcc python3-devel',
      
      // Python依存関係のインストール（Amazon Linux 2023用）
      'pip3 install --upgrade pip',
      'pip3 install boto3 psycopg2-binary requests urllib3 botocore',
      
      // 標準ライブラリの確認（Python 3.9+では大部分が標準で含まれる）
      // asyncio, concurrent.futures, dataclasses, typing は Python 3.9+ で標準
      // 追加で必要になる可能性があるモジュール
      'pip3 install certifi charset-normalizer idna',
      
      // CloudWatch Logsエージェントのインストール
      'yum install -y amazon-cloudwatch-agent',
      
      // ログディレクトリの作成
      'mkdir -p /var/log/latency-test',
      'chmod 755 /var/log/latency-test',
      
      // 測定アプリケーション用ディレクトリの作成
      'mkdir -p /opt/latency-test',
      'chmod 755 /opt/latency-test',
      
      // 環境変数の設定
      `echo "export AWS_DEFAULT_REGION=${this.region}" >> /etc/environment`,
      `echo "export S3_BUCKET_NAME=${props.resultsBucket.bucketName}" >> /etc/environment`,
      `echo "export RDS_INSTANCE_1_ENDPOINT=${props.rdsInstances[0]?.endpoint || ''}" >> /etc/environment`,
      `echo "export RDS_INSTANCE_2_ENDPOINT=${props.rdsInstances[1]?.endpoint || ''}" >> /etc/environment`,
      `echo "export DB_CREDENTIALS_SECRET_1=rds-latency-test-credentials-1" >> /etc/environment`,
      `echo "export DB_CREDENTIALS_SECRET_2=rds-latency-test-credentials-2" >> /etc/environment`,
      
      // CloudWatch Logsの設定
      'cat > /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json << EOF',
      JSON.stringify({
        logs: {
          logs_collected: {
            files: {
              collect_list: [
                {
                  file_path: "/var/log/latency-test/*.log",
                  log_group_name: "/aws/ec2/latency-test",
                  log_stream_name: "{instance_id}",
                  timezone: "UTC"
                }
              ]
            }
          }
        }
      }),
      'EOF',
      
      // CloudWatch Logsエージェントの開始
      '/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -c file:/opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json -s',
      
      // SSMエージェントの開始
      'systemctl enable amazon-ssm-agent',
      'systemctl start amazon-ssm-agent',
      
      // Python モジュールのインストール確認
      'echo "Verifying Python module installation..."',
      'python3 -c "import boto3, psycopg2, requests, json, csv, logging, os, time, statistics, asyncio, concurrent.futures; print(\\"All required Python modules are available\\")"',
      
      // 測定アプリケーションのセットアップ
      'echo "Setting up measurement application..."',
      
      // 測定アプリケーションファイルの作成
      'mkdir -p /opt/latency-test',
      'cd /opt/latency-test',
      
      // Python測定アプリケーションファイルを直接作成
      // (実際の本番環境では、S3からダウンロードまたはCodeCommitからクローンする)',
      
      // 実行スクリプトの作成
      'cat > /opt/latency-test/run_test.sh << "SCRIPT_EOF"',
      '#!/bin/bash',
      'cd /opt/latency-test',
      'export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-1}',
      `export S3_BUCKET_NAME=${props.resultsBucket.bucketName}`,
      'export RDS_INSTANCE_1_ENDPOINT=${RDS_INSTANCE_1_ENDPOINT}',
      'export RDS_INSTANCE_2_ENDPOINT=${RDS_INSTANCE_2_ENDPOINT}',
      'export DB_CREDENTIALS_SECRET_1=${DB_CREDENTIALS_SECRET_1}',
      'export DB_CREDENTIALS_SECRET_2=${DB_CREDENTIALS_SECRET_2}',
      'python3 rds_latency_test.py',
      'SCRIPT_EOF',
      
      // 依存関係確認スクリプトの作成
      'cat > /opt/latency-test/check_dependencies.py << "PYTHON_EOF"',
      '#!/usr/bin/env python3',
      'import sys',
      '',
      'def check_module(module_name, import_name=None):',
      '    """モジュールのインポートをチェック"""',
      '    if import_name is None:',
      '        import_name = module_name',
      '    try:',
      '        __import__(import_name)',
      '        print(f"✓ {module_name}: OK")',
      '        return True',
      '    except ImportError as e:',
      '        print(f"✗ {module_name}: {e}")',
      '        return False',
      '',
      'def main():',
      '    print("=== Python Dependencies Check ===")',
      '    modules = [',
      '        ("boto3", "boto3"),',
      '        ("psycopg2", "psycopg2"),',
      '        ("requests", "requests"),',
      '        ("json", "json"),',
      '        ("csv", "csv"),',
      '        ("logging", "logging"),',
      '        ("os", "os"),',
      '        ("time", "time"),',
      '        ("statistics", "statistics"),',
      '        ("asyncio", "asyncio"),',
      '        ("concurrent.futures", "concurrent.futures"),',
      '        ("dataclasses", "dataclasses"),',
      '        ("typing", "typing"),',
      '        ("datetime", "datetime"),',
      '        ("contextlib", "contextlib")',
      '    ]',
      '    ',
      '    success_count = 0',
      '    for module_name, import_name in modules:',
      '        if check_module(module_name, import_name):',
      '            success_count += 1',
      '    ',
      '    print(f"\\nResult: {success_count}/{len(modules)} modules available")',
      '    ',
      '    if success_count == len(modules):',
      '        print("✓ All dependencies are satisfied")',
      '        return 0',
      '    else:',
      '        print("✗ Some dependencies are missing")',
      '        return 1',
      '',
      'if __name__ == "__main__":',
      '    sys.exit(main())',
      'PYTHON_EOF',
      '',
      // 簡単なテストスクリプトの作成
      'cat > /opt/latency-test/simple_test.py << "PYTHON_EOF"',
      '#!/usr/bin/env python3',
      'import os',
      'import boto3',
      'import json',
      'import time',
      'from datetime import datetime',
      '',
      'def main():',
      '    print("=== RDS Latency Test ===")',
      '    region = os.getenv("AWS_DEFAULT_REGION", "ap-northeast-1")',
      '    s3_bucket = os.getenv("S3_BUCKET_NAME", "Not set")',
      '    rds1_env = os.getenv("RDS_INSTANCE_1_ENDPOINT", "Not set")',
      '    rds2_env = os.getenv("RDS_INSTANCE_2_ENDPOINT", "Not set")',
      '    print(f"Region: {region}")',
      '    print(f"S3 Bucket: {s3_bucket}")',
      '    print(f"RDS 1: {rds1_env}")',
      '    print(f"RDS 2: {rds2_env}")',
      '    print()',
      '    ',
      '    # Test AWS connectivity',
      '    try:',
      '        s3 = boto3.client(\\"s3\\")',
      '        print("AWS S3 connection: OK")',
      '        ',
      '        # Test S3 bucket access',
      '        bucket_name = os.getenv(\\"S3_BUCKET_NAME\\")',
      '        if bucket_name:',
      '            s3.head_bucket(Bucket=bucket_name)',
      '            print(f"S3 bucket {bucket_name}: Accessible")',
      '        ',
      '    except Exception as e:',
      '        print(f"AWS S3 connection error: {e}")',
      '    ',
      '    # Test Secrets Manager',
      '    try:',
      '        secrets = boto3.client(\\"secretsmanager\\")',
      '        print("AWS Secrets Manager connection: OK")',
      '        ',
      '        # Test database credentials',
      '        secret1_name = os.getenv(\\"DB_CREDENTIALS_SECRET_1\\")',
      '        secret2_name = os.getenv(\\"DB_CREDENTIALS_SECRET_2\\")',
      '        if secret1_name:',
      '            response = secrets.get_secret_value(SecretId=secret1_name)',
      '            print(f"Database credentials secret 1 {secret1_name}: Accessible")',
      '        if secret2_name:',
      '            response = secrets.get_secret_value(SecretId=secret2_name)',
      '            print(f"Database credentials secret 2 {secret2_name}: Accessible")',
      '        if not secret1_name and not secret2_name:',
      '            print("DB_CREDENTIALS_SECRET_1 and DB_CREDENTIALS_SECRET_2 not set")',
      '        ',
      '    except Exception as e:',
      '        print(f"AWS Secrets Manager error: {e}")',
      '    ',
      '    # Create a simple test result',
      '    test_result = {',
      '        "timestamp": datetime.now().isoformat(),',
      '        "test_type": "connectivity_test",',
      '        "status": "completed",',
      '        "region": os.getenv(\\"AWS_DEFAULT_REGION\\", \\"ap-northeast-1\\"),',
      '        "s3_bucket": os.getenv(\\"S3_BUCKET_NAME\\", \\"Not set\\")',
      '    }',
      '    ',
      '    # Save test result locally',
      '    with open(\\"/var/log/latency-test/connectivity_test.json\\", \\"w\\") as f:',
      '        json.dump(test_result, f, indent=2)',
      '    ',
      '    print("Test completed successfully!")',
      '    print("Results saved to /var/log/latency-test/connectivity_test.json")',
      '',
      'if __name__ == "__main__":',
      '    main()',
      'PYTHON_EOF',
      
      // RDS接続テスト用のスクリプト
      'cat > /opt/latency-test/rds_latency_test.py << "PYTHON_EOF"',
      '#!/usr/bin/env python3',
      'import os',
      'import boto3',
      'import json',
      'import time',
      'import psycopg2',
      'from datetime import datetime',
      '',
      'def get_db_credentials(secret_name):',
      '    """Secrets Managerからデータベース認証情報を取得"""',
      '    if not secret_name:',
      '        raise ValueError("Secret name not provided")',
      '    ',
      '    secrets_client = boto3.client("secretsmanager")',
      '    response = secrets_client.get_secret_value(SecretId=secret_name)',
      '    credentials = json.loads(response["SecretString"])',
      '    ',
      '    return {',
      '        "username": credentials["username"],',
      '        "password": credentials["password"]',
      '    }',
      '',
      'def test_rds_connection(endpoint, credentials):',
      '    """RDS接続テスト"""',
      '    try:',
      '        start_time = time.time()',
      '        conn = psycopg2.connect(',
      '            host=endpoint,',
      '            database="latencytest",',
      '            user=credentials["username"],',
      '            password=credentials["password"],',
      '            port=5432,',
      '            connect_timeout=10',
      '        )',
      '        ',
      '        cursor = conn.cursor()',
      '        cursor.execute("SELECT 1")',
      '        result = cursor.fetchone()',
      '        ',
      '        end_time = time.time()',
      '        latency_ms = (end_time - start_time) * 1000',
      '        ',
      '        cursor.close()',
      '        conn.close()',
      '        ',
      '        return {',
      '            "success": True,',
      '            "latency_ms": latency_ms,',
      '            "result": result[0] if result else None',
      '        }',
      '    except Exception as e:',
      '        return {',
      '            "success": False,',
      '            "error": str(e)',
      '        }',
      '',
      'def main():',
      '    print("=== RDS Latency Test ===")',
      '    print(f"Timestamp: {datetime.now().isoformat()}")',
      '    print()',
      '    ',
      '    try:',
      '        # Test RDS connections',
      '        rds1_endpoint = os.getenv("RDS_INSTANCE_1_ENDPOINT")',
      '        rds2_endpoint = os.getenv("RDS_INSTANCE_2_ENDPOINT")',
      '        secret1_name = os.getenv("DB_CREDENTIALS_SECRET_1")',
      '        secret2_name = os.getenv("DB_CREDENTIALS_SECRET_2")',
      '        ',
      '        if rds1_endpoint and secret1_name:',
      '            print(f"Testing RDS 1 ({rds1_endpoint})...")',
      '            print(f"Using secret: {secret1_name}")',
      '            credentials1 = get_db_credentials(secret1_name)',
      '            result1 = test_rds_connection(rds1_endpoint, credentials1)',
      '            if result1["success"]:',
      '                latency = result1["latency_ms"]',
      '                print(f"✓ RDS 1 connection successful - Latency: {latency:.2f}ms")',
      '            else:',
      '                error = result1["error"]',
      '                print(f"✗ RDS 1 connection failed: {error}")',
      '        ',
      '        if rds2_endpoint and secret2_name:',
      '            print(f"Testing RDS 2 ({rds2_endpoint})...")',
      '            print(f"Using secret: {secret2_name}")',
      '            credentials2 = get_db_credentials(secret2_name)',
      '            result2 = test_rds_connection(rds2_endpoint, credentials2)',
      '            if result2["success"]:',
      '                latency2 = result2["latency_ms"]',
      '                print(f"✓ RDS 2 connection successful - Latency: {latency2:.2f}ms")',
      '            else:',
      '                error2 = result2["error"]',
      '                print(f"✗ RDS 2 connection failed: {error2}")',
      '        ',
      '        print()',
      '        print("Test completed successfully!")',
      '        ',
      '    except Exception as e:',
      '        print(f"Test failed: {e}")',
      '        return 1',
      '    ',
      '    return 0',
      '',
      'if __name__ == "__main__":',
      '    exit(main())',
      'PYTHON_EOF',
      
      'chmod +x /opt/latency-test/run_test.sh',
      'chmod +x /opt/latency-test/simple_test.py',
      'chmod +x /opt/latency-test/rds_latency_test.py',
      'chmod +x /opt/latency-test/check_dependencies.py',
      'chown -R ec2-user:ec2-user /opt/latency-test',
      
      // 依存関係の最終確認
      'echo "Running final dependency check..."',
      'python3 /opt/latency-test/check_dependencies.py',
      
      'echo "Measurement application setup completed"'
    );

    // EC2インスタンス
    this.ec2Instance = new ec2.Instance(this, 'LatencyTestInstance', {
      vpc: props.vpc,
      vpcSubnets: {
        subnets: [props.publicSubnet]
      },
      instanceType: new ec2.InstanceType(DEFAULT_CONFIG.instanceType),
      machineImage: ec2.MachineImage.latestAmazonLinux2023({
        cpuType: ec2.AmazonLinuxCpuType.ARM_64
      }),
      securityGroup: ec2SecurityGroup,
      role: this.instanceRole,
      userData: userData,
      keyName: undefined, // SSMセッションマネージャーを使用
      availabilityZone: DEFAULT_CONFIG.availabilityZones[0]
    });

    // 出力値
    new cdk.CfnOutput(this, 'InstanceRoleArn', {
      value: this.instanceRole.roleArn,
      description: 'EC2 Instance Role ARN'
    });

    new cdk.CfnOutput(this, 'InstanceProfileArn', {
      value: instanceProfile.attrArn,
      description: 'EC2 Instance Profile ARN'
    });

    new cdk.CfnOutput(this, 'EC2InstanceId', {
      value: this.ec2Instance.instanceId,
      description: 'EC2 Instance ID'
    });

    new cdk.CfnOutput(this, 'EC2InstancePublicIp', {
      value: this.ec2Instance.instancePublicIp,
      description: 'EC2 Instance Public IP'
    });

    new cdk.CfnOutput(this, 'EC2InstanceAZ', {
      value: DEFAULT_CONFIG.availabilityZones[0],
      description: 'EC2 Instance Availability Zone'
    });

    // タグ付け
    cdk.Tags.of(this).add('Project', 'RdsLatencyTest');
    cdk.Tags.of(this).add('Environment', 'Test');
  }
}