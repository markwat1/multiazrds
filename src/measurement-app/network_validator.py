#!/usr/bin/env python3
"""
Network connectivity validation module for RDS latency test system.
Validates internet access, S3 connectivity, and SSM endpoint access.
"""

import requests
import boto3
import logging
from typing import Dict, Any, Optional
from botocore.exceptions import ClientError, NoCredentialsError


class NetworkConnectivityValidator:
    """Validates network connectivity for the RDS latency test system."""
    
    def __init__(self, timeout: int = 10):
        """
        Initialize the network validator.
        
        Args:
            timeout: Timeout in seconds for network requests
        """
        self.timeout = timeout
        self.logger = logging.getLogger(__name__)
        
    def verify_internet_access(self) -> Dict[str, Any]:
        """
        Verify internet connectivity by accessing a public endpoint.
        
        Returns:
            Dict containing validation result and details
        """
        try:
            response = requests.get('https://aws.amazon.com', timeout=self.timeout)
            success = response.status_code == 200
            
            result = {
                'success': success,
                'status_code': response.status_code,
                'response_time_ms': response.elapsed.total_seconds() * 1000,
                'error': None
            }
            
            if success:
                self.logger.info("Internet connectivity verified successfully")
            else:
                self.logger.warning(f"Internet connectivity check failed with status {response.status_code}")
                
            return result
            
        except requests.exceptions.Timeout:
            error_msg = f"Internet connectivity check timed out after {self.timeout} seconds"
            self.logger.error(error_msg)
            return {
                'success': False,
                'status_code': None,
                'response_time_ms': None,
                'error': error_msg
            }
            
        except requests.exceptions.RequestException as e:
            error_msg = f"Internet connectivity check failed: {str(e)}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'status_code': None,
                'response_time_ms': None,
                'error': error_msg
            }
    
    def verify_s3_access(self, region: str = 'ap-northeast-1') -> Dict[str, Any]:
        """
        Verify S3 service connectivity.
        
        Args:
            region: AWS region for S3 client
            
        Returns:
            Dict containing validation result and details
        """
        try:
            s3_client = boto3.client('s3', region_name=region)
            
            # Try to list buckets to verify S3 connectivity
            response = s3_client.list_buckets()
            
            result = {
                'success': True,
                'bucket_count': len(response.get('Buckets', [])),
                'region': region,
                'error': None
            }
            
            self.logger.info(f"S3 connectivity verified successfully in region {region}")
            return result
            
        except NoCredentialsError:
            error_msg = "S3 access failed: No AWS credentials found"
            self.logger.error(error_msg)
            return {
                'success': False,
                'bucket_count': None,
                'region': region,
                'error': error_msg
            }
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_msg = f"S3 access failed: {error_code} - {e.response['Error']['Message']}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'bucket_count': None,
                'region': region,
                'error': error_msg
            }
            
        except Exception as e:
            error_msg = f"S3 access failed: {str(e)}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'bucket_count': None,
                'region': region,
                'error': error_msg
            }
    
    def verify_ssm_endpoint_access(self, region: str = 'ap-northeast-1') -> Dict[str, Any]:
        """
        Verify SSM service endpoint connectivity.
        
        Args:
            region: AWS region for SSM client
            
        Returns:
            Dict containing validation result and details
        """
        try:
            ssm_client = boto3.client('ssm', region_name=region)
            
            # Try to describe instance information to verify SSM connectivity
            response = ssm_client.describe_instance_information(MaxResults=5)
            
            result = {
                'success': True,
                'instance_count': len(response.get('InstanceInformationList', [])),
                'region': region,
                'error': None
            }
            
            self.logger.info(f"SSM endpoint connectivity verified successfully in region {region}")
            return result
            
        except NoCredentialsError:
            error_msg = "SSM access failed: No AWS credentials found"
            self.logger.error(error_msg)
            return {
                'success': False,
                'instance_count': None,
                'region': region,
                'error': error_msg
            }
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_msg = f"SSM access failed: {error_code} - {e.response['Error']['Message']}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'instance_count': None,
                'region': region,
                'error': error_msg
            }
            
        except Exception as e:
            error_msg = f"SSM access failed: {str(e)}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'instance_count': None,
                'region': region,
                'error': error_msg
            }
    
    def validate_route_table_configuration(self, vpc_id: str, region: str = 'ap-northeast-1') -> Dict[str, Any]:
        """
        Validate route table configuration for the VPC.
        
        Args:
            vpc_id: VPC ID to validate
            region: AWS region
            
        Returns:
            Dict containing validation result and details
        """
        try:
            ec2_client = boto3.client('ec2', region_name=region)
            
            # Get route tables for the VPC
            response = ec2_client.describe_route_tables(
                Filters=[
                    {'Name': 'vpc-id', 'Values': [vpc_id]}
                ]
            )
            
            route_tables = response.get('RouteTables', [])
            public_route_found = False
            
            for route_table in route_tables:
                routes = route_table.get('Routes', [])
                for route in routes:
                    # Check for default route to internet gateway
                    if (route.get('DestinationCidrBlock') == '0.0.0.0/0' and 
                        route.get('GatewayId', '').startswith('igw-')):
                        public_route_found = True
                        break
                        
                if public_route_found:
                    break
            
            result = {
                'success': public_route_found,
                'vpc_id': vpc_id,
                'route_table_count': len(route_tables),
                'public_route_found': public_route_found,
                'region': region,
                'error': None
            }
            
            if public_route_found:
                self.logger.info(f"Route table configuration validated successfully for VPC {vpc_id}")
            else:
                self.logger.warning(f"No public route to internet gateway found for VPC {vpc_id}")
                
            return result
            
        except NoCredentialsError:
            error_msg = "Route table validation failed: No AWS credentials found"
            self.logger.error(error_msg)
            return {
                'success': False,
                'vpc_id': vpc_id,
                'route_table_count': None,
                'public_route_found': False,
                'region': region,
                'error': error_msg
            }
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_msg = f"Route table validation failed: {error_code} - {e.response['Error']['Message']}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'vpc_id': vpc_id,
                'route_table_count': None,
                'public_route_found': False,
                'region': region,
                'error': error_msg
            }
            
        except Exception as e:
            error_msg = f"Route table validation failed: {str(e)}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'vpc_id': vpc_id,
                'route_table_count': None,
                'public_route_found': False,
                'region': region,
                'error': error_msg
            }
    
    def run_comprehensive_validation(self, vpc_id: Optional[str] = None, 
                                   region: str = 'ap-northeast-1') -> Dict[str, Any]:
        """
        Run comprehensive network connectivity validation.
        
        Args:
            vpc_id: VPC ID to validate (optional)
            region: AWS region
            
        Returns:
            Dict containing all validation results
        """
        self.logger.info("Starting comprehensive network connectivity validation")
        
        results = {
            'internet_access': self.verify_internet_access(),
            's3_access': self.verify_s3_access(region),
            'ssm_access': self.verify_ssm_endpoint_access(region)
        }
        
        if vpc_id:
            results['route_table_validation'] = self.validate_route_table_configuration(vpc_id, region)
        
        # Calculate overall success
        all_checks = [results['internet_access']['success'], 
                     results['s3_access']['success'], 
                     results['ssm_access']['success']]
        
        if vpc_id:
            all_checks.append(results['route_table_validation']['success'])
        
        results['overall_success'] = all(all_checks)
        results['validation_timestamp'] = boto3.Session().region_name
        
        if results['overall_success']:
            self.logger.info("All network connectivity validations passed")
        else:
            self.logger.error("One or more network connectivity validations failed")
        
        return results


def main():
    """Main function for standalone execution."""
    import sys
    import json
    
    # Set up logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    validator = NetworkConnectivityValidator()
    
    # Get VPC ID from command line if provided
    vpc_id = sys.argv[1] if len(sys.argv) > 1 else None
    
    # Run validation
    results = validator.run_comprehensive_validation(vpc_id=vpc_id)
    
    # Print results
    print(json.dumps(results, indent=2, default=str))
    
    # Exit with appropriate code
    sys.exit(0 if results['overall_success'] else 1)


if __name__ == '__main__':
    main()