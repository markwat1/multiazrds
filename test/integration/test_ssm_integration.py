#!/usr/bin/env python3
"""
Integration tests for SSM functionality.
These tests require AWS credentials and may make actual API calls.
"""

import unittest
import os
import sys
import json
import logging
from pathlib import Path

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent.parent / 'src' / 'measurement-app'))

from ssm_validator import SSMValidator
from network_validator import NetworkConnectivityValidator


class TestSSMIntegration(unittest.TestCase):
    """Integration tests for SSM functionality."""
    
    @classmethod
    def setUpClass(cls):
        """Set up class-level test fixtures."""
        cls.validator = SSMValidator()
        cls.network_validator = NetworkConnectivityValidator()
        
        # Set up logging
        logging.basicConfig(level=logging.INFO)
        cls.logger = logging.getLogger(__name__)
    
    def test_ssm_service_accessibility(self):
        """Test that SSM service is accessible."""
        try:
            # Test basic SSM service connectivity
            result = self.network_validator.verify_ssm_endpoint_access()
            
            self.assertTrue(result['success'], 
                          f"SSM service not accessible: {result.get('error')}")
            self.assertEqual(result['region'], 'ap-northeast-1')
            
        except Exception as e:
            self.fail(f"SSM service accessibility test failed: {e}")
    
    def test_ssm_permissions(self):
        """Test SSM permissions by attempting to list instances."""
        try:
            import boto3
            from botocore.exceptions import ClientError
            
            ssm_client = boto3.client('ssm', region_name='ap-northeast-1')
            
            # This should work with proper SSM permissions
            response = ssm_client.describe_instance_information(MaxResults=5)
            
            self.assertIsInstance(response, dict)
            self.assertIn('InstanceInformationList', response)
            
            # Log the number of instances found
            instance_count = len(response['InstanceInformationList'])
            self.logger.info(f"Found {instance_count} SSM-managed instances")
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code in ['AccessDenied', 'UnauthorizedOperation']:
                self.fail(f"SSM permissions test failed: {error_code}")
            else:
                # Other errors might be acceptable (e.g., no instances)
                self.logger.warning(f"SSM permissions test warning: {error_code}")
        except Exception as e:
            self.fail(f"SSM permissions test failed: {e}")
    
    @unittest.skipUnless(os.getenv('TEST_INSTANCE_ID'), 'No test instance ID provided')
    def test_ssm_instance_connection(self):
        """Test SSM connection to a specific instance."""
        instance_id = os.getenv('TEST_INSTANCE_ID')
        
        try:
            result = self.validator.verify_ssm_connection(instance_id)
            
            self.assertIsInstance(result, dict)
            self.assertIn('success', result)
            self.assertEqual(result['instance_id'], instance_id)
            
            if result['success']:
                self.logger.info(f"SSM connection successful for {instance_id}")
                self.assertEqual(result['status'], 'Online')
                self.assertIsNotNone(result.get('agent_version'))
            else:
                self.logger.warning(f"SSM connection failed for {instance_id}: {result.get('error')}")
                
        except Exception as e:
            self.fail(f"SSM instance connection test failed: {e}")
    
    @unittest.skipUnless(os.getenv('TEST_INSTANCE_ID'), 'No test instance ID provided')
    def test_ssm_command_execution(self):
        """Test SSM command execution on a specific instance."""
        instance_id = os.getenv('TEST_INSTANCE_ID')
        
        try:
            # First verify the instance is online
            connection_result = self.validator.verify_ssm_connection(instance_id)
            
            if not connection_result['success']:
                self.skipTest(f"Instance {instance_id} is not online for SSM")
            
            # Test command execution
            test_command = 'echo "SSM integration test - $(date)"'
            result = self.validator.send_test_command(instance_id, test_command)
            
            self.assertIsInstance(result, dict)
            self.assertIn('success', result)
            self.assertEqual(result['instance_id'], instance_id)
            
            if result['success']:
                self.logger.info(f"SSM command execution successful for {instance_id}")
                self.assertEqual(result['status'], 'Success')
                self.assertIn('SSM integration test', result.get('stdout', ''))
            else:
                self.logger.error(f"SSM command execution failed for {instance_id}: {result.get('error')}")
                self.fail(f"Command execution failed: {result.get('error')}")
                
        except Exception as e:
            self.fail(f"SSM command execution test failed: {e}")
    
    def test_comprehensive_ssm_validation_without_instance(self):
        """Test comprehensive SSM validation without providing instance ID."""
        try:
            result = self.validator.run_comprehensive_ssm_validation()
            
            self.assertIsInstance(result, dict)
            self.assertIn('success', result)
            
            # When not running on EC2, this should fail gracefully
            if not result['success']:
                self.assertIn('instance_id', result)
                self.assertIsNone(result['instance_id'])
                self.logger.info("SSM validation correctly failed when not on EC2 instance")
            else:
                # If it succeeds, we're probably running on an EC2 instance
                self.logger.info(f"SSM validation succeeded for instance {result['instance_id']}")
                
        except Exception as e:
            self.fail(f"Comprehensive SSM validation test failed: {e}")
    
    @unittest.skipUnless(os.getenv('TEST_INSTANCE_ID'), 'No test instance ID provided')
    def test_comprehensive_ssm_validation_with_instance(self):
        """Test comprehensive SSM validation with specific instance ID."""
        instance_id = os.getenv('TEST_INSTANCE_ID')
        
        try:
            result = self.validator.run_comprehensive_ssm_validation(instance_id)
            
            self.assertIsInstance(result, dict)
            self.assertIn('success', result)
            self.assertEqual(result['instance_id'], instance_id)
            self.assertIn('connection_test', result)
            self.assertIn('command_test', result)
            
            # Log detailed results
            self.logger.info(f"Comprehensive SSM validation results:")
            self.logger.info(f"  Overall success: {result['success']}")
            self.logger.info(f"  Connection test: {result['connection_test']['success']}")
            self.logger.info(f"  Command test: {result['command_test']['success']}")
            
            if not result['success']:
                if not result['connection_test']['success']:
                    self.logger.error(f"Connection test failed: {result['connection_test'].get('error')}")
                if not result['command_test']['success']:
                    self.logger.error(f"Command test failed: {result['command_test'].get('error')}")
                    
        except Exception as e:
            self.fail(f"Comprehensive SSM validation test failed: {e}")
    
    def test_ssm_policy_validation(self):
        """Test that the required SSM policies are available."""
        try:
            import boto3
            from botocore.exceptions import ClientError
            
            # Test if we can access SSM with the expected permissions
            ssm_client = boto3.client('ssm', region_name='ap-northeast-1')
            
            # Test permissions that should be available with AmazonSSMManagedInstanceCore
            test_operations = [
                ('describe_instance_information', lambda: ssm_client.describe_instance_information(MaxResults=5)),
                ('get_parameters', lambda: ssm_client.get_parameters(Names=['non-existent-param'], WithDecryption=False)),
            ]
            
            results = {}
            for operation_name, operation_func in test_operations:
                try:
                    operation_func()
                    results[operation_name] = 'success'
                except ClientError as e:
                    error_code = e.response['Error']['Code']
                    if error_code in ['AccessDenied', 'UnauthorizedOperation']:
                        results[operation_name] = f'access_denied: {error_code}'
                    else:
                        # Other errors are acceptable (e.g., ParameterNotFound)
                        results[operation_name] = f'expected_error: {error_code}'
                except Exception as e:
                    results[operation_name] = f'unexpected_error: {str(e)}'
            
            # Log results
            self.logger.info("SSM policy validation results:")
            for operation, result in results.items():
                self.logger.info(f"  {operation}: {result}")
            
            # Check that we don't have access denied errors
            access_denied_operations = [op for op, result in results.items() if 'access_denied' in result]
            
            if access_denied_operations:
                self.fail(f"Access denied for SSM operations: {access_denied_operations}")
                
        except Exception as e:
            self.fail(f"SSM policy validation test failed: {e}")


class TestNetworkSSMIntegration(unittest.TestCase):
    """Integration tests for network and SSM connectivity together."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.network_validator = NetworkConnectivityValidator()
        self.ssm_validator = SSMValidator()
    
    def test_combined_network_and_ssm_validation(self):
        """Test combined network and SSM validation."""
        try:
            # Run network validation
            network_results = self.network_validator.run_comprehensive_validation()
            
            # Run SSM validation
            ssm_results = self.ssm_validator.run_comprehensive_ssm_validation()
            
            # Combine results
            combined_results = {
                'network_validation': network_results,
                'ssm_validation': ssm_results,
                'overall_success': network_results['overall_success'] and ssm_results['success']
            }
            
            # Log combined results
            print("\n" + "="*60)
            print("COMBINED NETWORK AND SSM VALIDATION RESULTS")
            print("="*60)
            print(f"Network validation: {'✅ PASS' if network_results['overall_success'] else '❌ FAIL'}")
            print(f"SSM validation: {'✅ PASS' if ssm_results['success'] else '❌ FAIL'}")
            print(f"Overall result: {'✅ ALL PASS' if combined_results['overall_success'] else '❌ SOME FAILED'}")
            print("="*60)
            
            # Save results to file
            results_file = '/tmp/combined-validation-results.json'
            try:
                with open(results_file, 'w') as f:
                    json.dump(combined_results, f, indent=2, default=str)
                print(f"Results saved to: {results_file}")
            except Exception as e:
                print(f"Could not save results: {e}")
            
            # The test passes if we can run both validations without exceptions
            self.assertIsInstance(combined_results, dict)
            
        except Exception as e:
            self.fail(f"Combined network and SSM validation test failed: {e}")


if __name__ == '__main__':
    # Set up logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Print test information
    print("SSM Integration Tests")
    print("=" * 50)
    print("Environment variables:")
    print(f"  TEST_INSTANCE_ID: {os.getenv('TEST_INSTANCE_ID', 'Not set')}")
    print(f"  RUN_INTEGRATION_TESTS: {os.getenv('RUN_INTEGRATION_TESTS', 'Not set')}")
    print(f"  AWS_DEFAULT_REGION: {os.getenv('AWS_DEFAULT_REGION', 'Not set')}")
    print()
    
    # Run tests
    unittest.main(verbosity=2)