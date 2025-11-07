#!/usr/bin/env python3
"""
Network validation script for RDS latency test system.
This script can be run on the EC2 instance to validate network connectivity.
"""

import sys
import os
import json
import logging
from pathlib import Path

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent / 'src' / 'measurement-app'))

from network_validator import NetworkConnectivityValidator


def setup_logging():
    """Set up logging configuration."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler('/tmp/network-validation.log')
        ]
    )


def get_vpc_id_from_metadata():
    """Get VPC ID from EC2 instance metadata."""
    try:
        import requests
        
        # Get instance metadata
        token_response = requests.put(
            'http://169.254.169.254/latest/api/token',
            headers={'X-aws-ec2-metadata-token-ttl-seconds': '21600'},
            timeout=5
        )
        
        if token_response.status_code == 200:
            token = token_response.text
            
            # Get VPC ID using the token
            vpc_response = requests.get(
                'http://169.254.169.254/latest/meta-data/network/interfaces/macs/',
                headers={'X-aws-ec2-metadata-token': token},
                timeout=5
            )
            
            if vpc_response.status_code == 200:
                mac = vpc_response.text.strip().split('\n')[0]
                
                vpc_id_response = requests.get(
                    f'http://169.254.169.254/latest/meta-data/network/interfaces/macs/{mac}/vpc-id',
                    headers={'X-aws-ec2-metadata-token': token},
                    timeout=5
                )
                
                if vpc_id_response.status_code == 200:
                    return vpc_id_response.text.strip()
                    
    except Exception as e:
        logging.warning(f"Could not retrieve VPC ID from metadata: {e}")
        
    return None


def main():
    """Main validation function."""
    setup_logging()
    logger = logging.getLogger(__name__)
    
    logger.info("Starting network connectivity validation")
    
    # Initialize validator
    validator = NetworkConnectivityValidator(timeout=15)
    
    # Get VPC ID from instance metadata if running on EC2
    vpc_id = get_vpc_id_from_metadata()
    if vpc_id:
        logger.info(f"Detected VPC ID: {vpc_id}")
    else:
        logger.info("VPC ID not detected, skipping route table validation")
    
    # Run comprehensive validation
    results = validator.run_comprehensive_validation(vpc_id=vpc_id)
    
    # Print results in a formatted way
    print("\n" + "="*60)
    print("NETWORK CONNECTIVITY VALIDATION RESULTS")
    print("="*60)
    
    print(f"\n🌐 Internet Access: {'✅ PASS' if results['internet_access']['success'] else '❌ FAIL'}")
    if results['internet_access']['error']:
        print(f"   Error: {results['internet_access']['error']}")
    else:
        print(f"   Response time: {results['internet_access']['response_time_ms']:.2f}ms")
    
    print(f"\n📦 S3 Access: {'✅ PASS' if results['s3_access']['success'] else '❌ FAIL'}")
    if results['s3_access']['error']:
        print(f"   Error: {results['s3_access']['error']}")
    else:
        print(f"   Accessible buckets: {results['s3_access']['bucket_count']}")
    
    print(f"\n🔧 SSM Access: {'✅ PASS' if results['ssm_access']['success'] else '❌ FAIL'}")
    if results['ssm_access']['error']:
        print(f"   Error: {results['ssm_access']['error']}")
    else:
        print(f"   SSM instances visible: {results['ssm_access']['instance_count']}")
    
    if 'route_table_validation' in results:
        print(f"\n🛣️  Route Table: {'✅ PASS' if results['route_table_validation']['success'] else '❌ FAIL'}")
        if results['route_table_validation']['error']:
            print(f"   Error: {results['route_table_validation']['error']}")
        else:
            print(f"   Route tables found: {results['route_table_validation']['route_table_count']}")
            print(f"   Public route exists: {results['route_table_validation']['public_route_found']}")
    
    print(f"\n🎯 Overall Result: {'✅ ALL CHECKS PASSED' if results['overall_success'] else '❌ SOME CHECKS FAILED'}")
    print("="*60)
    
    # Save detailed results to file
    results_file = '/tmp/network-validation-results.json'
    try:
        with open(results_file, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        print(f"\n📄 Detailed results saved to: {results_file}")
    except Exception as e:
        logger.error(f"Failed to save results to file: {e}")
    
    # Exit with appropriate code
    exit_code = 0 if results['overall_success'] else 1
    logger.info(f"Network validation completed with exit code: {exit_code}")
    
    return exit_code


if __name__ == '__main__':
    sys.exit(main())