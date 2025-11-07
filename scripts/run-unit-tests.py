#!/usr/bin/env python3
"""
Unit test runner for RDS latency measurement application.
This script runs all unit tests and handles missing dependencies gracefully.
"""

import sys
import os
import subprocess
import unittest
import logging
from pathlib import Path


def check_dependencies():
    """Check if required dependencies are available."""
    missing_deps = []
    
    try:
        import boto3
    except ImportError:
        missing_deps.append('boto3')
    
    try:
        import psycopg2
    except ImportError:
        missing_deps.append('psycopg2-binary')
    
    try:
        import requests
    except ImportError:
        missing_deps.append('requests')
    
    return missing_deps


def install_dependencies(deps):
    """Install missing dependencies."""
    if not deps:
        return True
    
    print(f"Installing missing dependencies: {', '.join(deps)}")
    try:
        subprocess.check_call([
            sys.executable, '-m', 'pip', 'install', '--user'
        ] + deps)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Failed to install dependencies: {e}")
        return False


def discover_and_run_tests(test_dir, pattern='test_*.py', verbosity=2):
    """Discover and run unit tests."""
    # Add the measurement app to the path
    measurement_app_path = Path(__file__).parent.parent / 'src' / 'measurement-app'
    sys.path.insert(0, str(measurement_app_path))
    
    # Discover tests
    loader = unittest.TestLoader()
    start_dir = str(test_dir)
    suite = loader.discover(start_dir, pattern=pattern)
    
    # Run tests
    runner = unittest.TextTestRunner(verbosity=verbosity, buffer=True)
    result = runner.run(suite)
    
    return result.wasSuccessful(), len(result.failures), len(result.errors)


def main():
    """Main test runner function."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Run RDS Latency Test Unit Tests')
    parser.add_argument('--install-deps', action='store_true', 
                       help='Install missing dependencies automatically')
    parser.add_argument('--pattern', default='test_*.py',
                       help='Test file pattern (default: test_*.py)')
    parser.add_argument('--verbose', '-v', action='store_true',
                       help='Verbose output')
    parser.add_argument('--test-dir', default='test/unit',
                       help='Test directory (default: test/unit)')
    
    args = parser.parse_args()
    
    # Set up logging
    log_level = logging.INFO if args.verbose else logging.WARNING
    logging.basicConfig(level=log_level)
    
    print("RDS Latency Test - Unit Test Runner")
    print("=" * 50)
    
    # Check dependencies
    missing_deps = check_dependencies()
    
    if missing_deps:
        print(f"Missing dependencies: {', '.join(missing_deps)}")
        
        if args.install_deps:
            if not install_dependencies(missing_deps):
                print("Failed to install dependencies. Exiting.")
                sys.exit(1)
            print("Dependencies installed successfully.")
        else:
            print("Use --install-deps to install missing dependencies automatically.")
            print("Or install manually with:")
            print(f"  pip install {' '.join(missing_deps)}")
            sys.exit(1)
    
    # Check test directory
    test_dir = Path(args.test_dir)
    if not test_dir.exists():
        print(f"Test directory not found: {test_dir}")
        sys.exit(1)
    
    # Run tests
    print(f"\\nRunning tests from: {test_dir}")
    print(f"Test pattern: {args.pattern}")
    print("-" * 50)
    
    try:
        success, failures, errors = discover_and_run_tests(
            test_dir, 
            pattern=args.pattern,
            verbosity=2 if args.verbose else 1
        )
        
        print("-" * 50)
        
        if success:
            print("✅ All tests passed!")
            sys.exit(0)
        else:
            print(f"❌ Tests failed: {failures} failures, {errors} errors")
            sys.exit(1)
            
    except Exception as e:
        print(f"Error running tests: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()