#!/usr/bin/env python3
"""
Unit tests for database connector module.
"""

import unittest
from unittest.mock import Mock, patch, MagicMock
import sys
import os
from pathlib import Path

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent.parent / 'src' / 'measurement-app'))

from database_connector import DatabaseConnector
import psycopg2
from botocore.exceptions import ClientError


class TestDatabaseConnector(unittest.TestCase):
    """Test cases for DatabaseConnector class."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.test_config = {
            'host': 'test-rds-endpoint.amazonaws.com',
            'database': 'latencytest',
            'username': 'testuser',
            'password': 'testpass',
            'port': 5432
        }
        
    @patch('database_connector.boto3.client')
    def test_get_db_credentials_success(self, mock_boto_client):
        """Test successful database credentials retrieval."""
        # Mock Secrets Manager client
        mock_secrets = Mock()
        mock_boto_client.return_value = mock_secrets
        
        mock_secrets.get_secret_value.return_value = {
            'SecretString': '{"username": "testuser", "password": "testpass"}'
        }
        
        connector = DatabaseConnector()
        credentials = connector.get_db_credentials('test-secret')
        
        self.assertEqual(credentials['username'], 'testuser')
        self.assertEqual(credentials['password'], 'testpass')
        mock_secrets.get_secret_value.assert_called_once_with(SecretId='test-secret')
    
    @patch('database_connector.boto3.client')
    def test_get_db_credentials_client_error(self, mock_boto_client):
        """Test database credentials retrieval with client error."""
        # Mock Secrets Manager client
        mock_secrets = Mock()
        mock_boto_client.return_value = mock_secrets
        
        error_response = {
            'Error': {
                'Code': 'ResourceNotFoundException',
                'Message': 'Secret not found'
            }
        }
        mock_secrets.get_secret_value.side_effect = ClientError(error_response, 'GetSecretValue')
        
        connector = DatabaseConnector()
        
        with self.assertRaises(Exception) as context:
            connector.get_db_credentials('non-existent-secret')
        
        self.assertIn('ResourceNotFoundException', str(context.exception))
    
    @patch('database_connector.psycopg2.connect')
    def test_connect_success(self, mock_connect):
        """Test successful database connection."""
        # Mock database connection
        mock_conn = Mock()
        mock_connect.return_value = mock_conn
        
        connector = DatabaseConnector()
        result = connector.connect(
            host=self.test_config['host'],
            database=self.test_config['database'],
            username=self.test_config['username'],
            password=self.test_config['password'],
            port=self.test_config['port']
        )
        
        self.assertTrue(result['success'])
        self.assertEqual(result['connection'], mock_conn)
        self.assertIsNone(result['error'])
        
        mock_connect.assert_called_once_with(
            host=self.test_config['host'],
            database=self.test_config['database'],
            user=self.test_config['username'],
            password=self.test_config['password'],
            port=self.test_config['port'],
            connect_timeout=30
        )
    
    @patch('database_connector.psycopg2.connect')
    def test_connect_failure(self, mock_connect):
        """Test database connection failure."""
        # Mock connection failure
        mock_connect.side_effect = psycopg2.OperationalError("Connection failed")
        
        connector = DatabaseConnector()
        result = connector.connect(
            host=self.test_config['host'],
            database=self.test_config['database'],
            username=self.test_config['username'],
            password=self.test_config['password']
        )
        
        self.assertFalse(result['success'])
        self.assertIsNone(result['connection'])
        self.assertIn('Connection failed', result['error'])
    
    def test_execute_query_success(self):
        """Test successful query execution."""
        # Mock connection and cursor
        mock_conn = Mock()
        mock_cursor = Mock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchall.return_value = [(1, 'test')]
        
        connector = DatabaseConnector()
        result = connector.execute_query(mock_conn, "SELECT 1, 'test'")
        
        self.assertTrue(result['success'])
        self.assertEqual(result['rows'], [(1, 'test')])
        self.assertIsNone(result['error'])
        
        mock_cursor.execute.assert_called_once_with("SELECT 1, 'test'")
        mock_cursor.fetchall.assert_called_once()
        mock_cursor.close.assert_called_once()
    
    def test_execute_query_failure(self):
        """Test query execution failure."""
        # Mock connection and cursor with error
        mock_conn = Mock()
        mock_cursor = Mock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.execute.side_effect = psycopg2.Error("Query failed")
        
        connector = DatabaseConnector()
        result = connector.execute_query(mock_conn, "INVALID SQL")
        
        self.assertFalse(result['success'])
        self.assertIsNone(result['rows'])
        self.assertIn('Query failed', result['error'])
        mock_cursor.close.assert_called_once()
    
    def test_close_connection(self):
        """Test connection closing."""
        # Mock connection
        mock_conn = Mock()
        
        connector = DatabaseConnector()
        connector.close_connection(mock_conn)
        
        mock_conn.close.assert_called_once()
    
    def test_close_connection_with_error(self):
        """Test connection closing with error."""
        # Mock connection that raises error on close
        mock_conn = Mock()
        mock_conn.close.side_effect = Exception("Close failed")
        
        connector = DatabaseConnector()
        # Should not raise exception
        connector.close_connection(mock_conn)
    
    @patch('database_connector.boto3.client')
    @patch('database_connector.psycopg2.connect')
    def test_connect_with_secret_success(self, mock_connect, mock_boto_client):
        """Test successful connection using secret."""
        # Mock Secrets Manager
        mock_secrets = Mock()
        mock_boto_client.return_value = mock_secrets
        mock_secrets.get_secret_value.return_value = {
            'SecretString': '{"username": "testuser", "password": "testpass"}'
        }
        
        # Mock database connection
        mock_conn = Mock()
        mock_connect.return_value = mock_conn
        
        connector = DatabaseConnector()
        result = connector.connect_with_secret(
            host=self.test_config['host'],
            database=self.test_config['database'],
            secret_name='test-secret'
        )
        
        self.assertTrue(result['success'])
        self.assertEqual(result['connection'], mock_conn)
        
        mock_connect.assert_called_once_with(
            host=self.test_config['host'],
            database=self.test_config['database'],
            user='testuser',
            password='testpass',
            port=5432,
            connect_timeout=30
        )
    
    @patch('database_connector.boto3.client')
    def test_connect_with_secret_credentials_failure(self, mock_boto_client):
        """Test connection with secret when credentials retrieval fails."""
        # Mock Secrets Manager failure
        mock_secrets = Mock()
        mock_boto_client.return_value = mock_secrets
        mock_secrets.get_secret_value.side_effect = Exception("Secret not found")
        
        connector = DatabaseConnector()
        result = connector.connect_with_secret(
            host=self.test_config['host'],
            database=self.test_config['database'],
            secret_name='non-existent-secret'
        )
        
        self.assertFalse(result['success'])
        self.assertIsNone(result['connection'])
        self.assertIn('Secret not found', result['error'])
    
    def test_test_connection_success(self):
        """Test connection testing with successful query."""
        # Mock connection and cursor
        mock_conn = Mock()
        mock_cursor = Mock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (1,)
        
        connector = DatabaseConnector()
        result = connector.test_connection(mock_conn)
        
        self.assertTrue(result['success'])
        self.assertEqual(result['result'], 1)
        self.assertIsNone(result['error'])
        
        mock_cursor.execute.assert_called_once_with("SELECT 1")
        mock_cursor.fetchone.assert_called_once()
        mock_cursor.close.assert_called_once()
    
    def test_test_connection_failure(self):
        """Test connection testing with query failure."""
        # Mock connection and cursor with error
        mock_conn = Mock()
        mock_cursor = Mock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.execute.side_effect = psycopg2.Error("Connection test failed")
        
        connector = DatabaseConnector()
        result = connector.test_connection(mock_conn)
        
        self.assertFalse(result['success'])
        self.assertIsNone(result['result'])
        self.assertIn('Connection test failed', result['error'])
        mock_cursor.close.assert_called_once()


if __name__ == '__main__':
    # Set up logging for tests
    import logging
    logging.basicConfig(level=logging.WARNING)
    
    # Run tests
    unittest.main(verbosity=2)