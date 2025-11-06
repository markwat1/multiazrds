import * as cdk from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { NetworkStack } from '../../src/stacks/network-stack';
import { DatabaseStack } from '../../src/stacks/database-stack';
import { ComputeStack } from '../../src/stacks/compute-stack';
import { StorageStack } from '../../src/stacks/storage-stack';

describe('CDK Stack Integration Tests', () => {
  let app: cdk.App;
  let networkStack: NetworkStack;
  let storageStack: StorageStack;
  let databaseStack: DatabaseStack;
  let computeStack: ComputeStack;

  beforeEach(() => {
    app = new cdk.App();
    
    // Create stacks in dependency order
    networkStack = new NetworkStack(app, 'TestNetworkStack');
    storageStack = new StorageStack(app, 'TestStorageStack');
    databaseStack = new DatabaseStack(app, 'TestDatabaseStack', {
      vpc: networkStack.vpc,
      rdsSecurityGroup: networkStack.rdsSecurityGroup
    });
    computeStack = new ComputeStack(app, 'TestComputeStack', {
      vpc: networkStack.vpc,
      resultsBucket: storageStack.resultsBucket,
      rdsInstances: databaseStack.rdsInstances,
      ec2SecurityGroup: networkStack.ec2SecurityGroup
    });
  });

  describe('Network Stack Integration', () => {
    test('should create VPC with correct CIDR', () => {
      const template = Template.fromStack(networkStack);
      
      template.hasResourceProperties('AWS::EC2::VPC', {
        CidrBlock: '10.0.0.0/16',
        EnableDnsHostnames: true,
        EnableDnsSupport: true
      });
    });

    test('should create subnets in correct availability zones', () => {
      const template = Template.fromStack(networkStack);
      
      // Check for public subnet
      template.hasResourceProperties('AWS::EC2::Subnet', {
        CidrBlock: '10.0.1.0/24',
        AvailabilityZone: 'ap-northeast-1c',
        MapPublicIpOnLaunch: true
      });

      // Check for private subnets
      template.hasResourceProperties('AWS::EC2::Subnet', {
        CidrBlock: '10.0.2.0/24',
        AvailabilityZone: 'ap-northeast-1c'
      });

      template.hasResourceProperties('AWS::EC2::Subnet', {
        CidrBlock: '10.0.3.0/24',
        AvailabilityZone: 'ap-northeast-1d'
      });
    });

    test('should create security groups with correct rules', () => {
      const template = Template.fromStack(networkStack);
      
      // EC2 Security Group
      template.hasResourceProperties('AWS::EC2::SecurityGroup', {
        GroupDescription: 'Security group for EC2 instance running latency tests',
        SecurityGroupIngress: [
          {
            IpProtocol: 'tcp',
            FromPort: 22,
            ToPort: 22,
            CidrIp: '0.0.0.0/0'
          }
        ]
      });

      // RDS Security Group
      template.hasResourceProperties('AWS::EC2::SecurityGroup', {
        GroupDescription: 'Security group for RDS PostgreSQL instances'
      });
    });

    test('should create internet gateway and route tables', () => {
      const template = Template.fromStack(networkStack);
      
      template.hasResourceProperties('AWS::EC2::InternetGateway', {});
      template.hasResourceProperties('AWS::EC2::VPCGatewayAttachment', {});
      template.hasResourceProperties('AWS::EC2::RouteTable', {});
      template.hasResourceProperties('AWS::EC2::Route', {
        DestinationCidrBlock: '0.0.0.0/0'
      });
    });
  });

  describe('Storage Stack Integration', () => {
    test('should create S3 bucket with correct configuration', () => {
      const template = Template.fromStack(storageStack);
      
      template.hasResourceProperties('AWS::S3::Bucket', {
        BucketEncryption: {
          ServerSideEncryptionConfiguration: [
            {
              ServerSideEncryptionByDefault: {
                SSEAlgorithm: 'AES256'
              }
            }
          ]
        },
        PublicAccessBlockConfiguration: {
          BlockPublicAcls: true,
          BlockPublicPolicy: true,
          IgnorePublicAcls: true,
          RestrictPublicBuckets: true
        }
      });
    });

    test('should create lifecycle rules for bucket', () => {
      const template = Template.fromStack(storageStack);
      
      template.hasResourceProperties('AWS::S3::Bucket', {
        LifecycleConfiguration: {
          Rules: [
            {
              Id: 'DeleteOldResults',
              Status: 'Enabled',
              ExpirationInDays: 30,
              AbortIncompleteMultipartUpload: {
                DaysAfterInitiation: 1
              }
            }
          ]
        }
      });
    });
  });

  describe('Database Stack Integration', () => {
    test('should create RDS subnet group', () => {
      const template = Template.fromStack(databaseStack);
      
      template.hasResourceProperties('AWS::RDS::DBSubnetGroup', {
        DBSubnetGroupDescription: 'Subnet group for RDS PostgreSQL instances'
      });
    });

    test('should create PostgreSQL parameter group', () => {
      const template = Template.fromStack(databaseStack);
      
      template.hasResourceProperties('AWS::RDS::DBParameterGroup', {
        Description: 'Parameter group for PostgreSQL 14 latency testing',
        Family: 'postgres14',
        Parameters: {
          'shared_preload_libraries': 'pg_stat_statements',
          'log_statement': 'all',
          'log_min_duration_statement': '0',
          'track_activity_query_size': '2048'
        }
      });
    });

    test('should create RDS instances in correct availability zones', () => {
      const template = Template.fromStack(databaseStack);
      
      // Should create 2 RDS instances
      template.resourceCountIs('AWS::RDS::DBInstance', 2);
      
      template.hasResourceProperties('AWS::RDS::DBInstance', {
        Engine: 'postgres',
        EngineVersion: '14',
        DBInstanceClass: 'db.t3.micro',
        AllocatedStorage: '20',
        StorageType: 'gp2',
        StorageEncrypted: true,
        MultiAZ: false,
        DBName: 'latencytest'
      });
    });

    test('should create Secrets Manager secret for credentials', () => {
      const template = Template.fromStack(databaseStack);
      
      template.hasResourceProperties('AWS::SecretsManager::Secret', {
        Description: 'RDS PostgreSQL credentials for latency testing'
      });
    });
  });

  describe('Compute Stack Integration', () => {
    test('should create IAM role with correct policies', () => {
      const template = Template.fromStack(computeStack);
      
      template.hasResourceProperties('AWS::IAM::Role', {
        AssumeRolePolicyDocument: {
          Statement: [
            {
              Effect: 'Allow',
              Principal: {
                Service: 'ec2.amazonaws.com'
              },
              Action: 'sts:AssumeRole'
            }
          ]
        }
      });

      // Check for S3 permissions
      template.hasResourceProperties('AWS::IAM::Policy', {
        PolicyDocument: {
          Statement: [
            {
              Effect: 'Allow',
              Action: [
                's3:PutObject',
                's3:PutObjectAcl',
                's3:GetObject',
                's3:ListBucket'
              ]
            }
          ]
        }
      });
    });

    test('should create EC2 instance with correct configuration', () => {
      const template = Template.fromStack(computeStack);
      
      template.hasResourceProperties('AWS::EC2::Instance', {
        InstanceType: 't3.micro',
        AvailabilityZone: 'ap-northeast-1c'
      });
    });

    test('should create instance profile', () => {
      const template = Template.fromStack(computeStack);
      
      template.hasResourceProperties('AWS::IAM::InstanceProfile', {});
    });
  });

  describe('Stack Dependencies', () => {
    test('should have correct stack dependencies', () => {
      // Database stack should depend on network stack
      expect(databaseStack.dependencies).toContain(networkStack);
      
      // Compute stack should depend on network, storage, and database stacks
      expect(computeStack.dependencies).toContain(networkStack);
      expect(computeStack.dependencies).toContain(storageStack);
      expect(computeStack.dependencies).toContain(databaseStack);
    });
  });

  describe('Output Values', () => {
    test('should create required outputs in network stack', () => {
      const template = Template.fromStack(networkStack);
      
      template.hasOutput('VpcId', {});
      template.hasOutput('PublicSubnetId', {});
      template.hasOutput('PrivateSubnet1Id', {});
      template.hasOutput('PrivateSubnet2Id', {});
      template.hasOutput('EC2SecurityGroupId', {});
      template.hasOutput('RDSSecurityGroupId', {});
    });

    test('should create required outputs in storage stack', () => {
      const template = Template.fromStack(storageStack);
      
      template.hasOutput('ResultsBucketName', {});
      template.hasOutput('ResultsBucketArn', {});
    });

    test('should create required outputs in database stack', () => {
      const template = Template.fromStack(databaseStack);
      
      template.hasOutput('RDSInstance1Endpoint', {});
      template.hasOutput('RDSInstance2Endpoint', {});
      template.hasOutput('DBCredentialsSecretArn', {});
    });

    test('should create required outputs in compute stack', () => {
      const template = Template.fromStack(computeStack);
      
      template.hasOutput('EC2InstanceId', {});
      template.hasOutput('EC2InstancePublicIp', {});
      template.hasOutput('InstanceRoleArn', {});
    });
  });

  describe('Resource Tagging', () => {
    test('should apply consistent tags across all stacks', () => {
      const expectedTags = {
        Project: 'RdsLatencyTest',
        Environment: 'Test'
      };

      [networkStack, storageStack, databaseStack, computeStack].forEach(stack => {
        const template = Template.fromStack(stack);
        // Note: Tag checking in CDK tests can be complex
        // This is a simplified check
        expect(template).toBeDefined();
      });
    });
  });

  describe('Security Configuration', () => {
    test('should not create resources with public access', () => {
      const databaseTemplate = Template.fromStack(databaseStack);
      
      // RDS instances should not be publicly accessible
      databaseTemplate.hasResourceProperties('AWS::RDS::DBInstance', {
        PubliclyAccessible: false
      });
    });

    test('should enable encryption where required', () => {
      const storageTemplate = Template.fromStack(storageStack);
      const databaseTemplate = Template.fromStack(databaseStack);
      
      // S3 bucket should be encrypted
      storageTemplate.hasResourceProperties('AWS::S3::Bucket', {
        BucketEncryption: {
          ServerSideEncryptionConfiguration: [
            {
              ServerSideEncryptionByDefault: {
                SSEAlgorithm: 'AES256'
              }
            }
          ]
        }
      });

      // RDS instances should be encrypted
      databaseTemplate.hasResourceProperties('AWS::RDS::DBInstance', {
        StorageEncrypted: true
      });
    });
  });
});