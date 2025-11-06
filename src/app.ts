#!/usr/bin/env node
import 'source-map-support/register';
import * as cdk from 'aws-cdk-lib';
import { NetworkStack } from './stacks/network-stack';
import { DatabaseStack } from './stacks/database-stack';
import { ComputeStack } from './stacks/compute-stack';
import { StorageStack } from './stacks/storage-stack';

const app = new cdk.App();

const env = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region: 'ap-northeast-1'
};

// Network Stack
const networkStack = new NetworkStack(app, 'RdsLatencyTestNetworkStack', {
  env,
  description: 'Network infrastructure for RDS latency testing'
});

// Storage Stack
const storageStack = new StorageStack(app, 'RdsLatencyTestStorageStack', {
  env,
  description: 'S3 storage for test results'
});

// Database Stack
const databaseStack = new DatabaseStack(app, 'RdsLatencyTestDatabaseStack', {
  env,
  vpc: networkStack.vpc,
  rdsSecurityGroup: networkStack.rdsSecurityGroup,
  privateSubnet1: networkStack.privateSubnet1,
  privateSubnet2: networkStack.privateSubnet2,
  description: 'RDS instances for latency testing'
});

// Compute Stack
const computeStack = new ComputeStack(app, 'RdsLatencyTestComputeStack', {
  env,
  vpc: networkStack.vpc,
  resultsBucket: storageStack.resultsBucket,
  rdsInstances: databaseStack.rdsInstances,
  ec2SecurityGroup: networkStack.ec2SecurityGroup,
  publicSubnet: networkStack.publicSubnet,
  description: 'EC2 instance for running latency tests'
});

// Add dependencies
databaseStack.addDependency(networkStack);
computeStack.addDependency(networkStack);
computeStack.addDependency(storageStack);
computeStack.addDependency(databaseStack);