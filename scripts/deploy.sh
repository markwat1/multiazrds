#!/bin/bash

# RDS Latency Test - Deployment Script
# This script deploys the entire CDK infrastructure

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

# Check if AWS CLI is configured
check_aws_config() {
    print_status "Checking AWS configuration..."
    
    if ! aws sts get-caller-identity > /dev/null 2>&1; then
        print_error "AWS CLI is not configured or credentials are invalid"
        print_error "Please run 'aws configure' to set up your credentials"
        exit 1
    fi
    
    local account_id=$(aws sts get-caller-identity --query Account --output text)
    local region=$(aws configure get region)
    
    print_success "AWS configured - Account: $account_id, Region: $region"
}

# Check if CDK is installed
check_cdk() {
    print_status "Checking CDK installation..."
    
    if ! command -v cdk &> /dev/null; then
        print_error "CDK is not installed"
        print_error "Please install CDK: npm install -g aws-cdk"
        exit 1
    fi
    
    local cdk_version=$(cdk --version)
    print_success "CDK installed: $cdk_version"
}

# Install dependencies
install_dependencies() {
    print_status "Installing dependencies..."
    
    if [ ! -d "node_modules" ]; then
        npm install
    else
        print_status "Dependencies already installed"
    fi
    
    print_success "Dependencies ready"
}

# Build the project
build_project() {
    print_status "Building TypeScript project..."
    
    npm run build
    
    print_success "Build completed"
}

# Bootstrap CDK (if needed)
bootstrap_cdk() {
    print_status "Checking CDK bootstrap status..."
    
    local account_id=$(aws sts get-caller-identity --query Account --output text)
    local region=$(aws configure get region || echo "ap-northeast-1")
    
    # Check if bootstrap stack exists
    if aws cloudformation describe-stacks --stack-name CDKToolkit --region $region > /dev/null 2>&1; then
        print_success "CDK already bootstrapped"
    else
        print_status "Bootstrapping CDK..."
        cdk bootstrap aws://$account_id/$region
        print_success "CDK bootstrap completed"
    fi
}

# Deploy stacks
deploy_stacks() {
    print_status "Deploying CDK stacks..."
    
    # Deploy all stacks
    cdk deploy --all --require-approval never
    
    print_success "All stacks deployed successfully"
}

# Get stack outputs
get_outputs() {
    print_status "Retrieving stack outputs..."
    
    echo ""
    echo "=== Stack Outputs ==="
    
    # Network Stack outputs
    echo ""
    echo "Network Stack:"
    aws cloudformation describe-stacks \
        --stack-name RdsLatencyTestNetworkStack \
        --query 'Stacks[0].Outputs[*].[OutputKey,OutputValue]' \
        --output table 2>/dev/null || print_warning "Network stack outputs not available"
    
    # Storage Stack outputs
    echo ""
    echo "Storage Stack:"
    aws cloudformation describe-stacks \
        --stack-name RdsLatencyTestStorageStack \
        --query 'Stacks[0].Outputs[*].[OutputKey,OutputValue]' \
        --output table 2>/dev/null || print_warning "Storage stack outputs not available"
    
    # Database Stack outputs
    echo ""
    echo "Database Stack:"
    aws cloudformation describe-stacks \
        --stack-name RdsLatencyTestDatabaseStack \
        --query 'Stacks[0].Outputs[*].[OutputKey,OutputValue]' \
        --output table 2>/dev/null || print_warning "Database stack outputs not available"
    
    # Compute Stack outputs
    echo ""
    echo "Compute Stack:"
    aws cloudformation describe-stacks \
        --stack-name RdsLatencyTestComputeStack \
        --query 'Stacks[0].Outputs[*].[OutputKey,OutputValue]' \
        --output table 2>/dev/null || print_warning "Compute stack outputs not available"
}

# Main deployment function
main() {
    echo "========================================="
    echo "  RDS Latency Test - Deployment Script  "
    echo "========================================="
    echo ""
    
    # Pre-deployment checks
    check_aws_config
    check_cdk
    
    # Build and deploy
    install_dependencies
    build_project
    bootstrap_cdk
    deploy_stacks
    
    # Post-deployment
    get_outputs
    
    echo ""
    print_success "Deployment completed successfully!"
    echo ""
    echo "Next steps:"
    echo "1. Wait for RDS instances to be available (5-10 minutes)"
    echo "2. Connect to EC2 instance using Session Manager"
    echo "3. Run the latency test: python3 /opt/latency-test/test_orchestrator.py"
    echo ""
}

# Handle script arguments
case "${1:-deploy}" in
    "deploy")
        main
        ;;
    "outputs")
        get_outputs
        ;;
    "check")
        check_aws_config
        check_cdk
        ;;
    *)
        echo "Usage: $0 [deploy|outputs|check]"
        echo "  deploy  - Full deployment (default)"
        echo "  outputs - Show stack outputs only"
        echo "  check   - Check prerequisites only"
        exit 1
        ;;
esac