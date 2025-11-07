#!/usr/bin/env python3
"""
SSM connection test script for RDS latency test system.
This script can be run on the EC2 instance to test SSM connectivity.
"""

import sys
import os
import json
import logging
from pathlib import Path

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent / 'src' / 'measurement-app'))

from ssm_validator import SSMValidator


def setup_logging():
    """Set up logging configuration."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler('/tmp/ssm-validation.log')
        ]
    )


def main():
    """Main SSM validation function."""
    setup_logging()
    logger = logging.getLogger(__name__)
    
    logger.info("Starting SSM connectivity validation")
    
    # Initialize validator
    validator = SSMValidator()
    
    # Run comprehensive validation
    results = validator.run_comprehensive_ssm_validation()
    
    # Print results in a formatted way
    print("\n" + "="*60)
    print("SSM CONNECTIVITY VALIDATION RESULTS")
    print("="*60)
    
    instance_id = results.get('instance_id', 'Unknown')
    print(f"\n🖥️  Instance ID: {instance_id}")
    
    # Connection test results
    connection_test = results.get('connection_test', {})
    print(f"\n🔗 SSM Connection: {'✅ PASS' if connection_test.get('success') else '❌ FAIL'}")
    
    if connection_test.get('success'):
        print(f"   Status: {connection_test.get('status', 'Unknown')}")
        print(f"   Agent Version: {connection_test.get('agent_version', 'Unknown')}")
        print(f"   Platform: {connection_test.get('platform_name', 'Unknown')}")
        if connection_test.get('last_ping_time'):
            print(f"   Last Ping: {connection_test.get('last_ping_time')}")
    else:
        print(f"   Error: {connection_test.get('error', 'Unknown error')}")
    
    # Command test results
    command_test = results.get('command_test', {})
    print(f"\n⚡ Command Execution: {'✅ PASS' if command_test.get('success') else '❌ FAIL'}")
    
    if command_test.get('success'):
        print(f"   Command ID: {command_test.get('command_id', 'Unknown')}")
        print(f"   Execution Time: {command_test.get('execution_time', 0):.2f}s")
        stdout = command_test.get('stdout', '').strip()
        if stdout:
            print(f"   Output: {stdout}")
    else:
        error = command_test.get('error', 'Unknown error')
        if error != 'Skipped due to connection failure':
            print(f"   Error: {error}")
            stderr = command_test.get('stderr', '').strip()
            if stderr:
                print(f"   Stderr: {stderr}")
        else:
            print(f"   Skipped: {error}")
    
    print(f"\n🎯 Overall Result: {'✅ ALL CHECKS PASSED' if results.get('success') else '❌ SOME CHECKS FAILED'}")
    print("="*60)
    
    # Save detailed results to file
    results_file = '/tmp/ssm-validation-results.json'
    try:
        with open(results_file, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        print(f"\n📄 Detailed results saved to: {results_file}")
    except Exception as e:
        logger.error(f"Failed to save results to file: {e}")
    
    # Additional SSM-specific tests
    print(f"\n🔍 Additional SSM Information:")
    
    # Test SSM agent status
    try:
        import subprocess
        result = subprocess.run(['systemctl', 'is-active', 'amazon-ssm-agent'], 
                              capture_output=True, text=True, timeout=10)
        agent_status = result.stdout.strip()
        print(f"   SSM Agent Service: {agent_status}")
    except Exception as e:
        print(f"   SSM Agent Service: Could not check ({e})")
    
    # Check SSM agent logs
    try:
        ssm_log_path = '/var/log/amazon/ssm/amazon-ssm-agent.log'
        if os.path.exists(ssm_log_path):
            print(f"   SSM Agent Log: Available at {ssm_log_path}")
        else:
            print(f"   SSM Agent Log: Not found at {ssm_log_path}")
    except Exception as e:
        print(f"   SSM Agent Log: Could not check ({e})")
    
    # Exit with appropriate code
    exit_code = 0 if results.get('success') else 1
    logger.info(f"SSM validation completed with exit code: {exit_code}")
    
    return exit_code


if __name__ == '__main__':
    sys.exit(main())