#!/usr/bin/env python3
"""
Script to set up cron jobs for automated RDS latency testing.
This script configures scheduled execution of the measurement application.
"""

import os
import sys
import json
import logging
import argparse
from pathlib import Path
from typing import Dict, Any

import boto3
from botocore.exceptions import ClientError

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent / 'src' / 'measurement-app'))

from ssm_validator import SSMValidator


class CronJobSetup:
    """Sets up cron jobs for automated RDS latency testing."""
    
    def __init__(self, region: str = 'ap-northeast-1'):
        """
        Initialize the cron job setup.
        
        Args:
            region: AWS region
        """
        self.region = region
        self.ssm_client = boto3.client('ssm', region_name=region)
        self.logger = logging.getLogger(__name__)
        self.ssm_validator = SSMValidator(region)
    
    def create_cron_setup_script(self, schedule: str = '0 */6 * * *', 
                                log_retention_days: int = 7) -> str:
        """
        Create a script to set up cron jobs on the EC2 instance.
        
        Args:
            schedule: Cron schedule expression (default: every 6 hours)
            log_retention_days: Number of days to retain log files
            
        Returns:
            Cron setup script content
        """
        script_lines = [
            '#!/bin/bash',
            'set -e',
            '',
            'echo "Setting up cron job for RDS latency testing..."',
            '',
            '# Ensure the measurement application is deployed',
            'if [ ! -f "/opt/latency-test/run_latency_test.sh" ]; then',
            '    echo "Error: Measurement application not found at /opt/latency-test/"',
            '    echo "Please deploy the measurement application first."',
            '    exit 1',
            'fi',
            '',
            '# Create log rotation script',
            'cat > /opt/latency-test/rotate_logs.sh << "EOF"',
            '#!/bin/bash',
            '# Rotate and clean up old log files',
            f'find /var/log/latency-test -name "*.log" -type f -mtime +{log_retention_days} -delete',
            'find /var/log/latency-test -name "*.json" -type f -mtime +{log_retention_days} -delete',
            'echo "Log rotation completed at $(date)"',
            'EOF',
            '',
            'chmod +x /opt/latency-test/rotate_logs.sh',
            '',
            '# Create wrapper script for cron execution',
            'cat > /opt/latency-test/cron_wrapper.sh << "EOF"',
            '#!/bin/bash',
            '',
            '# Set up environment for cron execution',
            'export PATH=/usr/local/bin:/usr/bin:/bin',
            'export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-1}',
            '',
            '# Source environment variables',
            'if [ -f /etc/environment ]; then',
            '    set -a',
            '    source /etc/environment',
            '    set +a',
            'fi',
            '',
            '# Create timestamped log file',
            'TIMESTAMP=$(date +"%Y%m%d_%H%M%S")',
            'LOG_FILE="/var/log/latency-test/cron_execution_${TIMESTAMP}.log"',
            '',
            '# Execute the latency test with logging',
            'echo "Starting RDS latency test at $(date)" >> "$LOG_FILE"',
            'echo "Environment variables:" >> "$LOG_FILE"',
            'env | grep -E "(AWS_|S3_|RDS_|DB_)" >> "$LOG_FILE" 2>/dev/null || true',
            'echo "---" >> "$LOG_FILE"',
            '',
            'cd /opt/latency-test',
            './run_latency_test.sh >> "$LOG_FILE" 2>&1',
            'EXIT_CODE=$?',
            '',
            'echo "Test completed at $(date) with exit code $EXIT_CODE" >> "$LOG_FILE"',
            '',
            '# Create a symlink to the latest log',
            'ln -sf "$LOG_FILE" /var/log/latency-test/latest_cron_execution.log',
            '',
            '# Rotate logs',
            './rotate_logs.sh >> /var/log/latency-test/log_rotation.log 2>&1',
            '',
            'exit $EXIT_CODE',
            'EOF',
            '',
            'chmod +x /opt/latency-test/cron_wrapper.sh',
            '',
            '# Set proper ownership',
            'chown -R ec2-user:ec2-user /opt/latency-test',
            'chown -R ec2-user:ec2-user /var/log/latency-test',
            '',
            '# Add cron job for ec2-user',
            'echo "Adding cron job for ec2-user..."',
            '',
            '# Create temporary cron file',
            'TEMP_CRON=$(mktemp)',
            '',
            '# Get existing cron jobs (if any)',
            'sudo -u ec2-user crontab -l > "$TEMP_CRON" 2>/dev/null || true',
            '',
            '# Remove any existing RDS latency test cron jobs',
            'grep -v "RDS latency test" "$TEMP_CRON" > "${TEMP_CRON}.new" || true',
            'mv "${TEMP_CRON}.new" "$TEMP_CRON"',
            '',
            '# Add new cron job',
            f'echo "# RDS latency test - runs {schedule}" >> "$TEMP_CRON"',
            f'echo "{schedule} /opt/latency-test/cron_wrapper.sh" >> "$TEMP_CRON"',
            '',
            '# Install the new cron job',
            'sudo -u ec2-user crontab "$TEMP_CRON"',
            '',
            '# Clean up',
            'rm -f "$TEMP_CRON"',
            '',
            '# Verify cron job installation',
            'echo "Installed cron jobs for ec2-user:"',
            'sudo -u ec2-user crontab -l',
            '',
            '# Ensure cron service is running',
            'systemctl enable crond',
            'systemctl start crond',
            'systemctl status crond --no-pager',
            '',
            'echo "Cron job setup completed successfully!"',
            f'echo "RDS latency tests will run on schedule: {schedule}"',
            'echo "Logs will be saved to: /var/log/latency-test/"',
            'echo "Latest log symlink: /var/log/latency-test/latest_cron_execution.log"',
            f'echo "Log retention: {log_retention_days} days"',
        ]
        
        return '\\n'.join(script_lines)
    
    def setup_cron_job(self, instance_id: str, schedule: str = '0 */6 * * *',
                      log_retention_days: int = 7, timeout: int = 120) -> Dict[str, Any]:
        """
        Set up cron job on a specific EC2 instance.
        
        Args:
            instance_id: EC2 instance ID
            schedule: Cron schedule expression
            log_retention_days: Number of days to retain log files
            timeout: Command timeout in seconds
            
        Returns:
            Setup result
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
            
            # Create cron setup script
            cron_script = self.create_cron_setup_script(schedule, log_retention_days)
            
            # Execute cron setup via SSM
            self.logger.info(f"Setting up cron job on instance {instance_id}")
            
            response = self.ssm_client.send_command(
                InstanceIds=[instance_id],
                DocumentName='AWS-RunShellScript',
                Parameters={'commands': [cron_script]},
                TimeoutSeconds=timeout,
                Comment=f'Setup cron job for RDS latency testing (schedule: {schedule})'
            )
            
            command_id = response['Command']['CommandId']
            
            # Wait for setup completion
            self.logger.info(f"Waiting for cron setup completion (Command ID: {command_id})")
            
            import time
            max_wait_time = timeout
            wait_interval = 3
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
                            'schedule': schedule,
                            'log_retention_days': log_retention_days,
                            'stdout': invocation_response.get('StandardOutputContent', ''),
                            'stderr': invocation_response.get('StandardErrorContent', ''),
                            'execution_time': elapsed_time,
                            'error': None if status == 'Success' else f'Cron setup failed with status: {status}'
                        }
                        
                        if result['success']:
                            self.logger.info(f"Cron job setup completed successfully on instance {instance_id}")
                        else:
                            self.logger.error(f"Cron job setup failed on instance {instance_id}: {status}")
                            
                        return result
                        
                except ClientError as e:
                    if e.response['Error']['Code'] == 'InvocationDoesNotExist':
                        # Command might still be running
                        pass
                    else:
                        raise e
                
                time.sleep(wait_interval)
                elapsed_time += wait_interval
            
            # Setup timed out
            return {
                'success': False,
                'instance_id': instance_id,
                'command_id': command_id,
                'status': 'timeout',
                'execution_time': elapsed_time,
                'error': f'Cron setup timed out after {max_wait_time} seconds'
            }
            
        except Exception as e:
            self.logger.error(f"Cron setup failed for instance {instance_id}: {e}")
            return {
                'success': False,
                'instance_id': instance_id,
                'error': str(e)
            }
    
    def remove_cron_job(self, instance_id: str, timeout: int = 60) -> Dict[str, Any]:
        """
        Remove the RDS latency test cron job from an EC2 instance.
        
        Args:
            instance_id: EC2 instance ID
            timeout: Command timeout in seconds
            
        Returns:
            Removal result
        """
        try:
            removal_script = '''#!/bin/bash
echo "Removing RDS latency test cron job..."

# Create temporary cron file
TEMP_CRON=$(mktemp)

# Get existing cron jobs and remove RDS latency test entries
sudo -u ec2-user crontab -l > "$TEMP_CRON" 2>/dev/null || true
grep -v "RDS latency test" "$TEMP_CRON" > "${TEMP_CRON}.new" || true
mv "${TEMP_CRON}.new" "$TEMP_CRON"

# Install the updated cron job
sudo -u ec2-user crontab "$TEMP_CRON"

# Clean up
rm -f "$TEMP_CRON"

echo "RDS latency test cron job removed successfully!"
echo "Remaining cron jobs for ec2-user:"
sudo -u ec2-user crontab -l || echo "No cron jobs remaining"
'''
            
            response = self.ssm_client.send_command(
                InstanceIds=[instance_id],
                DocumentName='AWS-RunShellScript',
                Parameters={'commands': [removal_script]},
                TimeoutSeconds=timeout,
                Comment='Remove RDS latency test cron job'
            )
            
            command_id = response['Command']['CommandId']
            
            # Wait for completion
            import time
            max_wait_time = timeout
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
                            'error': None if status == 'Success' else f'Cron removal failed with status: {status}'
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
                'error': f'Cron removal timed out after {max_wait_time} seconds'
            }
            
        except Exception as e:
            return {
                'success': False,
                'instance_id': instance_id,
                'error': str(e)
            }


def main():
    """Main cron setup function."""
    parser = argparse.ArgumentParser(description='Setup Cron Job for RDS Latency Testing')
    parser.add_argument('--instance-id', required=True, help='EC2 instance ID')
    parser.add_argument('--region', default='ap-northeast-1', help='AWS region')
    parser.add_argument('--schedule', default='0 */6 * * *', 
                       help='Cron schedule (default: every 6 hours)')
    parser.add_argument('--log-retention-days', type=int, default=7,
                       help='Log retention in days (default: 7)')
    parser.add_argument('--remove', action='store_true', help='Remove existing cron job')
    parser.add_argument('--timeout', type=int, default=120, help='Command timeout in seconds')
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
        # Initialize cron setup
        cron_setup = CronJobSetup(region=args.region)
        
        if args.remove:
            # Remove cron job
            logger.info(f"Removing cron job from instance {args.instance_id}")
            result = cron_setup.remove_cron_job(args.instance_id, timeout=args.timeout)
            operation = "REMOVAL"
        else:
            # Setup cron job
            logger.info(f"Setting up cron job on instance {args.instance_id}")
            result = cron_setup.setup_cron_job(
                args.instance_id, 
                schedule=args.schedule,
                log_retention_days=args.log_retention_days,
                timeout=args.timeout
            )
            operation = "SETUP"
        
        # Print results
        print("\\n" + "="*60)
        print(f"CRON JOB {operation} RESULTS")
        print("="*60)
        print(f"Instance ID: {result['instance_id']}")
        print(f"Success: {'✅ YES' if result['success'] else '❌ NO'}")
        
        if result['success']:
            if not args.remove:
                print(f"Schedule: {result.get('schedule', 'N/A')}")
                print(f"Log Retention: {result.get('log_retention_days', 'N/A')} days")
            print(f"Command ID: {result.get('command_id', 'Unknown')}")
            print(f"Execution Time: {result.get('execution_time', 0):.1f}s")
        else:
            print(f"Error: {result.get('error', 'Unknown error')}")
            if result.get('stderr'):
                print(f"Stderr: {result['stderr']}")
        
        print("="*60)
        
        # Save results to file
        results_file = f'/tmp/cron-{operation.lower()}-results-{args.instance_id}.json'
        try:
            with open(results_file, 'w') as f:
                json.dump(result, f, indent=2, default=str)
            print(f"\\nDetailed results saved to: {results_file}")
        except Exception as e:
            logger.error(f"Failed to save results: {e}")
        
        # Exit with appropriate code
        sys.exit(0 if result['success'] else 1)
        
    except Exception as e:
        logger.error(f"Cron job {operation.lower()} failed: {e}")
        print(f"\\n❌ Cron job {operation.lower()} failed: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()