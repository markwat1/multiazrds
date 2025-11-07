#!/usr/bin/env python3
"""
Unit tests for results manager module.
"""

import unittest
from unittest.mock import Mock, patch, MagicMock, mock_open
import sys
import json
import csv
import io
from pathlib import Path
from datetime import datetime

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent.parent / 'src' / 'measurement-app'))

from results_manager import ResultsManager
from botocore.exceptions import ClientError


class TestResultsManager(unittest.TestCase):
    """Test cases for ResultsManager class."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.manager = ResultsManager()
        self.test_results = [
            {
                'timestamp': '2023-01-01T12:00:00Z',
                'az_combination': 'same_az',
                'cycle_number': 1,
                'measurement_number': 1,
                'query_time_ms': 123.45,
                'average_cycle_time_ms': 125.0
            },
            {
                'timestamp': '2023-01-01T12:00:01Z',
                'az_combination': 'different_az',
                'cycle_number': 1,
                'measurement_number': 1,
                'query_time_ms': 234.56,
                'average_cycle_time_ms': 240.0
            }
        ]
    
    def test_init(self):
        """Test ResultsManager initialization."""
        manager = ResultsManager(region='us-west-2')
        self.assertEqual(manager.region, 'us-west-2')
    
    def test_format_to_csv_success(self):
        """Test successful CSV formatting."""
        csv_content = self.manager.format_to_csv(self.test_results)
        
        # Parse the CSV content
        csv_reader = csv.DictReader(io.StringIO(csv_content))
        rows = list(csv_reader)
        
        self.assertEqual(len(rows), 2)
        
        # Check first row
        self.assertEqual(rows[0]['timestamp'], '2023-01-01T12:00:00Z')
        self.assertEqual(rows[0]['az_combination'], 'same_az')
        self.assertEqual(rows[0]['cycle_number'], '1')
        self.assertEqual(rows[0]['measurement_number'], '1')
        self.assertEqual(rows[0]['query_time_ms'], '123.45')
        self.assertEqual(rows[0]['average_cycle_time_ms'], '125.0')
        
        # Check second row
        self.assertEqual(rows[1]['az_combination'], 'different_az')
        self.assertEqual(rows[1]['query_time_ms'], '234.56')
    
    def test_format_to_csv_empty_results(self):
        """Test CSV formatting with empty results."""
        csv_content = self.manager.format_to_csv([])
        
        # Should contain only headers
        lines = csv_content.strip().split('\\n')
        self.assertEqual(len(lines), 1)
        self.assertIn('timestamp', lines[0])
        self.assertIn('az_combination', lines[0])
    
    def test_format_to_csv_missing_fields(self):
        """Test CSV formatting with missing fields."""
        incomplete_results = [
            {
                'timestamp': '2023-01-01T12:00:00Z',
                'az_combination': 'same_az',
                # Missing other fields
            }
        ]
        
        csv_content = self.manager.format_to_csv(incomplete_results)
        
        # Should still work, with empty values for missing fields
        csv_reader = csv.DictReader(io.StringIO(csv_content))
        rows = list(csv_reader)
        
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['timestamp'], '2023-01-01T12:00:00Z')
        self.assertEqual(rows[0]['az_combination'], 'same_az')
        self.assertEqual(rows[0]['cycle_number'], '')  # Missing field
    
    def test_generate_filename_with_timestamp(self):
        """Test filename generation with specific timestamp."""
        timestamp = datetime(2023, 1, 1, 12, 0, 0)
        filename = self.manager.generate_filename(timestamp=timestamp)
        
        self.assertIn('latency-test-results', filename)
        self.assertIn('20230101_120000', filename)
        self.assertTrue(filename.endswith('.csv'))
    
    def test_generate_filename_without_timestamp(self):
        """Test filename generation without timestamp (uses current time)."""
        filename = self.manager.generate_filename()
        
        self.assertIn('latency-test-results', filename)
        self.assertTrue(filename.endswith('.csv'))
        # Should contain a timestamp pattern
        self.assertRegex(filename, r'\\d{8}_\\d{6}')
    
    def test_generate_filename_with_prefix(self):
        """Test filename generation with custom prefix."""
        filename = self.manager.generate_filename(prefix='custom-test')
        
        self.assertIn('custom-test', filename)
        self.assertTrue(filename.endswith('.csv'))
    
    @patch('results_manager.boto3.client')
    def test_upload_to_s3_success(self, mock_boto_client):
        """Test successful S3 upload."""
        # Mock S3 client
        mock_s3 = Mock()
        mock_boto_client.return_value = mock_s3
        
        csv_data = "timestamp,value\\n2023-01-01,123"
        bucket_name = "test-bucket"
        filename = "test-results.csv"
        
        result = self.manager.upload_to_s3(csv_data, bucket_name, filename)
        
        self.assertTrue(result['success'])
        self.assertEqual(result['bucket'], bucket_name)
        self.assertEqual(result['key'], filename)
        self.assertIsNone(result['error'])
        
        # Verify S3 put_object was called correctly
        mock_s3.put_object.assert_called_once_with(
            Bucket=bucket_name,
            Key=filename,
            Body=csv_data,
            ContentType='text/csv'
        )
    
    @patch('results_manager.boto3.client')
    def test_upload_to_s3_client_error(self, mock_boto_client):
        """Test S3 upload with client error."""
        # Mock S3 client with error
        mock_s3 = Mock()
        mock_boto_client.return_value = mock_s3
        
        error_response = {
            'Error': {
                'Code': 'NoSuchBucket',
                'Message': 'The specified bucket does not exist'
            }
        }
        mock_s3.put_object.side_effect = ClientError(error_response, 'PutObject')
        
        csv_data = "test,data"
        bucket_name = "non-existent-bucket"
        filename = "test.csv"
        
        result = self.manager.upload_to_s3(csv_data, bucket_name, filename)
        
        self.assertFalse(result['success'])
        self.assertEqual(result['bucket'], bucket_name)
        self.assertEqual(result['key'], filename)
        self.assertIn('NoSuchBucket', result['error'])
    
    @patch('results_manager.boto3.client')
    def test_upload_to_s3_generic_error(self, mock_boto_client):
        """Test S3 upload with generic error."""
        # Mock S3 client with generic error
        mock_s3 = Mock()
        mock_boto_client.return_value = mock_s3
        mock_s3.put_object.side_effect = Exception("Network error")
        
        csv_data = "test,data"
        bucket_name = "test-bucket"
        filename = "test.csv"
        
        result = self.manager.upload_to_s3(csv_data, bucket_name, filename)
        
        self.assertFalse(result['success'])
        self.assertIn('Network error', result['error'])
    
    @patch('builtins.open', new_callable=mock_open)
    def test_save_to_local_file_success(self, mock_file):
        """Test successful local file saving."""
        csv_data = "timestamp,value\\n2023-01-01,123"
        filepath = "/tmp/test-results.csv"
        
        result = self.manager.save_to_local_file(csv_data, filepath)
        
        self.assertTrue(result['success'])
        self.assertEqual(result['filepath'], filepath)
        self.assertIsNone(result['error'])
        
        # Verify file was opened and written correctly
        mock_file.assert_called_once_with(filepath, 'w', encoding='utf-8')
        mock_file().write.assert_called_once_with(csv_data)
    
    @patch('builtins.open', side_effect=IOError("Permission denied"))
    def test_save_to_local_file_error(self, mock_file):
        """Test local file saving with error."""
        csv_data = "test,data"
        filepath = "/invalid/path/test.csv"
        
        result = self.manager.save_to_local_file(csv_data, filepath)
        
        self.assertFalse(result['success'])
        self.assertEqual(result['filepath'], filepath)
        self.assertIn('Permission denied', result['error'])
    
    @patch.object(ResultsManager, 'format_to_csv')
    @patch.object(ResultsManager, 'upload_to_s3')
    @patch.object(ResultsManager, 'save_to_local_file')
    @patch.object(ResultsManager, 'generate_filename')
    def test_save_results_success(self, mock_generate_filename, mock_save_local, 
                                 mock_upload_s3, mock_format_csv):
        """Test successful results saving to both S3 and local file."""
        # Mock method returns
        mock_generate_filename.return_value = 'test-results-20230101_120000.csv'
        mock_format_csv.return_value = 'csv,data\\ntest,123'
        mock_upload_s3.return_value = {'success': True, 'bucket': 'test-bucket', 'key': 'test.csv'}
        mock_save_local.return_value = {'success': True, 'filepath': '/tmp/test.csv'}
        
        result = self.manager.save_results(
            self.test_results,
            s3_bucket='test-bucket',
            local_path='/tmp'
        )
        
        self.assertTrue(result['success'])
        self.assertTrue(result['s3_upload']['success'])
        self.assertTrue(result['local_save']['success'])
        self.assertEqual(result['filename'], 'test-results-20230101_120000.csv')
        
        # Verify all methods were called
        mock_format_csv.assert_called_once_with(self.test_results)
        mock_upload_s3.assert_called_once()
        mock_save_local.assert_called_once()
    
    @patch.object(ResultsManager, 'format_to_csv')
    @patch.object(ResultsManager, 'upload_to_s3')
    def test_save_results_s3_only(self, mock_upload_s3, mock_format_csv):
        """Test results saving to S3 only."""
        mock_format_csv.return_value = 'csv,data'
        mock_upload_s3.return_value = {'success': True, 'bucket': 'test-bucket'}
        
        result = self.manager.save_results(
            self.test_results,
            s3_bucket='test-bucket'
            # No local_path specified
        )
        
        self.assertTrue(result['success'])
        self.assertTrue(result['s3_upload']['success'])
        self.assertIsNone(result['local_save'])
        
        mock_upload_s3.assert_called_once()
    
    @patch.object(ResultsManager, 'format_to_csv')
    @patch.object(ResultsManager, 'save_to_local_file')
    def test_save_results_local_only(self, mock_save_local, mock_format_csv):
        """Test results saving to local file only."""
        mock_format_csv.return_value = 'csv,data'
        mock_save_local.return_value = {'success': True, 'filepath': '/tmp/test.csv'}
        
        result = self.manager.save_results(
            self.test_results,
            local_path='/tmp'
            # No s3_bucket specified
        )
        
        self.assertTrue(result['success'])
        self.assertIsNone(result['s3_upload'])
        self.assertTrue(result['local_save']['success'])
        
        mock_save_local.assert_called_once()
    
    @patch.object(ResultsManager, 'format_to_csv')
    def test_save_results_no_destination(self, mock_format_csv):
        """Test results saving with no destination specified."""
        mock_format_csv.return_value = 'csv,data'
        
        result = self.manager.save_results(self.test_results)
        
        self.assertFalse(result['success'])
        self.assertIn('No destination specified', result['error'])
        self.assertIsNone(result['s3_upload'])
        self.assertIsNone(result['local_save'])
    
    @patch.object(ResultsManager, 'format_to_csv')
    @patch.object(ResultsManager, 'upload_to_s3')
    def test_save_results_s3_failure(self, mock_upload_s3, mock_format_csv):
        """Test results saving with S3 failure."""
        mock_format_csv.return_value = 'csv,data'
        mock_upload_s3.return_value = {'success': False, 'error': 'S3 upload failed'}
        
        result = self.manager.save_results(
            self.test_results,
            s3_bucket='test-bucket'
        )
        
        self.assertFalse(result['success'])
        self.assertFalse(result['s3_upload']['success'])
        self.assertIn('S3 upload failed', result['s3_upload']['error'])
    
    def test_validate_results_data_success(self):
        """Test successful results data validation."""
        valid_results = [
            {
                'timestamp': '2023-01-01T12:00:00Z',
                'az_combination': 'same_az',
                'query_time_ms': 123.45
            }
        ]
        
        is_valid, error = self.manager.validate_results_data(valid_results)
        
        self.assertTrue(is_valid)
        self.assertIsNone(error)
    
    def test_validate_results_data_empty(self):
        """Test results data validation with empty data."""
        is_valid, error = self.manager.validate_results_data([])
        
        self.assertFalse(is_valid)
        self.assertIn('empty', error)
    
    def test_validate_results_data_invalid_type(self):
        """Test results data validation with invalid type."""
        is_valid, error = self.manager.validate_results_data("not a list")
        
        self.assertFalse(is_valid)
        self.assertIn('must be a list', error)
    
    def test_validate_results_data_missing_fields(self):
        """Test results data validation with missing required fields."""
        invalid_results = [
            {
                'timestamp': '2023-01-01T12:00:00Z',
                # Missing az_combination and query_time_ms
            }
        ]
        
        is_valid, error = self.manager.validate_results_data(invalid_results)
        
        self.assertFalse(is_valid)
        self.assertIn('missing required field', error)
    
    def test_create_summary_statistics(self):
        """Test summary statistics creation."""
        results_with_stats = [
            {'az_combination': 'same_az', 'query_time_ms': 100.0},
            {'az_combination': 'same_az', 'query_time_ms': 200.0},
            {'az_combination': 'different_az', 'query_time_ms': 300.0},
            {'az_combination': 'different_az', 'query_time_ms': 400.0},
        ]
        
        summary = self.manager.create_summary_statistics(results_with_stats)
        
        self.assertEqual(summary['total_measurements'], 4)
        self.assertEqual(summary['az_combinations']['same_az']['count'], 2)
        self.assertEqual(summary['az_combinations']['same_az']['average_ms'], 150.0)
        self.assertEqual(summary['az_combinations']['different_az']['count'], 2)
        self.assertEqual(summary['az_combinations']['different_az']['average_ms'], 350.0)
        self.assertEqual(summary['overall_average_ms'], 250.0)
        self.assertEqual(summary['overall_min_ms'], 100.0)
        self.assertEqual(summary['overall_max_ms'], 400.0)


if __name__ == '__main__':
    # Set up logging for tests
    import logging
    logging.basicConfig(level=logging.WARNING)
    
    # Run tests
    unittest.main(verbosity=2)