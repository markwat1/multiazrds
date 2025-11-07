#!/usr/bin/env python3
"""
Unit tests for SSM validator module.
"""

import unittest
from unittest.mock import Mock, patch, MagicMock
import sys
import os
from pathlib import Path

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent.parent / 'src' / 'measurement-app'))

from ssm_validator import SSMValidator
from botocore.exceptions import ClientError, NoCredentialsError


class TestSSMValidator(unittest.TestCase):
    """Test cases for SSMValidator class."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.validator = SSMValidator(region='us-east-1')
        self.test_instance_id = 'i-1234567890abcdef0'
    
    @patch('boto3.client')
    def test_init(self, mock_boto_client):
        """Test SSMValidator initialization."""
        validator = SSMValidator(region='us-west-2')
        self.assertEqual(validator.region, 'us-west-2')
        mock_boto_client.assert_called_with('ssm', region_name='us-west-2')
    
    @patch('boto3.client')
    def test_verify_ssm_connection_success(self, mock_boto_client):
        """Test successful SSM connection verification."""
        # Mock SSM client response
        mock_ssm = Mock()
        mock_boto_client.return_value = mock_ssm
        
        mock_ssm.describe_instance_information.return_value = {
            'InstanceInformationList': [{
                'InstanceId': self.test_instance_id,
                'PingStatus': 'Online',
                'LastPingDateTime': '2023-01-01T12:00:00Z',
                'AgentVersion': '3.1.1732.0',
                'PlatformType': 'Linux',
                'PlatformName': 'Amazon Linux'
            }]
        }
        
        validator = SSMValidator()
        result = validator.verify_ssm_connection(self.test_instance_id)
        
        self.assertTrue(result['success'])
        self.assertEqual(result['instance_id'], self.test_instance_id)
        self.assertEqual(result['status'], 'Online')
        self.assertEqual(result['agent_version'], '3.1.1732.0')
        self.assertIsNone(result['error'])
    
    @patch('boto3.client')
    def test_verify_ssm_connection_offline(self, mock_boto_client):
        """Test SSM connection verification for offline instance."""
        # Mock SSM client response
        mock_ssm = Mock()
        mock_boto_client.return_value = mock_ssm
        
        mock_ssm.describe_instance_information.return_value = {
            'InstanceInformationList': [{
                'InstanceId': self.test_instance_id,
                'PingStatus': 'ConnectionLost',
                'LastPingDateTime': '2023-01-01T12:00:00Z',
                'AgentVersion': '3.1.1732.0',
                'PlatformType': 'Linux',
                'PlatformName': 'Amazon Linux'
            }]
        }
        
        validator = SSMValidator()
        result = validator.verify_ssm_connection(self.test_instance_id)
        
        self.assertFalse(result['success'])
        self.assertEqual(result['instance_id'], self.test_instance_id)
        self.assertEqual(result['status'], 'ConnectionLost')
        self.assertIn('ConnectionLost', result['error'])
    
    @patch('boto3.client')
    def test_verify_ssm_connection_not_found(self, mock_boto_client):
        """Test SSM connection verification for non-existent instance."""
        # Mock SSM client response
        mock_ssm = Mock()
        mock_boto_client.return_value = mock_ssm
        
        mock_ssm.describe_instance_information.return_value = {
            'InstanceInformationList': []
        }
        
        validator = SSMValidator()
        result = validator.verify_ssm_connection(self.test_instance_id)
        
        self.assertFalse(result['success'])
        self.assertEqual(result['instance_id'], self.test_instance_id)
        self.assertEqual(result['status'], 'not_found')
        self.assertIn('not found', result['error'])
    
    @patch('boto3.client')
    def test_verify_ssm_connection_no_credentials(self, mock_boto_client):
        """Test SSM connection verification with no credentials."""
        # Mock SSM client to raise NoCredentialsError
        mock_ssm = Mock()
        mock_boto_client.return_value = mock_ssm
        
        mock_ssm.describe_instance_information.side_effect = NoCredentialsError()
        
        validator = SSMValidator()
        result = validator.verify_ssm_connection(self.test_instance_id)
        
        self.assertFalse(result['success'])
        self.assertEqual(result['status'], 'credentials_error')
        self.assertIn('credentials', result['error'])
    
    @patch('boto3.client')
    def test_verify_ssm_connection_client_error(self, mock_boto_client):
        """Test SSM connection verification with client error."""
        # Mock SSM client to raise ClientError
        mock_ssm = Mock()
        mock_boto_client.return_value = mock_ssm
        
        error_response = {
            'Error': {
                'Code': 'AccessDenied',
                'Message': 'User is not authorized to perform this action'
            }
        }
        mock_ssm.describe_instance_information.side_effect = ClientError(error_response, 'DescribeInstanceInformation')
        
        validator = SSMValidator()
        result = validator.verify_ssm_connection(self.test_instance_id)
        
        self.assertFalse(result['success'])
        self.assertEqual(result['status'], 'client_error')
        self.assertIn('AccessDenied', result['error'])
    
    @patch('boto3.client')
    @patch('time.sleep')  # Mock sleep to speed up tests
    def test_send_test_command_success(self, mock_sleep, mock_boto_client):
        """Test successful SSM command execution."""
        # Mock SSM client response
        mock_ssm = Mock()
        mock_boto_client.return_value = mock_ssm
        
        command_id = 'cmd-1234567890abcdef0'
        
        # Mock send_command response
        mock_ssm.send_command.return_value = {
            'Command': {'CommandId': command_id}
        }
        
        # Mock get_command_invocation response
        mock_ssm.get_command_invocation.return_value = {
            'Status': 'Success',
            'StandardOutputContent': 'SSM test successful\n',
            'StandardErrorContent': ''
        }
        
        validator = SSMValidator()
        result = validator.send_test_command(self.test_instance_id, 'echo "test"')
        
        self.assertTrue(result['success'])
        self.assertEqual(result['command_id'], command_id)
        self.assertEqual(result['instance_id'], self.test_instance_id)
        self.assertEqual(result['status'], 'Success')
        self.assertIn('SSM test successful', result['stdout'])
        self.assertIsNone(result['error'])
    
    @patch('boto3.client')
    @patch('time.sleep')
    def test_send_test_command_failed(self, mock_sleep, mock_boto_client):
        """Test failed SSM command execution."""
        # Mock SSM client response
        mock_ssm = Mock()
        mock_boto_client.return_value = mock_ssm
        
        command_id = 'cmd-1234567890abcdef0'
        
        # Mock send_command response
        mock_ssm.send_command.return_value = {
            'Command': {'CommandId': command_id}
        }
        
        # Mock get_command_invocation response
        mock_ssm.get_command_invocation.return_value = {
            'Status': 'Failed',
            'StandardOutputContent': '',
            'StandardErrorContent': 'Command not found\n'
        }
        
        validator = SSMValidator()
        result = validator.send_test_command(self.test_instance_id, 'invalid_command')
        
        self.assertFalse(result['success'])
        self.assertEqual(result['command_id'], command_id)
        self.assertEqual(result['status'], 'Failed')
        self.assertIn('Command not found', result['stderr'])
        self.assertIn('Failed', result['error'])
    
    @patch('boto3.client')
    def test_send_test_command_no_credentials(self, mock_boto_client):
        """Test SSM command execution with no credentials."""
        # Mock SSM client to raise NoCredentialsError
        mock_ssm = Mock()
        mock_boto_client.return_value = mock_ssm
        
        mock_ssm.send_command.side_effect = NoCredentialsError()
        
        validator = SSMValidator()
        result = validator.send_test_command(self.test_instance_id, 'echo "test"')
        
        self.assertFalse(result['success'])
        self.assertEqual(result['status'], 'credentials_error')
        self.assertIn('credentials', result['error'])
    
    @patch('requests.put')
    @patch('requests.get')
    def test_get_current_instance_id_success(self, mock_get, mock_put):
        """Test successful instance ID retrieval from metadata."""
        # Mock token request
        mock_put.return_value.status_code = 200
        mock_put.return_value.text = 'test-token'
        
        # Mock instance ID request
        mock_get.return_value.status_code = 200
        mock_get.return_value.text = self.test_instance_id
        
        validator = SSMValidator()
        instance_id = validator.get_current_instance_id()
        
        self.assertEqual(instance_id, self.test_instance_id)
    
    @patch('requests.put')
    def test_get_current_instance_id_failure(self, mock_put):
        """Test failed instance ID retrieval from metadata."""
        # Mock failed token request
        mock_put.side_effect = Exception("Connection failed")
        
        validator = SSMValidator()
        instance_id = validator.get_current_instance_id()
        
        self.assertIsNone(instance_id)
    
    @patch.object(SSMValidator, 'get_current_instance_id')
    @patch.object(SSMValidator, 'verify_ssm_connection')
    @patch.object(SSMValidator, 'send_test_command')
    def test_run_comprehensive_ssm_validation_success(self, mock_send_command, mock_verify_connection, mock_get_instance_id):
        """Test successful comprehensive SSM validation."""
        # Mock instance ID detection
        mock_get_instance_id.return_value = self.test_instance_id
        
        # Mock successful connection verification
        mock_verify_connection.return_value = {
            'success': True,
            'instance_id': self.test_instance_id,
            'status': 'Online'
        }
        
        # Mock successful command execution
        mock_send_command.return_value = {
            'success': True,
            'command_id': 'cmd-123',
            'status': 'Success'
        }
        
        validator = SSMValidator()
        result = validator.run_comprehensive_ssm_validation()
        
        self.assertTrue(result['success'])
        self.assertEqual(result['instance_id'], self.test_instance_id)
        self.assertTrue(result['connection_test']['success'])
        self.assertTrue(result['command_test']['success'])
    
    @patch.object(SSMValidator, 'get_current_instance_id')
    def test_run_comprehensive_ssm_validation_no_instance_id(self, mock_get_instance_id):
        """Test comprehensive SSM validation with no instance ID."""
        # Mock failed instance ID detection
        mock_get_instance_id.return_value = None
        
        validator = SSMValidator()
        result = validator.run_comprehensive_ssm_validation()
        
        self.assertFalse(result['success'])
        self.assertIsNone(result['instance_id'])
        self.assertIn('could not be auto-detected', result['overall_error'])
    
    @patch.object(SSMValidator, 'verify_ssm_connection')
    @patch.object(SSMValidator, 'send_test_command')
    def test_run_comprehensive_ssm_validation_connection_failure(self, mock_send_command, mock_verify_connection):
        """Test comprehensive SSM validation with connection failure."""
        # Mock failed connection verification
        mock_verify_connection.return_value = {
            'success': False,
            'instance_id': self.test_instance_id,
            'status': 'ConnectionLost',
            'error': 'Instance offline'
        }
        
        validator = SSMValidator()
        result = validator.run_comprehensive_ssm_validation(self.test_instance_id)
        
        self.assertFalse(result['success'])
        self.assertEqual(result['instance_id'], self.test_instance_id)
        self.assertFalse(result['connection_test']['success'])
        self.assertFalse(result['command_test']['success'])
        self.assertIn('Skipped due to connection failure', result['command_test']['error'])
        
        # Verify that send_test_command was not called
        mock_send_command.assert_not_called()


class TestSSMValidatorIntegration(unittest.TestCase):
    """Integration tests for SSMValidator (require AWS credentials)."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.validator = SSMValidator()
    
    @unittest.skipUnless(os.getenv('RUN_INTEGRATION_TESTS'), 'Integration tests disabled')
    def test_ssm_service_connectivity(self):
        """Test actual SSM service connectivity (integration test)."""
        # This test requires valid AWS credentials and will make actual API calls
        try:
            # Try to list SSM instances (should work even if no instances are registered)
            import boto3
            ssm_client = boto3.client('ssm', region_name='ap-northeast-1')
            response = ssm_client.describe_instance_information(MaxResults=5)
            
            # If we get here, SSM service is accessible
            self.assertIsInstance(response, dict)
            self.assertIn('InstanceInformationList', response)
            
        except Exception as e:
            self.fail(f"SSM service connectivity test failed: {e}")


if __name__ == '__main__':
    # Set up logging for tests
    import logging
    logging.basicConfig(level=logging.WARNING)
    
    # Run tests
    unittest.main(verbosity=2)