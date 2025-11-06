import * as cdk from 'aws-cdk-lib';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as iam from 'aws-cdk-lib/aws-iam';
import { Construct } from 'constructs';

export class StorageStack extends cdk.Stack {
  public readonly resultsBucket: s3.Bucket;

  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // 測定結果保存用S3バケット
    this.resultsBucket = new s3.Bucket(this, 'LatencyTestResultsBucket', {
      bucketName: `rds-latency-test-results-${this.account}-${this.region}`,
      versioned: false,
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
      lifecycleRules: [
        {
          id: 'DeleteOldResults',
          enabled: true,
          expiration: cdk.Duration.days(30),
          abortIncompleteMultipartUploadAfter: cdk.Duration.days(1)
        }
      ]
    });

    // バケットポリシー（EC2からの書き込み許可）
    const bucketPolicy = new iam.PolicyDocument({
      statements: [
        new iam.PolicyStatement({
          sid: 'AllowEC2Access',
          effect: iam.Effect.ALLOW,
          principals: [new iam.ServicePrincipal('ec2.amazonaws.com')],
          actions: [
            's3:PutObject',
            's3:PutObjectAcl',
            's3:GetObject',
            's3:ListBucket'
          ],
          resources: [
            this.resultsBucket.bucketArn,
            `${this.resultsBucket.bucketArn}/*`
          ],
          conditions: {
            StringEquals: {
              'aws:SourceAccount': this.account
            }
          }
        })
      ]
    });

    // バケット通知設定（オプション：結果アップロード時の通知）
    // 必要に応じてSNSやLambdaトリガーを追加可能

    // 出力値
    new cdk.CfnOutput(this, 'ResultsBucketName', {
      value: this.resultsBucket.bucketName,
      description: 'S3 bucket name for storing test results',
      exportName: `${this.stackName}:ResultsBucketName`
    });

    new cdk.CfnOutput(this, 'ResultsBucketArn', {
      value: this.resultsBucket.bucketArn,
      description: 'S3 bucket ARN for storing test results'
    });

    new cdk.CfnOutput(this, 'ResultsBucketDomainName', {
      value: this.resultsBucket.bucketDomainName,
      description: 'S3 bucket domain name'
    });

    // タグ付け
    cdk.Tags.of(this).add('Project', 'RdsLatencyTest');
    cdk.Tags.of(this).add('Environment', 'Test');
    cdk.Tags.of(this).add('Purpose', 'ResultsStorage');
  }
}