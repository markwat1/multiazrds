#!/bin/bash

# Copy measurement application to EC2 instance
# This script copies the Python measurement application files to the EC2 instance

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

# Copy files using Session Manager
copy_files() {
    local instance_id=$1
    
    print_status "Copying measurement application files..."
    
    # Create individual files on the EC2 instance
    copy_single_file $instance_id "database_connector.py" "src/measurement-app/database_connector.py"
    copy_single_file $instance_id "latency_measurer.py" "src/measurement-app/latency_measurer.py"
    copy_single_file $instance_id "results_manager.py" "src/measurement-app/results_manager.py"
    copy_single_file $instance_id "test_orchestrator.py" "src/measurement-app/test_orchestrator.py"
    
    # Set permissions
    aws ssm send-command \
        --instance-ids $instance_id \
        --document-name "AWS-RunShellScript" \
        --parameters 'commands=["sudo chmod +x /opt/latency-test/*.py","sudo chown -R ec2-user:ec2-user /opt/latency-test"]' \
        --output text > /dev/null
    
    print_success "Files copied to EC2 instance"
}

# Copy a single file
copy_single_file() {
    local instance_id=$1
    local target_filename=$2
    local source_file=$3
    
    print_status "Copying $target_filename..."
    
    # Create the file content as a base64 encoded string to avoid shell escaping issues
    local file_content=$(base64 -w 0 "$source_file")
    
    aws ssm send-command \
        --instance-ids $instance_id \
        --document-name "AWS-RunShellScript" \
        --parameters "commands=[\"sudo mkdir -p /opt/latency-test\",\"echo '$file_content' | base64 -d | sudo tee /opt/latency-test/$target_filename > /dev/null\"]" \
        --output text > /dev/null
    
    sleep 2  # Wait a bit between file copies
}

# Verify files on instance
verify_files() {
    local instance_id=$1
    
    print_status "Verifying files on instance..."
    
    local command_id=$(aws ssm send-command \
        --instance-ids $instance_id \
        --document-name "AWS-RunShellScript" \
        --parameters 'commands=["ls -la /opt/latency-test/"]' \
        --query 'Command.CommandId' \
        --output text)
    
    # Wait for command to complete
    sleep 5
    
    local output=$(aws ssm get-command-invocation \
        --command-id $command_id \
        --instance-id $instance_id \
        --query 'StandardOutputContent' \
        --output text 2>/dev/null || echo "")
    
    if [[ $output == *"test_orchestrator.py"* ]]; then
        print_success "Files verified on instance"
        echo "Files on instance:"
        echo "$output"
    else
        print_error "File verification failed"
        exit 1
    fi
}

# Main function
main() {
    echo "========================================"
    echo "  Copy Measurement App to EC2 Instance "
    echo "========================================"
    echo ""
    
    local instance_id=$(get_instance_id)
    print_status "Found EC2 instance: $instance_id"
    
    check_instance_status $instance_id
    copy_files $instance_id
    verify_files $instance_id
    
    echo ""
    print_success "Measurement application deployed successfully!"
    echo ""
    echo "To run the test:"
    echo "1. Connect to the instance: aws ssm start-session --target $instance_id"
    echo "2. Run the test: sudo -u ec2-user /opt/latency-test/run_test.sh"
    echo ""
}

main