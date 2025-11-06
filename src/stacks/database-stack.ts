import * as cdk from 'aws-cdk-lib';
import * as rds from 'aws-cdk-lib/aws-rds';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { DEFAULT_CONFIG } from '../config/test-config';

export interface DatabaseStackProps extends cdk.StackProps {
  vpc: ec2.Vpc;
  rdsSecurityGroup: ec2.SecurityGroup;
}

export interface RDSInstanceInfo {
  instance: rds.DatabaseInstance;
  endpoint: string;
  availabilityZone: string;
}

export class DatabaseStack extends cdk.Stack {
  public readonly rdsInstances: RDSInstanceInfo[];
  public readonly dbCredentials: secretsmanager.Secret;

  constructor(scope: Construct, id: string, props: DatabaseStackProps) {
    super(scope, id, props);

    // データベース認証情報をSecrets Managerで管理
    this.dbCredentials = new secretsmanager.Secret(this, 'DBCredentials', {
      description: 'RDS PostgreSQL credentials for latency testing',
      generateSecretString: {
        secretStringTemplate: JSON.stringify({ username: 'testuser' }),
        generateStringKey: 'password',
        excludeCharacters: '"@/\\'
      }
    });

    // DBサブネットグループ作成
    const dbSubnetGroup = new rds.SubnetGroup(this, 'DBSubnetGroup', {
      vpc: props.vpc,
      description: 'Subnet group for RDS PostgreSQL instances',
      vpcSubnets: {
        subnets: [
          ec2.Subnet.fromSubnetId(this, 'PrivateSubnet1Ref', 
            props.vpc.privateSubnets.find(subnet => 
              subnet.availabilityZone === DEFAULT_CONFIG.availabilityZones[0]
            )?.subnetId || ''
          ),
          ec2.Subnet.fromSubnetId(this, 'PrivateSubnet2Ref', 
            props.vpc.privateSubnets.find(subnet => 
              subnet.availabilityZone === DEFAULT_CONFIG.availabilityZones[1]
            )?.subnetId || ''
          )
        ]
      }
    });

    // PostgreSQL用パラメータグループ
    const parameterGroup = new rds.ParameterGroup(this, 'PostgreSQLParameterGroup', {
      engine: rds.DatabaseInstanceEngine.postgres({
        version: rds.PostgresEngineVersion.VER_14
      }),
      description: 'Parameter group for PostgreSQL 14 latency testing',
      parameters: {
        'shared_preload_libraries': 'pg_stat_statements',
        'log_statement': 'all',
        'log_min_duration_statement': '0',
        'track_activity_query_size': '2048'
      }
    });

    // RDSセキュリティグループ（プロパティから取得）
    const rdsSecurityGroup = props.rdsSecurityGroup;

    this.rdsInstances = [];

    // RDSインスタンス1 (ap-northeast-1c)
    const rdsInstance1 = new rds.DatabaseInstance(this, 'RDSInstance1', {
      engine: rds.DatabaseInstanceEngine.postgres({
        version: rds.PostgresEngineVersion.VER_14
      }),
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T3, ec2.InstanceSize.MICRO),
      vpc: props.vpc,
      vpcSubnets: {
        subnets: [
          ec2.Subnet.fromSubnetId(this, 'RDS1Subnet', 
            props.vpc.privateSubnets.find(subnet => 
              subnet.availabilityZone === DEFAULT_CONFIG.availabilityZones[0]
            )?.subnetId || ''
          )
        ]
      },
      securityGroups: [rdsSecurityGroup],
      subnetGroup: dbSubnetGroup,
      parameterGroup: parameterGroup,
      credentials: rds.Credentials.fromSecret(this.dbCredentials),
      databaseName: 'latencytest',
      allocatedStorage: 20,
      storageType: rds.StorageType.GP2,
      deleteAutomatedBackups: true,
      backupRetention: cdk.Duration.days(0),
      deletionProtection: false,
      storageEncrypted: true,
      multiAz: false,
      availabilityZone: DEFAULT_CONFIG.availabilityZones[0]
    });

    // RDSインスタンス2 (ap-northeast-1d)
    const rdsInstance2 = new rds.DatabaseInstance(this, 'RDSInstance2', {
      engine: rds.DatabaseInstanceEngine.postgres({
        version: rds.PostgresEngineVersion.VER_14
      }),
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T3, ec2.InstanceSize.MICRO),
      vpc: props.vpc,
      vpcSubnets: {
        subnets: [
          ec2.Subnet.fromSubnetId(this, 'RDS2Subnet', 
            props.vpc.privateSubnets.find(subnet => 
              subnet.availabilityZone === DEFAULT_CONFIG.availabilityZones[1]
            )?.subnetId || ''
          )
        ]
      },
      securityGroups: [rdsSecurityGroup],
      subnetGroup: dbSubnetGroup,
      parameterGroup: parameterGroup,
      credentials: rds.Credentials.fromSecret(this.dbCredentials),
      databaseName: 'latencytest',
      allocatedStorage: 20,
      storageType: rds.StorageType.GP2,
      deleteAutomatedBackups: true,
      backupRetention: cdk.Duration.days(0),
      deletionProtection: false,
      storageEncrypted: true,
      multiAz: false,
      availabilityZone: DEFAULT_CONFIG.availabilityZones[1]
    });

    // RDSインスタンス情報を配列に格納
    this.rdsInstances.push({
      instance: rdsInstance1,
      endpoint: rdsInstance1.instanceEndpoint.hostname,
      availabilityZone: DEFAULT_CONFIG.availabilityZones[0]
    });

    this.rdsInstances.push({
      instance: rdsInstance2,
      endpoint: rdsInstance2.instanceEndpoint.hostname,
      availabilityZone: DEFAULT_CONFIG.availabilityZones[1]
    });

    // 出力値
    new cdk.CfnOutput(this, 'DBSubnetGroupName', {
      value: dbSubnetGroup.subnetGroupName,
      description: 'DB Subnet Group Name'
    });

    new cdk.CfnOutput(this, 'ParameterGroupName', {
      value: parameterGroup.parameterGroupName,
      description: 'PostgreSQL Parameter Group Name'
    });

    new cdk.CfnOutput(this, 'DBCredentialsSecretArn', {
      value: this.dbCredentials.secretArn,
      description: 'Database credentials secret ARN'
    });

    new cdk.CfnOutput(this, 'RDSInstance1Endpoint', {
      value: rdsInstance1.instanceEndpoint.hostname,
      description: 'RDS Instance 1 Endpoint (ap-northeast-1c)'
    });

    new cdk.CfnOutput(this, 'RDSInstance2Endpoint', {
      value: rdsInstance2.instanceEndpoint.hostname,
      description: 'RDS Instance 2 Endpoint (ap-northeast-1d)'
    });

    new cdk.CfnOutput(this, 'RDSInstance1AZ', {
      value: DEFAULT_CONFIG.availabilityZones[0],
      description: 'RDS Instance 1 Availability Zone'
    });

    new cdk.CfnOutput(this, 'RDSInstance2AZ', {
      value: DEFAULT_CONFIG.availabilityZones[1],
      description: 'RDS Instance 2 Availability Zone'
    });

    // タグ付け
    cdk.Tags.of(this).add('Project', 'RdsLatencyTest');
    cdk.Tags.of(this).add('Environment', 'Test');
  }
}