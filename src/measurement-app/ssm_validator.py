#!/usr/bin/env python3
"""
SSM connection validation module for RDS latency test system.
Validates SSM agent connectivity and command execution capabilities.
"""

import boto3
import logging
import time
import json
from typing import Dict, Any, Optional
from botocore.exceptions import ClientError, NoCredentialsError


class SSMValidator:
    """Validates SSM connectivity and command execution capabilities."""
    
    def __init__(self, region: str = 'ap-northeast-1'):
        """
        Initialize the SSM validator.
        
        Args:
            region: AWS region for SSM client
        """
        self.region = region
        self.ssm_client = boto3.client('ssm', region_name=region)
        self.logger = logging.getLogger(__name__)
        
    def verify_ssm_connection(self, instance_id: str) -> Dict[str, Any]:
        """
        Verify SSM agent connection for a specific instance.
        
        Args:
            instance_id: EC2 instance ID to check
            
        Returns:
            Dict containing validation result and details
        """
        try:
            response = self.ssm_client.describe_instance_information(
                Filters=[
                    {'Key': 'InstanceIds', 'Values': [instance_id]}
                ]
            )
            
            instances = response.get('InstanceInformationList', [])
            
            if not instances:
                return {
                    'success': False,
                    'instance_id': instance_id,
                    'status': 'not_found',
                    'error': f'Instance {instance_id} not found in SSM'
                }
            
            instance_info = instances[0]
            ping_status = instance_info.get('PingStatus', 'Unknown')
            last_ping_time = instance_info.get('LastPingDateTime')
            
            # Handle last_ping_time - it might be a datetime object or string
            last_ping_formatted = None
            if last_ping_time:
                if hasattr(last_ping_time, 'isoformat'):
                    last_ping_formatted = last_ping_time.isoformat()
                else:
                    last_ping_formatted = str(last_ping_time)
            
            result = {
                'success': ping_status == 'Online',
                'instance_id': instance_id,
                'status': ping_status,
                'last_ping_time': last_ping_formatted,
                'agent_version': instance_info.get('AgentVersion'),
                'platform_type': instance_info.get('PlatformType'),
                'platform_name': instance_info.get('PlatformName'),
                'error': None if ping_status == 'Online' else f'Instance status: {ping_status}'
            }
            
            if result['success']:
                self.logger.info(f"SSM connection verified for instance {instance_id}")
            else:
                self.logger.warning(f"SSM connection failed for instance {instance_id}: {ping_status}")
                
            return result
            
        except NoCredentialsError:
            error_msg = "SSM connection verification failed: No AWS credentials found"
            self.logger.error(error_msg)
            return {
                'success': False,
                'instance_id': instance_id,
                'status': 'credentials_error',
                'error': error_msg
            }
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_msg = f"SSM connection verification failed: {error_code} - {e.response['Error']['Message']}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'instance_id': instance_id,
                'status': 'client_error',
                'error': error_msg
            }
            
        except Exception as e:
            error_msg = f"SSM connection verification failed: {str(e)}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'instance_id': instance_id,
                'status': 'unknown_error',
                'error': error_msg
            }
    
    def send_test_command(self, instance_id: str, command: str = 'echo "SSM test successful"') -> Dict[str, Any]:
        """
        Send a test command to the instance via SSM.
        
        Args:
            instance_id: EC2 instance ID
            command: Command to execute (default: echo test)
            
        Returns:
            Dict containing command execution result and details
        """
        try:
            # Send the command
            response = self.ssm_client.send_command(
                InstanceIds=[instance_id],
                DocumentName='AWS-RunShellScript',
                Parameters={'commands': [command]},
                TimeoutSeconds=30
            )
            
            command_id = response['Command']['CommandId']
            
            # Wait for command completion
            max_wait_time = 30  # seconds
            wait_interval = 2   # seconds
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
                            'command_id': command_id,
                            'instance_id': instance_id,
                            'status': status,
                            'stdout': invocation_response.get('StandardOutputContent', ''),
                            'stderr': invocation_response.get('StandardErrorContent', ''),
                            'execution_time': elapsed_time,
                            'error': None if status == 'Success' else f'Command failed with status: {status}'
                        }
                        
                        if result['success']:
                            self.logger.info(f"SSM command executed successfully on instance {instance_id}")
                        else:
                            self.logger.error(f"SSM command failed on instance {instance_id}: {status}")
                            
                        return result
                        
                except ClientError as e:
                    if e.response['Error']['Code'] == 'InvocationDoesNotExist':
                        # Command might still be running
                        pass
                    else:
                        raise e
                
                time.sleep(wait_interval)
                elapsed_time += wait_interval
            
            # Command timed out
            return {
                'success': False,
                'command_id': command_id,
                'instance_id': instance_id,
                'status': 'timeout',
                'stdout': '',
                'stderr': '',
                'execution_time': elapsed_time,
                'error': f'Command timed out after {max_wait_time} seconds'
            }
            
        except NoCredentialsError:
            error_msg = "SSM command execution failed: No AWS credentials found"
            self.logger.error(error_msg)
            return {
                'success': False,
                'command_id': None,
                'instance_id': instance_id,
                'status': 'credentials_error',
                'error': error_msg
            }
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_msg = f"SSM command execution failed: {error_code} - {e.response['Error']['Message']}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'command_id': None,
                'instance_id': instance_id,
                'status': 'client_error',
                'error': error_msg
            }
            
        except Exception as e:
            error_msg = f"SSM command execution failed: {str(e)}"
            self.logger.error(error_msg)
            return {
                'success': False,
                'command_id': None,
                'instance_id': instance_id,
                'status': 'unknown_error',
                'error': error_msg
            }
    
    def get_current_instance_id(self) -> Optional[str]:
        """
        Get the current EC2 instance ID from metadata service.
        
        Returns:
            Instance ID if running on EC2, None otherwise
        """
        try:
            import requests
            
            # Get instance metadata token
            token_response = requests.put(
                'http://169.254.169.254/latest/api/token',
                headers={'X-aws-ec2-metadata-token-ttl-seconds': '21600'},
                timeout=5
            )
            
            if token_response.status_code == 200:
                token = token_response.text
                
                # Get instance ID using the token
                instance_response = requests.get(
                    'http://169.254.169.254/latest/meta-data/instance-id',
                    headers={'X-aws-ec2-metadata-token': token},
                    timeout=5
                )
                
                if instance_response.status_code == 200:
                    return instance_response.text.strip()
                    
        except Exception as e:
            self.logger.warning(f"Could not retrieve instance ID from metadata: {e}")
            
        return None
    
    def run_comprehensive_ssm_validation(self, instance_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Run comprehensive SSM validation including connection and command execution.
        
        Args:
            instance_id: EC2 instance ID (auto-detected if not provided)
            
        Returns:
            Dict containing all validation results
        """
        if not instance_id:
            instance_id = self.get_current_instance_id()
            
        if not instance_id:
            return {
                'success': False,
                'instance_id': None,
                'connection_test': {'success': False, 'error': 'Could not determine instance ID'},
                'command_test': {'success': False, 'error': 'Could not determine instance ID'},
                'overall_error': 'Instance ID not provided and could not be auto-detected'
            }
        
        self.logger.info(f"Starting comprehensive SSM validation for instance {instance_id}")
        
        # Test SSM connection
        connection_result = self.verify_ssm_connection(instance_id)
        
        # Test command execution (only if connection is successful)
        if connection_result['success']:
            command_result = self.send_test_command(
                instance_id, 
                'echo "SSM validation test - $(date)"'
            )
        else:
            command_result = {
                'success': False,
                'error': 'Skipped due to connection failure'
            }
        
        overall_success = connection_result['success'] and command_result['success']
        
        result = {
            'success': overall_success,
            'instance_id': instance_id,
            'connection_test': connection_result,
            'command_test': command_result,
            'validation_timestamp': time.time()
        }
        
        if overall_success:
            self.logger.info(f"All SSM validations passed for instance {instance_id}")
        else:
            self.logger.error(f"SSM validation failed for instance {instance_id}")
        
        return result


def main():
    """Main function for standalone execution."""
    import sys
    import argparse
    
    # Set up logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    parser = argparse.ArgumentParser(description='SSM Connection Validator')
    parser.add_argument('--instance-id', help='EC2 instance ID to test')
    parser.add_argument('--region', default='ap-northeast-1', help='AWS region')
    parser.add_argument('--command', help='Custom command to execute')
    
    args = parser.parse_args()
    
    validator = SSMValidator(region=args.region)
    
    if args.command and args.instance_id:
        # Execute custom command
        result = validator.send_test_command(args.instance_id, args.command)
    else:
        # Run comprehensive validation
        result = validator.run_comprehensive_ssm_validation(args.instance_id)
    
    # Print results
    print(json.dumps(result, indent=2, default=str))
    
    # Exit with appropriate code
    sys.exit(0 if result['success'] else 1)


if __name__ == '__main__':
    main()