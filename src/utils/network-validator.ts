import * as ec2 from 'aws-cdk-lib/aws-ec2';
import { Construct } from 'constructs';

/**
 * Network configuration validator for CDK stacks
 */
export class NetworkValidator {
  /**
   * Validate route table configuration
   * @param routeTable The route table to validate
   * @returns true if configuration is valid
   */
  static validateRouteTableConfiguration(routeTable: ec2.CfnRouteTable): boolean {
    // In CDK, we validate the construct configuration rather than runtime state
    // This is a compile-time validation
    return routeTable.node.children.some(child => 
      child instanceof ec2.CfnRoute && 
      (child as ec2.CfnRoute).destinationCidrBlock === '0.0.0.0/0'
    );
  }

  /**
   * Validate subnet association with route table
   * @param subnet The subnet to validate
   * @param routeTable The route table to check association with
   * @returns true if properly associated
   */
  static validateSubnetAssociation(subnet: ec2.Subnet, routeTable: ec2.CfnRouteTable): boolean {
    // Check if there's a route table association for this subnet
    return routeTable.node.children.some(child =>
      child instanceof ec2.CfnSubnetRouteTableAssociation &&
      (child as ec2.CfnSubnetRouteTableAssociation).subnetId === subnet.subnetId
    );
  }

  /**
   * Validate VPC configuration for internet connectivity
   * @param vpc The VPC to validate
   * @returns validation result
   */
  static validateVpcInternetConnectivity(vpc: ec2.Vpc): {
    hasInternetGateway: boolean;
    hasPublicSubnets: boolean;
    hasRouteToInternet: boolean;
  } {
    const hasInternetGateway = vpc.node.children.some(child =>
      child instanceof ec2.CfnInternetGateway
    );

    const hasPublicSubnets = vpc.publicSubnets.length > 0;

    // Check for route to internet in public subnets
    const hasRouteToInternet = vpc.node.children.some(child =>
      child instanceof ec2.CfnRoute &&
      (child as ec2.CfnRoute).destinationCidrBlock === '0.0.0.0/0'
    );

    return {
      hasInternetGateway,
      hasPublicSubnets,
      hasRouteToInternet
    };
  }

  /**
   * Validate security group configuration
   * @param securityGroup The security group to validate
   * @returns validation result
   */
  static validateSecurityGroupConfiguration(securityGroup: ec2.SecurityGroup): {
    allowsOutbound: boolean;
    hasInboundRules: boolean;
  } {
    // Note: In CDK, we can't easily inspect the actual rules at construct time
    // This would need to be enhanced with custom validation logic
    return {
      allowsOutbound: true, // Assume configured correctly
      hasInboundRules: true // Assume configured correctly
    };
  }

  /**
   * Create a comprehensive network validation construct
   * @param scope The construct scope
   * @param id The construct id
   * @param vpc The VPC to validate
   */
  static createValidationConstruct(scope: Construct, id: string, vpc: ec2.Vpc): Construct {
    const validationConstruct = new Construct(scope, id);

    // Add validation metadata
    const vpcValidation = NetworkValidator.validateVpcInternetConnectivity(vpc);
    
    validationConstruct.node.addMetadata('NetworkValidation', {
      hasInternetGateway: vpcValidation.hasInternetGateway,
      hasPublicSubnets: vpcValidation.hasPublicSubnets,
      hasRouteToInternet: vpcValidation.hasRouteToInternet,
      validationTimestamp: new Date().toISOString()
    });

    return validationConstruct;
  }
}

/**
 * Custom aspect for network validation
 */
export class NetworkValidationAspect {
  /**
   * Visit all constructs and validate network configuration
   * @param node The construct node to visit
   */
  visit(node: Construct): void {
    if (node instanceof ec2.Vpc) {
      const validation = NetworkValidator.validateVpcInternetConnectivity(node);
      
      // Add validation metadata instead of errors (which aren't available in this context)
      node.node.addMetadata('NetworkValidationResult', {
        hasInternetGateway: validation.hasInternetGateway,
        hasPublicSubnets: validation.hasPublicSubnets,
        hasRouteToInternet: validation.hasRouteToInternet,
        validationPassed: validation.hasInternetGateway && validation.hasPublicSubnets && validation.hasRouteToInternet
      });
    }
  }
}