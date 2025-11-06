import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import { Construct } from 'constructs';
import { DEFAULT_CONFIG } from '../config/test-config';

export class NetworkStack extends cdk.Stack {
  public readonly vpc: ec2.Vpc;
  public readonly publicSubnet: ec2.Subnet;
  public readonly privateSubnet1: ec2.Subnet;
  public readonly privateSubnet2: ec2.Subnet;
  public readonly ec2SecurityGroup: ec2.SecurityGroup;
  public readonly rdsSecurityGroup: ec2.SecurityGroup;

  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // VPC作成
    this.vpc = new ec2.Vpc(this, 'RdsLatencyTestVpc', {
      ipAddresses: ec2.IpAddresses.cidr(DEFAULT_CONFIG.vpc.cidr),
      maxAzs: 2,
      enableDnsHostnames: true,
      enableDnsSupport: true,
      subnetConfiguration: [
        {
          cidrMask: 24,
          name: 'Public',
          subnetType: ec2.SubnetType.PUBLIC,
        },
        {
          cidrMask: 24,
          name: 'Private1',
          subnetType: ec2.SubnetType.PRIVATE_ISOLATED,
        },
        {
          cidrMask: 24,
          name: 'Private2',
          subnetType: ec2.SubnetType.PRIVATE_ISOLATED,
        }
      ]
    });

    // 特定のAZにサブネットを作成
    this.publicSubnet = new ec2.Subnet(this, 'PublicSubnet', {
      vpc: this.vpc,
      cidrBlock: DEFAULT_CONFIG.vpc.publicSubnetCidr,
      availabilityZone: DEFAULT_CONFIG.availabilityZones[0], // ap-northeast-1c
      mapPublicIpOnLaunch: true
    });

    this.privateSubnet1 = new ec2.Subnet(this, 'PrivateSubnet1', {
      vpc: this.vpc,
      cidrBlock: DEFAULT_CONFIG.vpc.privateSubnet1Cidr,
      availabilityZone: DEFAULT_CONFIG.availabilityZones[0] // ap-northeast-1c
    });

    this.privateSubnet2 = new ec2.Subnet(this, 'PrivateSubnet2', {
      vpc: this.vpc,
      cidrBlock: DEFAULT_CONFIG.vpc.privateSubnet2Cidr,
      availabilityZone: DEFAULT_CONFIG.availabilityZones[1] // ap-northeast-1d
    });

    // インターネットゲートウェイ
    const internetGateway = new ec2.CfnInternetGateway(this, 'InternetGateway');
    
    new ec2.CfnVPCGatewayAttachment(this, 'VpcGatewayAttachment', {
      vpcId: this.vpc.vpcId,
      internetGatewayId: internetGateway.ref
    });

    // パブリックサブネット用ルートテーブル
    const publicRouteTable = new ec2.CfnRouteTable(this, 'PublicRouteTable', {
      vpcId: this.vpc.vpcId,
      tags: [{ key: 'Name', value: 'PublicRouteTable' }]
    });

    new ec2.CfnRoute(this, 'PublicRoute', {
      routeTableId: publicRouteTable.ref,
      destinationCidrBlock: '0.0.0.0/0',
      gatewayId: internetGateway.ref
    });

    new ec2.CfnSubnetRouteTableAssociation(this, 'PublicSubnetRouteTableAssociation', {
      subnetId: this.publicSubnet.subnetId,
      routeTableId: publicRouteTable.ref
    });

    // プライベートサブネット用ルートテーブル（インターネットアクセスなし）
    const privateRouteTable1 = new ec2.CfnRouteTable(this, 'PrivateRouteTable1', {
      vpcId: this.vpc.vpcId,
      tags: [{ key: 'Name', value: 'PrivateRouteTable1' }]
    });

    const privateRouteTable2 = new ec2.CfnRouteTable(this, 'PrivateRouteTable2', {
      vpcId: this.vpc.vpcId,
      tags: [{ key: 'Name', value: 'PrivateRouteTable2' }]
    });

    new ec2.CfnSubnetRouteTableAssociation(this, 'PrivateSubnet1RouteTableAssociation', {
      subnetId: this.privateSubnet1.subnetId,
      routeTableId: privateRouteTable1.ref
    });

    new ec2.CfnSubnetRouteTableAssociation(this, 'PrivateSubnet2RouteTableAssociation', {
      subnetId: this.privateSubnet2.subnetId,
      routeTableId: privateRouteTable2.ref
    });

    // セキュリティグループ
    // EC2用セキュリティグループ
    this.ec2SecurityGroup = new ec2.SecurityGroup(this, 'EC2SecurityGroup', {
      vpc: this.vpc,
      description: 'Security group for EC2 instance running latency tests',
      allowAllOutbound: true
    });

    // SSH接続許可（必要に応じて特定のIPに制限）
    this.ec2SecurityGroup.addIngressRule(
      ec2.Peer.anyIpv4(),
      ec2.Port.tcp(22),
      'Allow SSH access'
    );

    // RDS用セキュリティグループ
    this.rdsSecurityGroup = new ec2.SecurityGroup(this, 'RDSSecurityGroup', {
      vpc: this.vpc,
      description: 'Security group for RDS PostgreSQL instances',
      allowAllOutbound: false
    });

    // EC2からのPostgreSQL接続許可
    this.rdsSecurityGroup.addIngressRule(
      this.ec2SecurityGroup,
      ec2.Port.tcp(5432),
      'Allow PostgreSQL access from EC2'
    );

    // 出力値
    new cdk.CfnOutput(this, 'VpcId', {
      value: this.vpc.vpcId,
      description: 'VPC ID'
    });

    new cdk.CfnOutput(this, 'PublicSubnetId', {
      value: this.publicSubnet.subnetId,
      description: 'Public Subnet ID (ap-northeast-1c)'
    });

    new cdk.CfnOutput(this, 'PrivateSubnet1Id', {
      value: this.privateSubnet1.subnetId,
      description: 'Private Subnet 1 ID (ap-northeast-1c)'
    });

    new cdk.CfnOutput(this, 'PrivateSubnet2Id', {
      value: this.privateSubnet2.subnetId,
      description: 'Private Subnet 2 ID (ap-northeast-1d)'
    });

    new cdk.CfnOutput(this, 'EC2SecurityGroupId', {
      value: this.ec2SecurityGroup.securityGroupId,
      description: 'EC2 Security Group ID'
    });

    new cdk.CfnOutput(this, 'RDSSecurityGroupId', {
      value: this.rdsSecurityGroup.securityGroupId,
      description: 'RDS Security Group ID'
    });

    // タグ付け
    cdk.Tags.of(this).add('Project', 'RdsLatencyTest');
    cdk.Tags.of(this).add('Environment', 'Test');
  }
}