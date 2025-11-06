export interface TestConfiguration {
  region: string;
  availabilityZones: string[];
  instanceType: string;
  dbInstanceClass: string;
  measurementCycles: number;
  measurementsPerCycle: number;
  testQuery: string;
  vpc: {
    cidr: string;
    publicSubnetCidr: string;
    privateSubnet1Cidr: string;
    privateSubnet2Cidr: string;
  };
}

export const DEFAULT_CONFIG: TestConfiguration = {
  region: 'ap-northeast-1',
  availabilityZones: ['ap-northeast-1c', 'ap-northeast-1d'],
  instanceType: 't4g.micro',
  dbInstanceClass: 'db.t3.micro',
  measurementCycles: 100,
  measurementsPerCycle: 10,
  testQuery: 'SELECT 1;',
  vpc: {
    cidr: '10.0.0.0/16',
    publicSubnetCidr: '10.0.1.0/24',
    privateSubnet1Cidr: '10.0.2.0/24',
    privateSubnet2Cidr: '10.0.3.0/24'
  }
};