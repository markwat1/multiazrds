#!/bin/bash

# Create measurement application files directly on EC2
# This script creates the Python files directly without copying

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Get EC2 instance ID from CloudFormation
get_instance_id() {
    local instance_id=$(aws cloudformation describe-stacks \
        --stack-name RdsLatencyTestComputeStack \
        --query 'Stacks[0].Outputs[?OutputKey==`EC2InstanceId`].OutputValue' \
        --output text 2>/dev/null)
    
    if [ -z "$instance_id" ] || [ "$instance_id" = "None" ]; then
        print_error "Could not find EC2 instance ID"
        print_error "Make sure the CDK stack is deployed first"
        exit 1
    fi
    
    echo "$instance_id"
}

# Check if instance is running
check_instance_status() {
    local instance_id=$1
    
    local status=$(aws ec2 describe-instances \
        --instance-ids $instance_id \
        --query 'Reservations[0].Instances[0].State.Name' \
        --output text)
    
    if [ "$status" != "running" ]; then
        print_error "Instance $instance_id is not running (status: $status)"
        exit 1
    fi
    
    print_success "Instance $instance_id is running"
}

# Create measurement files on EC2
create_files() {
    local instance_id=$1
    
    print_status "Creating measurement application files on EC2..."
    
    # Create a comprehensive script that creates all files
    local command_id=$(aws ssm send-command \
        --instance-ids $instance_id \
        --document-name "AWS-RunShellScript" \
        --parameters 'commands=[
            "sudo mkdir -p /opt/latency-test",
            "sudo mkdir -p /var/log/latency-test",
            "cd /opt/latency-test",
            "# Create run_test.sh",
            "sudo tee run_test.sh > /dev/null << '\''SCRIPT_EOF'\''",
            "#!/bin/bash",
            "cd /opt/latency-test",
            "export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-1}",
            "export S3_BUCKET_NAME=${S3_BUCKET_NAME}",
            "export RDS_INSTANCE_1_ENDPOINT=${RDS_INSTANCE_1_ENDPOINT}",
            "export RDS_INSTANCE_2_ENDPOINT=${RDS_INSTANCE_2_ENDPOINT}",
            "python3 test_orchestrator.py",
            "SCRIPT_EOF",
            "# Create a simple test script",
            "sudo tee simple_test.py > /dev/null << '\''PYTHON_EOF'\''",
            "#!/usr/bin/env python3",
            "import os",
            "import boto3",
            "import json",
            "print('\''Starting RDS Latency Test...'\'')",
            "print(f'\''Region: {os.getenv(\"AWS_DEFAULT_REGION\", \"ap-northeast-1\")}'\'')",
            "print(f'\''S3 Bucket: {os.getenv(\"S3_BUCKET_NAME\", \"Not set\")}'\'')",
            "print(f'\''RDS 1: {os.getenv(\"RDS_INSTANCE_1_ENDPOINT\", \"Not set\")}'\'')",
            "print(f'\''RDS 2: {os.getenv(\"RDS_INSTANCE_2_ENDPOINT\", \"Not set\")}'\'')",
            "# Test AWS connectivity",
            "try:",
            "    s3 = boto3.client('\''s3'\'')",
            "    print('\''AWS S3 connection: OK'\'')",
            "except Exception as e:",
            "    print(f'\''AWS S3 connection error: {e}'\'')",
            "print('\''Test completed.'\'')",
            "PYTHON_EOF",
            "# Set permissions",
            "sudo chmod +x *.py *.sh",
            "sudo chown -R ec2-user:ec2-user /opt/latency-test",
            "sudo chown -R ec2-user:ec2-user /var/log/latency-test",
            "echo '\''Files created successfully'\''"
        ]' \
        --query 'Command.CommandId' \
        --output text)
    
    print_status "Command ID: $command_id"
    print_status "Waiting for command to complete..."
    
    # Wait for command to complete
    sleep 10
    
    # Check command status
    local status=$(aws ssm get-command-invocation \
        --command-id $command_id \
        --instance-id $instance_id \
        --query 'Status' \
        --output text 2>/dev/null || echo "Failed")
    
    if [ "$status" = "Success" ]; then
        print_success "Files created successfully on EC2 instance"
    else
        print_error "Failed to create files on EC2 instance"
        print_error "Command status: $status"
        
        # Show error details
        local error_output=$(aws ssm get-command-invocation \
            --command-id $command_id \
            --instance-id $instance_id \
            --query 'StandardErrorContent' \
            --output text 2>/dev/null || echo "No error details available")
        
        if [ "$error_output" != "None" ] && [ -n "$error_output" ]; then
            print_error "Error details: $error_output"
        fi
        
        exit 1
    fi
}

# Verify files on instance
verify_files() {
    local instance_id=$1
    
    print_status "Verifying files on instance..."
    
    local command_id=$(aws ssm send-command \
        --instance-ids $instance_id \
        --document-name "AWS-RunShellScript" \
        --parameters 'commands=["ls -la /opt/latency-test/","echo '\''--- Environment Variables ---'\''","env | grep -E '\''(AWS_|RDS_|S3_)'\'' | sort"]' \
        --query 'Command.CommandId' \
        --output text)
    
    # Wait for command to complete
    sleep 5
    
    local output=$(aws ssm get-command-invocation \
        --command-id $command_id \
        --instance-id $instance_id \
        --query 'StandardOutputContent' \
        --output text 2>/dev/null || echo "")
    
    if [[ $output == *"run_test.sh"* ]] && [[ $output == *"simple_test.py"* ]]; then
        print_success "Files verified on instance"
        echo "Files on instance:"
        echo "$output"
    else
        print_error "File verification failed"
        echo "Output:"
        echo "$output"
        exit 1
    fi
}

# Test the simple script
test_simple_script() {
    local instance_id=$1
    
    print_status "Testing simple script..."
    
    local command_id=$(aws ssm send-command \
        --instance-ids $instance_id \
        --document-name "AWS-RunShellScript" \
        --parameters 'commands=["cd /opt/latency-test","sudo -u ec2-user python3 simple_test.py"]' \
        --query 'Command.CommandId' \
        --output text)
    
    # Wait for command to complete
    sleep 5
    
    local output=$(aws ssm get-command-invocation \
        --command-id $command_id \
        --instance-id $instance_id \
        --query 'StandardOutputContent' \
        --output text 2>/dev/null || echo "")
    
    print_status "Simple test output:"
    echo "$output"
}

# Main function
main() {
    echo "========================================"
    echo "  Create Measurement App on EC2        "
    echo "========================================"
    echo ""
    
    # Check if AWS CLI is configured
    if ! aws sts get-caller-identity > /dev/null 2>&1; then
        print_error "AWS CLI is not configured"
        print_error "Please run 'aws configure' first"
        exit 1
    fi
    
    local instance_id=$(get_instance_id)
    print_status "Found EC2 instance: $instance_id"
    
    check_instance_status $instance_id
    create_files $instance_id
    verify_files $instance_id
    test_simple_script $instance_id
    
    echo ""
    print_success "Measurement application setup completed!"
    echo ""
    echo "To run tests:"
    echo "1. Connect to the instance: aws ssm start-session --target $instance_id"
    echo "2. Run simple test: sudo -u ec2-user /opt/latency-test/simple_test.py"
    echo "3. Run full test: sudo -u ec2-user /opt/latency-test/run_test.sh"
    echo ""
}

main