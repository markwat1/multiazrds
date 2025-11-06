import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as s3 from 'aws-cdk-lib/aws-s3';
import { Construct } from 'constructs';
import { DEFAULT_CONFIG } from '../config/test-config';
import { RDSInstanceInfo } from './database-stack';

export interface ComputeStackProps extends cdk.StackProps {
  vpc: ec2.Vpc;
  resultsBucket: s3.Bucket;
  rdsInstances: RDSInstanceInfo[];
  ec2SecurityGroup: ec2.SecurityGroup;
}

export class ComputeStack extends cdk.Stack {
  public readonly ec2Instance: ec2.Instance;
  public readonly instanceRole: iam.Role;

  constructor(scope: Construct, id: string, props: ComputeStackProps) {
    super(scope, id, props);

    // EC2インスタンス用IAMロール
    this.instanceRole = new iam.Role(this, 'EC2InstanceRole', {
      assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
      description: 'IAM role for EC2 instance running latency tests'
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

    // Systems Manager権限（セッションマネージャー用）
    const ssmPolicy = new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: [
        'ssm:UpdateInstanceInformation',
        'ssmmessages:CreateControlChannel',
        'ssmmessages:CreateDataChannel',
        'ssmmessages:OpenControlChannel',
        'ssmmessages:OpenDataChannel'
      ],
      resources: ['*']
    });

    // ポリシーをロールに追加
    this.instanceRole.addToPolicy(s3Policy);
    this.instanceRole.addToPolicy(secretsManagerPolicy);
    this.instanceRole.addToPolicy(cloudWatchLogsPolicy);
    this.instanceRole.addToPolicy(ssmPolicy);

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
      'yum install -y python3 python3-pip postgresql15 awscli',
      
      // Python依存関係のインストール
      'pip3 install boto3 psycopg2-binary',
      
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
      'python3 test_orchestrator.py',
      'SCRIPT_EOF',
      
      'chmod +x /opt/latency-test/run_test.sh',
      'chown -R ec2-user:ec2-user /opt/latency-test',
      
      'echo "Measurement application setup completed"'
    );

    // EC2インスタンス
    this.ec2Instance = new ec2.Instance(this, 'LatencyTestInstance', {
      vpc: props.vpc,
      vpcSubnets: {
        subnets: [
          props.vpc.publicSubnets.find(subnet => 
            subnet.availabilityZone === DEFAULT_CONFIG.availabilityZones[0]
          )!
        ]
      },
      instanceType: new ec2.InstanceType(DEFAULT_CONFIG.instanceType),
      machineImage: ec2.MachineImage.latestAmazonLinux2023(),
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