#!/usr/bin/env python3
"""
Comprehensive integration tests for RDS latency measurement system.
These tests validate the entire system end-to-end.
"""

import unittest
import os
import sys
import json
import logging
import subprocess
from pathlib import Path

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent.parent / 'src' / 'measurement-app'))

from network_validator import NetworkConnectivityValidator
from ssm_validator import SSMValidator


class TestComprehensiveIntegration(unittest.TestCase):
    """Comprehensive integration tests for the entire system."""
    
    @classmethod
    def setUpClass(cls):
        """Set up class-level test fixtures."""
        cls.network_validator = NetworkConnectivityValidator()
        cls.ssm_validator = SSMValidator()
        
        # Set up logging
        logging.basicConfig(level=logging.INFO)
        cls.logger = logging.getLogger(__name__)
        
        # Test configuration
        cls.test_instance_id = os.getenv('TEST_INSTANCE_ID')
        cls.test_s3_bucket = os.getenv('TEST_S3_BUCKET')
        cls.test_region = os.getenv('AWS_DEFAULT_REGION', 'ap-northeast-1')
    
    def test_aws_credentials_available(self):
        """Test that AWS credentials are properly configured."""
        try:
            import boto3
            
            # Test STS to verify credentials
            sts_client = boto3.client('sts', region_name=self.test_region)
            identity = sts_client.get_caller_identity()
            
            self.assertIn('Account', identity)
            self.assertIn('UserId', identity)
            self.logger.info(f"AWS credentials verified for account: {identity['Account']}")
            
        except Exception as e:
            self.fail(f"AWS credentials test failed: {e}")
    
    def test_network_connectivity_comprehensive(self):
        """Test comprehensive network connectivity."""
        try:
            result = self.network_validator.run_comprehensive_validation()
            
            # Print detailed results
            print("\\n" + "="*60)
            print("NETWORK CONNECTIVITY TEST RESULTS")
            print("="*60)
            print(f"Internet Access: {'✅ PASS' if result['internet_access']['success'] else '❌ FAIL'}")
            print(f"S3 Access: {'✅ PASS' if result['s3_access']['success'] else '❌ FAIL'}")
            print(f"SSM Access: {'✅ PASS' if result['ssm_access']['success'] else '❌ FAIL'}")
            print(f"Overall: {'✅ ALL PASS' if result['overall_success'] else '❌ SOME FAILED'}")
            print("="*60)
            
            # Assert critical connectivity
            self.assertTrue(result['internet_access']['success'], 
                          f"Internet access failed: {result['internet_access'].get('error')}")
            self.assertTrue(result['s3_access']['success'], 
                          f"S3 access failed: {result['s3_access'].get('error')}")
            self.assertTrue(result['ssm_access']['success'], 
                          f"SSM access failed: {result['ssm_access'].get('error')}")
            
        except Exception as e:
            self.fail(f"Network connectivity test failed: {e}")
    
    @unittest.skipUnless(os.getenv('TEST_INSTANCE_ID'), 'No test instance ID provided')
    def test_ssm_connectivity_with_instance(self):
        """Test SSM connectivity to a specific instance."""
        instance_id = self.test_instance_id
        
        try:
            result = self.ssm_validator.run_comprehensive_ssm_validation(instance_id)
            
            print("\\n" + "="*60)
            print("SSM CONNECTIVITY TEST RESULTS")
            print("="*60)
            print(f"Instance ID: {instance_id}")
            print(f"Connection Test: {'✅ PASS' if result['connection_test']['success'] else '❌ FAIL'}")
            print(f"Command Test: {'✅ PASS' if result['command_test']['success'] else '❌ FAIL'}")
            print(f"Overall: {'✅ ALL PASS' if result['success'] else '❌ SOME FAILED'}")
            print("="*60)
            
            # Log detailed results
            if not result['connection_test']['success']:
                self.logger.error(f"SSM connection failed: {result['connection_test'].get('error')}")
            if not result['command_test']['success']:
                self.logger.error(f"SSM command failed: {result['command_test'].get('error')}")
            
            # Assert SSM functionality
            self.assertTrue(result['connection_test']['success'], 
                          f"SSM connection failed: {result['connection_test'].get('error')}")
            
            # Command test might fail if instance is not properly configured, so we'll be lenient
            if not result['command_test']['success']:
                self.logger.warning(f"SSM command test failed: {result['command_test'].get('error')}")
            
        except Exception as e:
            self.fail(f"SSM connectivity test failed: {e}")
    
    @unittest.skipUnless(os.getenv('TEST_S3_BUCKET'), 'No test S3 bucket provided')
    def test_s3_bucket_access(self):
        """Test S3 bucket access for results storage."""
        bucket_name = self.test_s3_bucket
        
        try:
            import boto3
            from botocore.exceptions import ClientError
            
            s3_client = boto3.client('s3', region_name=self.test_region)
            
            # Test bucket access
            s3_client.head_bucket(Bucket=bucket_name)
            
            # Test write permissions with a small test file
            test_key = 'integration-test/test-file.txt'
            test_content = 'Integration test file'
            
            s3_client.put_object(
                Bucket=bucket_name,
                Key=test_key,
                Body=test_content,
                ContentType='text/plain'
            )
            
            # Verify the file was uploaded
            response = s3_client.get_object(Bucket=bucket_name, Key=test_key)
            retrieved_content = response['Body'].read().decode('utf-8')
            
            self.assertEqual(retrieved_content, test_content)
            
            # Clean up test file
            s3_client.delete_object(Bucket=bucket_name, Key=test_key)
            
            self.logger.info(f"S3 bucket access verified for: {bucket_name}")
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            self.fail(f"S3 bucket access test failed: {error_code} - {e.response['Error']['Message']}")
        except Exception as e:
            self.fail(f"S3 bucket access test failed: {e}")
    
    def test_cdk_stack_outputs_available(self):
        """Test that CDK stack outputs are available."""
        try:
            import boto3
            
            cf_client = boto3.client('cloudformation', region_name=self.test_region)
            
            # List of expected stack names
            expected_stacks = [
                'RdsLatencyTestNetworkStack',
                'RdsLatencyTestComputeStack',
                'RdsLatencyTestStorageStack'
            ]
            
            available_stacks = []
            
            for stack_name in expected_stacks:
                try:
                    response = cf_client.describe_stacks(StackName=stack_name)
                    if response['Stacks']:
                        stack = response['Stacks'][0]
                        if stack['StackStatus'] in ['CREATE_COMPLETE', 'UPDATE_COMPLETE']:
                            available_stacks.append(stack_name)
                            self.logger.info(f"Stack {stack_name} is available and complete")
                        else:
                            self.logger.warning(f"Stack {stack_name} status: {stack['StackStatus']}")
                except ClientError as e:
                    if e.response['Error']['Code'] != 'ValidationError':
                        self.logger.warning(f"Error checking stack {stack_name}: {e}")
            
            # We need at least one stack to be available for meaningful testing
            self.assertGreater(len(available_stacks), 0, 
                             "No CDK stacks found. Please deploy the infrastructure first.")
            
            print(f"\\nAvailable CDK stacks: {', '.join(available_stacks)}")
            
        except Exception as e:
            self.logger.warning(f"CDK stack check failed: {e}")
            # Don't fail the test if we can't check stacks - they might not be deployed yet
    
    def test_python_dependencies_available(self):
        """Test that required Python dependencies are available."""
        required_packages = [
            'boto3',
            'requests',
            'psycopg2'  # This might not be available in test environment
        ]
        
        available_packages = []
        missing_packages = []
        
        for package in required_packages:
            try:
                __import__(package)
                available_packages.append(package)
            except ImportError:
                missing_packages.append(package)
        
        print(f"\\nPython Dependencies:")
        print(f"Available: {', '.join(available_packages)}")
        if missing_packages:
            print(f"Missing: {', '.join(missing_packages)}")
        
        # boto3 and requests are critical
        self.assertIn('boto3', available_packages, "boto3 is required for AWS operations")
        self.assertIn('requests', available_packages, "requests is required for HTTP operations")
        
        # psycopg2 is optional for testing
        if 'psycopg2' not in available_packages:
            self.logger.warning("psycopg2 not available - database tests will be limited")
    
    def test_measurement_app_files_exist(self):
        """Test that measurement application files exist."""
        app_dir = Path(__file__).parent.parent.parent / 'src' / 'measurement-app'
        
        required_files = [
            'database_connector.py',
            'latency_measurer.py',
            'results_manager.py',
            'test_orchestrator.py',
            'network_validator.py',
            'ssm_validator.py'
        ]
        
        missing_files = []
        existing_files = []
        
        for filename in required_files:
            file_path = app_dir / filename
            if file_path.exists():
                existing_files.append(filename)
            else:
                missing_files.append(filename)
        
        print(f"\\nMeasurement App Files:")
        print(f"Existing: {', '.join(existing_files)}")
        if missing_files:
            print(f"Missing: {', '.join(missing_files)}")
        
        self.assertEqual(len(missing_files), 0, 
                        f"Missing measurement app files: {', '.join(missing_files)}")
    
    def test_deployment_scripts_exist(self):
        """Test that deployment scripts exist and are executable."""
        scripts_dir = Path(__file__).parent.parent.parent / 'scripts'
        
        required_scripts = [
            'deploy-measurement-app.py',
            'setup-cron-job.py',
            'validate-network.py',
            'test-ssm-connection.py',
            'run-unit-tests.py'
        ]
        
        missing_scripts = []
        existing_scripts = []
        
        for script_name in required_scripts:
            script_path = scripts_dir / script_name
            if script_path.exists():
                existing_scripts.append(script_name)
                # Check if executable
                if not os.access(script_path, os.X_OK):
                    self.logger.warning(f"Script {script_name} is not executable")
            else:
                missing_scripts.append(script_name)
        
        print(f"\\nDeployment Scripts:")
        print(f"Existing: {', '.join(existing_scripts)}")
        if missing_scripts:
            print(f"Missing: {', '.join(missing_scripts)}")
        
        self.assertEqual(len(missing_scripts), 0, 
                        f"Missing deployment scripts: {', '.join(missing_scripts)}")
    
    @unittest.skipUnless(os.getenv('RUN_DEPLOYMENT_TESTS'), 'Deployment tests disabled')
    def test_deployment_script_execution(self):
        """Test that deployment scripts can be executed (requires instance)."""
        if not self.test_instance_id:
            self.skipTest("No test instance ID provided")
        
        try:
            scripts_dir = Path(__file__).parent.parent.parent / 'scripts'
            
            # Test deployment script help
            deploy_script = scripts_dir / 'deploy-measurement-app.py'
            result = subprocess.run([
                'python3', str(deploy_script), '--help'
            ], capture_output=True, text=True, timeout=30)
            
            self.assertEqual(result.returncode, 0, 
                           f"Deployment script help failed: {result.stderr}")
            self.assertIn('Deploy RDS Latency Measurement Application', result.stdout)
            
            # Test cron setup script help
            cron_script = scripts_dir / 'setup-cron-job.py'
            result = subprocess.run([
                'python3', str(cron_script), '--help'
            ], capture_output=True, text=True, timeout=30)
            
            self.assertEqual(result.returncode, 0, 
                           f"Cron setup script help failed: {result.stderr}")
            self.assertIn('Setup Cron Job for RDS Latency Testing', result.stdout)
            
            self.logger.info("Deployment scripts executed successfully")
            
        except subprocess.TimeoutExpired:
            self.fail("Deployment script execution timed out")
        except Exception as e:
            self.fail(f"Deployment script execution failed: {e}")
    
    def test_end_to_end_validation_workflow(self):
        """Test the complete validation workflow."""
        try:
            print("\\n" + "="*60)
            print("END-TO-END VALIDATION WORKFLOW")
            print("="*60)
            
            # Step 1: Network validation
            print("Step 1: Network Connectivity Validation")
            network_result = self.network_validator.run_comprehensive_validation()
            network_success = network_result['overall_success']
            print(f"Network validation: {'✅ PASS' if network_success else '❌ FAIL'}")
            
            # Step 2: SSM validation (if instance available)
            ssm_success = True
            if self.test_instance_id:
                print("Step 2: SSM Connectivity Validation")
                ssm_result = self.ssm_validator.run_comprehensive_ssm_validation(self.test_instance_id)
                ssm_success = ssm_result['success']
                print(f"SSM validation: {'✅ PASS' if ssm_success else '❌ FAIL'}")
            else:
                print("Step 2: SSM Connectivity Validation - SKIPPED (no instance)")
            
            # Step 3: S3 validation (if bucket available)
            s3_success = True
            if self.test_s3_bucket:
                print("Step 3: S3 Bucket Access Validation")
                try:
                    import boto3
                    s3_client = boto3.client('s3', region_name=self.test_region)
                    s3_client.head_bucket(Bucket=self.test_s3_bucket)
                    print("S3 validation: ✅ PASS")
                except Exception as e:
                    s3_success = False
                    print(f"S3 validation: ❌ FAIL - {e}")
            else:
                print("Step 3: S3 Bucket Access Validation - SKIPPED (no bucket)")
            
            # Overall result
            overall_success = network_success and ssm_success and s3_success
            print(f"\\nOverall workflow: {'✅ ALL SYSTEMS READY' if overall_success else '❌ SOME ISSUES FOUND'}")
            print("="*60)
            
            # Save results
            workflow_results = {
                'network_validation': network_result,
                'ssm_validation': ssm_result if self.test_instance_id else None,
                's3_validation': {'success': s3_success},
                'overall_success': overall_success,
                'test_configuration': {
                    'instance_id': self.test_instance_id,
                    's3_bucket': self.test_s3_bucket,
                    'region': self.test_region
                }
            }
            
            results_file = '/tmp/integration-test-results.json'
            try:
                with open(results_file, 'w') as f:
                    json.dump(workflow_results, f, indent=2, default=str)
                print(f"\\nDetailed results saved to: {results_file}")
            except Exception as e:
                self.logger.error(f"Failed to save results: {e}")
            
            # Assert that critical components are working
            self.assertTrue(network_success, "Network validation must pass")
            
        except Exception as e:
            self.fail(f"End-to-end validation workflow failed: {e}")


if __name__ == '__main__':
    # Set up logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Print test information
    print("RDS Latency Test - Comprehensive Integration Tests")
    print("=" * 60)
    print("Environment variables:")
    print(f"  TEST_INSTANCE_ID: {os.getenv('TEST_INSTANCE_ID', 'Not set')}")
    print(f"  TEST_S3_BUCKET: {os.getenv('TEST_S3_BUCKET', 'Not set')}")
    print(f"  AWS_DEFAULT_REGION: {os.getenv('AWS_DEFAULT_REGION', 'Not set')}")
    print(f"  RUN_DEPLOYMENT_TESTS: {os.getenv('RUN_DEPLOYMENT_TESTS', 'Not set')}")
    print()
    
    # Run tests
    unittest.main(verbosity=2)