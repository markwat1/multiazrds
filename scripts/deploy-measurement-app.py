#!/usr/bin/env python3
"""
Deployment script for RDS latency measurement application.
This script deploys the measurement application to the EC2 instance via SSM.
"""

import os
import sys
import json
import logging
import argparse
import base64
from pathlib import Path
from typing import Dict, Any, List

import boto3
from botocore.exceptions import ClientError, NoCredentialsError

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent / 'src' / 'measurement-app'))

from ssm_validator import SSMValidator


class MeasurementAppDeployer:
    """Deploys the measurement application to EC2 instances via SSM."""
    
    def __init__(self, region: str = 'ap-northeast-1'):
        """
        Initialize the deployer.
        
        Args:
            region: AWS region
        """
        self.region = region
        self.ssm_client = boto3.client('ssm', region_name=region)
        self.s3_client = boto3.client('s3', region_name=region)
        self.logger = logging.getLogger(__name__)
        self.ssm_validator = SSMValidator(region)
        
    def get_measurement_app_files(self) -> Dict[str, str]:
        """
        Get the measurement application files to deploy.
        
        Returns:
            Dict mapping file paths to file contents
        """
        app_dir = Path(__file__).parent.parent / 'src' / 'measurement-app'
        files = {}
        
        # Python measurement application files
        python_files = [
            'database_connector.py',
            'latency_measurer.py',
            'results_manager.py',
            'test_orchestrator.py',
            'network_validator.py',
            'ssm_validator.py'
        ]
        
        for filename in python_files:
            file_path = app_dir / filename
            if file_path.exists():
                with open(file_path, 'r', encoding='utf-8') as f:
                    files[f'/opt/latency-test/{filename}'] = f.read()
            else:
                self.logger.warning(f"File not found: {file_path}")
        
        return files
    
    def create_deployment_script(self, files: Dict[str, str]) -> str:
        """
        Create a deployment script that will be executed on the EC2 instance.
        
        Args:
            files: Dict mapping file paths to file contents
            
        Returns:
            Deployment script content
        """
        script_lines = [
            '#!/bin/bash',
            'set -e',
            '',
            'echo "Starting measurement application deployment..."',
            '',
            '# Create application directory',
            'mkdir -p /opt/latency-test',
            'cd /opt/latency-test',
            '',
            '# Set proper ownership',
            'chown -R ec2-user:ec2-user /opt/latency-test',
            '',
            '# Install Python dependencies if not already installed',
            'pip3 install --user boto3 psycopg2-binary requests',
            '',
            '# Create application files',
        ]
        
        # Add file creation commands
        for file_path, content in files.items():
            # Encode content to base64 to handle special characters
            encoded_content = base64.b64encode(content.encode('utf-8')).decode('ascii')
            
            script_lines.extend([
                f'echo "Creating {file_path}..."',
                f'echo "{encoded_content}" | base64 -d > {file_path}',
                f'chmod +x {file_path}',
            ])
        
        # Add main execution script
        script_lines.extend([
            '',
            '# Create main execution script',
            'cat > /opt/latency-test/run_latency_test.sh << "EOF"',
            '#!/bin/bash',
            'cd /opt/latency-test',
            '',
            '# Set environment variables',
            'export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-1}',
            'export PYTHONPATH=/opt/latency-test:$PYTHONPATH',
            '',
            '# Run the test orchestrator',
            'python3 test_orchestrator.py',
            'EOF',
            '',
            'chmod +x /opt/latency-test/run_latency_test.sh',
            '',
            '# Create validation script',
            'cat > /opt/latency-test/validate_setup.sh << "EOF"',
            '#!/bin/bash',
            'cd /opt/latency-test',
            '',
            '# Validate network connectivity',
            'echo "Validating network connectivity..."',
            'python3 network_validator.py',
            '',
            '# Validate SSM connectivity',
            'echo "Validating SSM connectivity..."',
            'python3 ssm_validator.py',
            '',
            '# Test database connections (if configured)',
            'echo "Testing basic functionality..."',
            'python3 -c "import database_connector, latency_measurer, results_manager; print(\\"All modules imported successfully\\")"',
            'EOF',
            '',
            'chmod +x /opt/latency-test/validate_setup.sh',
            '',
            '# Set proper ownership again',
            'chown -R ec2-user:ec2-user /opt/latency-test',
            '',
            '# Create log directory',
            'mkdir -p /var/log/latency-test',
            'chown ec2-user:ec2-user /var/log/latency-test',
            '',
            'echo "Measurement application deployment completed successfully!"',
            'echo "Files deployed to /opt/latency-test/"',
            'echo "Run /opt/latency-test/validate_setup.sh to validate the setup"',
            'echo "Run /opt/latency-test/run_latency_test.sh to execute tests"',
        ])
        
        return '\\n'.join(script_lines)
    
    def deploy_to_instance(self, instance_id: str, timeout: int = 300) -> Dict[str, Any]:
        """
        Deploy the measurement application to a specific EC2 instance.
        
        Args:
            instance_id: EC2 instance ID
            timeout: Command timeout in seconds
            
        Returns:
            Deployment result
        """
        try:
            # First verify SSM connectivity
            self.logger.info(f"Verifying SSM connectivity to instance {instance_id}")
            ssm_result = self.ssm_validator.verify_ssm_connection(instance_id)
            
            if not ssm_result['success']:
                return {
                    'success': False,
                    'instance_id': instance_id,
                    'error': f"SSM connection failed: {ssm_result.get('error')}",
                    'ssm_status': ssm_result.get('status')
                }
            
            # Get measurement application files
            self.logger.info("Preparing measurement application files")
            files = self.get_measurement_app_files()
            
            if not files:
                return {
                    'success': False,
                    'instance_id': instance_id,
                    'error': 'No measurement application files found to deploy'
                }
            
            # Create deployment script
            deployment_script = self.create_deployment_script(files)
            
            # Execute deployment via SSM
            self.logger.info(f"Deploying measurement application to instance {instance_id}")
            
            response = self.ssm_client.send_command(
                InstanceIds=[instance_id],
                DocumentName='AWS-RunShellScript',
                Parameters={'commands': [deployment_script]},
                TimeoutSeconds=timeout,
                Comment='Deploy RDS latency measurement application'
            )
            
            command_id = response['Command']['CommandId']
            
            # Wait for deployment completion
            self.logger.info(f"Waiting for deployment completion (Command ID: {command_id})")
            
            import time
            max_wait_time = timeout
            wait_interval = 5
            elapsed_time = 0
            
            while elapsed_time < max_wait_time:
                try:
                    invocation_response = self.ssm_client.get_command_invocation(
                        CommandId=command_id,
                        InstanceId=instance_id
                    )
                    
                    status = invocation_response.get('Status')
                    
                    if status in ['Success', 'Failed', 'Cancelled', 'TimedOut']:
                        result = {
                            'success': status == 'Success',
                            'instance_id': instance_id,
                            'command_id': command_id,
                            'status': status,
                            'stdout': invocation_response.get('StandardOutputContent', ''),
                            'stderr': invocation_response.get('StandardErrorContent', ''),
                            'execution_time': elapsed_time,
                            'files_deployed': len(files),
                            'error': None if status == 'Success' else f'Deployment failed with status: {status}'
                        }
                        
                        if result['success']:
                            self.logger.info(f"Deployment completed successfully on instance {instance_id}")
                        else:
                            self.logger.error(f"Deployment failed on instance {instance_id}: {status}")
                            
                        return result
                        
                except ClientError as e:
                    if e.response['Error']['Code'] == 'InvocationDoesNotExist':
                        # Command might still be running
                        pass
                    else:
                        raise e
                
                time.sleep(wait_interval)
                elapsed_time += wait_interval
                
                if elapsed_time % 30 == 0:  # Log progress every 30 seconds
                    self.logger.info(f"Deployment still in progress... ({elapsed_time}s elapsed)")
            
            # Deployment timed out
            return {
                'success': False,
                'instance_id': instance_id,
                'command_id': command_id,
                'status': 'timeout',
                'execution_time': elapsed_time,
                'error': f'Deployment timed out after {max_wait_time} seconds'
            }
            
        except Exception as e:
            self.logger.error(f"Deployment failed for instance {instance_id}: {e}")
            return {
                'success': False,
                'instance_id': instance_id,
                'error': str(e)
            }
    
    def validate_deployment(self, instance_id: str) -> Dict[str, Any]:
        """
        Validate the deployment by running the validation script.
        
        Args:
            instance_id: EC2 instance ID
            
        Returns:
            Validation result
        """
        try:
            self.logger.info(f"Validating deployment on instance {instance_id}")
            
            validation_command = '/opt/latency-test/validate_setup.sh'
            
            response = self.ssm_client.send_command(
                InstanceIds=[instance_id],
                DocumentName='AWS-RunShellScript',
                Parameters={'commands': [validation_command]},
                TimeoutSeconds=60,
                Comment='Validate RDS latency measurement application deployment'
            )
            
            command_id = response['Command']['CommandId']
            
            # Wait for validation completion
            import time
            max_wait_time = 60
            wait_interval = 2
            elapsed_time = 0
            
            while elapsed_time < max_wait_time:
                try:
                    invocation_response = self.ssm_client.get_command_invocation(
                        CommandId=command_id,
                        InstanceId=instance_id
                    )
                    
                    status = invocation_response.get('Status')
                    
                    if status in ['Success', 'Failed', 'Cancelled', 'TimedOut']:
                        return {
                            'success': status == 'Success',
                            'instance_id': instance_id,
                            'command_id': command_id,
                            'status': status,
                            'stdout': invocation_response.get('StandardOutputContent', ''),
                            'stderr': invocation_response.get('StandardErrorContent', ''),
                            'error': None if status == 'Success' else f'Validation failed with status: {status}'
                        }
                        
                except ClientError as e:
                    if e.response['Error']['Code'] == 'InvocationDoesNotExist':
                        pass
                    else:
                        raise e
                
                time.sleep(wait_interval)
                elapsed_time += wait_interval
            
            return {
                'success': False,
                'instance_id': instance_id,
                'command_id': command_id,
                'status': 'timeout',
                'error': f'Validation timed out after {max_wait_time} seconds'
            }
            
        except Exception as e:
            return {
                'success': False,
                'instance_id': instance_id,
                'error': str(e)
            }


def main():
    """Main deployment function."""
    parser = argparse.ArgumentParser(description='Deploy RDS Latency Measurement Application')
    parser.add_argument('--instance-id', required=True, help='EC2 instance ID to deploy to')
    parser.add_argument('--region', default='ap-northeast-1', help='AWS region')
    parser.add_argument('--timeout', type=int, default=300, help='Deployment timeout in seconds')
    parser.add_argument('--validate', action='store_true', help='Run validation after deployment')
    parser.add_argument('--verbose', '-v', action='store_true', help='Enable verbose logging')
    
    args = parser.parse_args()
    
    # Set up logging
    log_level = logging.INFO if args.verbose else logging.WARNING
    logging.basicConfig(
        level=log_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    logger = logging.getLogger(__name__)
    
    try:
        # Initialize deployer
        deployer = MeasurementAppDeployer(region=args.region)
        
        # Deploy application
        logger.info(f"Starting deployment to instance {args.instance_id}")
        result = deployer.deploy_to_instance(args.instance_id, timeout=args.timeout)
        
        # Print deployment results
        print("\\n" + "="*60)
        print("MEASUREMENT APPLICATION DEPLOYMENT RESULTS")
        print("="*60)
        print(f"Instance ID: {result['instance_id']}")
        print(f"Success: {'✅ YES' if result['success'] else '❌ NO'}")
        
        if result['success']:
            print(f"Files Deployed: {result.get('files_deployed', 'Unknown')}")
            print(f"Execution Time: {result.get('execution_time', 0):.1f}s")
            print(f"Command ID: {result.get('command_id', 'Unknown')}")
        else:
            print(f"Error: {result.get('error', 'Unknown error')}")
            if result.get('stderr'):
                print(f"Stderr: {result['stderr']}")
        
        # Run validation if requested
        if args.validate and result['success']:
            print("\\n" + "-"*60)
            print("RUNNING DEPLOYMENT VALIDATION")
            print("-"*60)
            
            validation_result = deployer.validate_deployment(args.instance_id)
            
            print(f"Validation: {'✅ PASS' if validation_result['success'] else '❌ FAIL'}")
            
            if validation_result['success']:
                print("Validation Output:")
                print(validation_result.get('stdout', 'No output'))
            else:
                print(f"Validation Error: {validation_result.get('error', 'Unknown error')}")
                if validation_result.get('stderr'):
                    print(f"Validation Stderr: {validation_result['stderr']}")
        
        print("="*60)
        
        # Save results to file
        results_file = f'/tmp/deployment-results-{args.instance_id}.json'
        try:
            with open(results_file, 'w') as f:
                json.dump(result, f, indent=2, default=str)
            print(f"\\nDetailed results saved to: {results_file}")
        except Exception as e:
            logger.error(f"Failed to save results: {e}")
        
        # Exit with appropriate code
        sys.exit(0 if result['success'] else 1)
        
    except Exception as e:
        logger.error(f"Deployment failed: {e}")
        print(f"\\n❌ Deployment failed: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()