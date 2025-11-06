#!/bin/bash

# RDS Latency Test - Destruction Script
# This script destroys the entire CDK infrastructure

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Confirm destruction
confirm_destruction() {
    echo "========================================="
    echo "  RDS Latency Test - Destruction Script "
    echo "========================================="
    echo ""
    print_warning "This will destroy ALL resources created by the RDS Latency Test"
    print_warning "This action cannot be undone!"
    echo ""
    
    read -p "Are you sure you want to continue? (type 'yes' to confirm): " confirmation
    
    if [ "$confirmation" != "yes" ]; then
        print_status "Destruction cancelled"
        exit 0
    fi
}

# Check if stacks exist
check_stacks() {
    print_status "Checking existing stacks..."
    
    local stacks=(
        "RdsLatencyTestComputeStack"
        "RdsLatencyTestDatabaseStack"
        "RdsLatencyTestStorageStack"
        "RdsLatencyTestNetworkStack"
    )
    
    local existing_stacks=()
    
    for stack in "${stacks[@]}"; do
        if aws cloudformation describe-stacks --stack-name "$stack" > /dev/null 2>&1; then
            existing_stacks+=("$stack")
            print_status "Found stack: $stack"
        fi
    done
    
    if [ ${#existing_stacks[@]} -eq 0 ]; then
        print_warning "No stacks found to destroy"
        exit 0
    fi
    
    echo ""
    print_status "Found ${#existing_stacks[@]} stack(s) to destroy"
}

# Empty S3 bucket before destruction
empty_s3_bucket() {
    print_status "Checking for S3 bucket to empty..."
    
    local bucket_name=$(aws cloudformation describe-stacks \
        --stack-name RdsLatencyTestStorageStack \
        --query 'Stacks[0].Outputs[?OutputKey==`ResultsBucketName`].OutputValue' \
        --output text 2>/dev/null || echo "")
    
    if [ -n "$bucket_name" ] && [ "$bucket_name" != "None" ]; then
        print_status "Emptying S3 bucket: $bucket_name"
        
        # Delete all objects
        aws s3 rm s3://$bucket_name --recursive 2>/dev/null || print_warning "Could not empty bucket or bucket already empty"
        
        # Delete all versions (if versioning is enabled)
        aws s3api delete-objects \
            --bucket $bucket_name \
            --delete "$(aws s3api list-object-versions \
                --bucket $bucket_name \
                --query '{Objects: Versions[].{Key:Key,VersionId:VersionId}}' \
                --output json)" 2>/dev/null || true
        
        print_success "S3 bucket emptied"
    else
        print_status "No S3 bucket found or already empty"
    fi
}

# Destroy stacks
destroy_stacks() {
    print_status "Destroying CDK stacks..."
    
    # Destroy all stacks (CDK will handle the correct order)
    cdk destroy --all --force
    
    print_success "All stacks destroyed successfully"
}

# Clean up local files
cleanup_local() {
    print_status "Cleaning up local build files..."
    
    # Remove build artifacts
    if [ -d "lib" ]; then
        rm -rf lib
        print_status "Removed lib directory"
    fi
    
    if [ -d "cdk.out" ]; then
        rm -rf cdk.out
        print_status "Removed cdk.out directory"
    fi
    
    print_success "Local cleanup completed"
}

# Verify destruction
verify_destruction() {
    print_status "Verifying stack destruction..."
    
    local stacks=(
        "RdsLatencyTestComputeStack"
        "RdsLatencyTestDatabaseStack"
        "RdsLatencyTestStorageStack"
        "RdsLatencyTestNetworkStack"
    )
    
    local remaining_stacks=()
    
    for stack in "${stacks[@]}"; do
        if aws cloudformation describe-stacks --stack-name "$stack" > /dev/null 2>&1; then
            remaining_stacks+=("$stack")
        fi
    done
    
    if [ ${#remaining_stacks[@]} -eq 0 ]; then
        print_success "All stacks destroyed successfully"
    else
        print_warning "Some stacks may still be in deletion process:"
        for stack in "${remaining_stacks[@]}"; do
            echo "  - $stack"
        done
        print_status "Check AWS Console for deletion status"
    fi
}

# Main destruction function
main() {
    confirm_destruction
    check_stacks
    empty_s3_bucket
    destroy_stacks
    cleanup_local
    verify_destruction
    
    echo ""
    print_success "Destruction completed!"
    echo ""
    print_status "All AWS resources have been destroyed"
    print_status "You will no longer be charged for these resources"
    echo ""
}

# Handle script arguments
case "${1:-destroy}" in
    "destroy")
        main
        ;;
    "check")
        check_stacks
        ;;
    "empty-bucket")
        empty_s3_bucket
        ;;
    *)
        echo "Usage: $0 [destroy|check|empty-bucket]"
        echo "  destroy      - Full destruction (default)"
        echo "  check        - Check existing stacks only"
        echo "  empty-bucket - Empty S3 bucket only"
        exit 1
        ;;
esac