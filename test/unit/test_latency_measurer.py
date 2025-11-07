#!/usr/bin/env python3
"""
Unit tests for latency measurer module.
"""

import unittest
from unittest.mock import Mock, patch, MagicMock
import sys
import time
from pathlib import Path

# Add the measurement app to the path
sys.path.append(str(Path(__file__).parent.parent.parent / 'src' / 'measurement-app'))

from latency_measurer import LatencyMeasurer


class TestLatencyMeasurer(unittest.TestCase):
    """Test cases for LatencyMeasurer class."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.measurer = LatencyMeasurer()
        self.mock_connection = Mock()
    
    def test_init(self):
        """Test LatencyMeasurer initialization."""
        measurer = LatencyMeasurer()
        self.assertIsInstance(measurer, LatencyMeasurer)
    
    @patch('latency_measurer.time.time')
    def test_measure_query_time_success(self, mock_time):
        """Test successful query time measurement."""
        # Mock time progression
        mock_time.side_effect = [1000.0, 1000.5]  # 500ms execution time
        
        # Mock database connector
        mock_db_connector = Mock()
        mock_db_connector.execute_query.return_value = {
            'success': True,
            'rows': [(1,)],
            'error': None
        }
        
        result = self.measurer.measure_query_time(
            mock_db_connector, 
            self.mock_connection, 
            "SELECT 1"
        )
        
        self.assertTrue(result['success'])
        self.assertEqual(result['query_time_ms'], 500.0)
        self.assertEqual(result['rows'], [(1,)])
        self.assertIsNone(result['error'])
        
        mock_db_connector.execute_query.assert_called_once_with(
            self.mock_connection, 
            "SELECT 1"
        )
    
    def test_measure_query_time_failure(self):
        """Test query time measurement with database error."""
        # Mock database connector with error
        mock_db_connector = Mock()
        mock_db_connector.execute_query.return_value = {
            'success': False,
            'rows': None,
            'error': 'Database connection failed'
        }
        
        result = self.measurer.measure_query_time(
            mock_db_connector,
            self.mock_connection,
            "SELECT 1"
        )
        
        self.assertFalse(result['success'])
        self.assertIsNone(result['query_time_ms'])
        self.assertIsNone(result['rows'])
        self.assertIn('Database connection failed', result['error'])
    
    @patch.object(LatencyMeasurer, 'measure_query_time')
    def test_run_measurement_cycle_success(self, mock_measure):
        """Test successful measurement cycle."""
        # Mock individual measurements
        mock_measure.side_effect = [
            {'success': True, 'query_time_ms': 100.0, 'rows': [(1,)], 'error': None},
            {'success': True, 'query_time_ms': 150.0, 'rows': [(1,)], 'error': None},
            {'success': True, 'query_time_ms': 120.0, 'rows': [(1,)], 'error': None},
        ]
        
        mock_db_connector = Mock()
        
        result = self.measurer.run_measurement_cycle(
            mock_db_connector,
            self.mock_connection,
            "SELECT 1",
            iterations=3
        )
        
        self.assertTrue(result['success'])
        self.assertEqual(result['total_measurements'], 3)
        self.assertEqual(result['successful_measurements'], 3)
        self.assertEqual(result['failed_measurements'], 0)
        self.assertEqual(len(result['measurements']), 3)
        self.assertEqual(result['average_time_ms'], 123.33)  # (100+150+120)/3
        self.assertEqual(result['min_time_ms'], 100.0)
        self.assertEqual(result['max_time_ms'], 150.0)
        
        # Verify all measurements were called
        self.assertEqual(mock_measure.call_count, 3)
    
    @patch.object(LatencyMeasurer, 'measure_query_time')
    def test_run_measurement_cycle_with_failures(self, mock_measure):
        """Test measurement cycle with some failures."""
        # Mock measurements with some failures
        mock_measure.side_effect = [
            {'success': True, 'query_time_ms': 100.0, 'rows': [(1,)], 'error': None},
            {'success': False, 'query_time_ms': None, 'rows': None, 'error': 'Connection timeout'},
            {'success': True, 'query_time_ms': 120.0, 'rows': [(1,)], 'error': None},
        ]
        
        mock_db_connector = Mock()
        
        result = self.measurer.run_measurement_cycle(
            mock_db_connector,
            self.mock_connection,
            "SELECT 1",
            iterations=3
        )
        
        self.assertTrue(result['success'])  # Overall success if at least one measurement succeeds
        self.assertEqual(result['total_measurements'], 3)
        self.assertEqual(result['successful_measurements'], 2)
        self.assertEqual(result['failed_measurements'], 1)
        self.assertEqual(len(result['measurements']), 3)
        self.assertEqual(result['average_time_ms'], 110.0)  # (100+120)/2
        self.assertEqual(result['min_time_ms'], 100.0)
        self.assertEqual(result['max_time_ms'], 120.0)
    
    @patch.object(LatencyMeasurer, 'measure_query_time')
    def test_run_measurement_cycle_all_failures(self, mock_measure):
        """Test measurement cycle with all failures."""
        # Mock all measurements failing
        mock_measure.side_effect = [
            {'success': False, 'query_time_ms': None, 'rows': None, 'error': 'Connection failed'},
            {'success': False, 'query_time_ms': None, 'rows': None, 'error': 'Connection failed'},
        ]
        
        mock_db_connector = Mock()
        
        result = self.measurer.run_measurement_cycle(
            mock_db_connector,
            self.mock_connection,
            "SELECT 1",
            iterations=2
        )
        
        self.assertFalse(result['success'])
        self.assertEqual(result['total_measurements'], 2)
        self.assertEqual(result['successful_measurements'], 0)
        self.assertEqual(result['failed_measurements'], 2)
        self.assertEqual(len(result['measurements']), 2)
        self.assertIsNone(result['average_time_ms'])
        self.assertIsNone(result['min_time_ms'])
        self.assertIsNone(result['max_time_ms'])
    
    def test_calculate_statistics_success(self):
        """Test statistics calculation with valid measurements."""
        measurements = [
            {'success': True, 'query_time_ms': 100.0},
            {'success': True, 'query_time_ms': 200.0},
            {'success': True, 'query_time_ms': 150.0},
            {'success': False, 'query_time_ms': None},  # Should be ignored
        ]
        
        stats = self.measurer.calculate_statistics(measurements)
        
        self.assertEqual(stats['successful_measurements'], 3)
        self.assertEqual(stats['failed_measurements'], 1)
        self.assertEqual(stats['average_time_ms'], 150.0)  # (100+200+150)/3
        self.assertEqual(stats['min_time_ms'], 100.0)
        self.assertEqual(stats['max_time_ms'], 200.0)
        self.assertEqual(stats['median_time_ms'], 150.0)
        self.assertAlmostEqual(stats['std_dev_ms'], 40.82, places=2)  # Standard deviation
    
    def test_calculate_statistics_no_successful_measurements(self):
        """Test statistics calculation with no successful measurements."""
        measurements = [
            {'success': False, 'query_time_ms': None},
            {'success': False, 'query_time_ms': None},
        ]
        
        stats = self.measurer.calculate_statistics(measurements)
        
        self.assertEqual(stats['successful_measurements'], 0)
        self.assertEqual(stats['failed_measurements'], 2)
        self.assertIsNone(stats['average_time_ms'])
        self.assertIsNone(stats['min_time_ms'])
        self.assertIsNone(stats['max_time_ms'])
        self.assertIsNone(stats['median_time_ms'])
        self.assertIsNone(stats['std_dev_ms'])
    
    def test_calculate_statistics_single_measurement(self):
        """Test statistics calculation with single measurement."""
        measurements = [
            {'success': True, 'query_time_ms': 100.0},
        ]
        
        stats = self.measurer.calculate_statistics(measurements)
        
        self.assertEqual(stats['successful_measurements'], 1)
        self.assertEqual(stats['failed_measurements'], 0)
        self.assertEqual(stats['average_time_ms'], 100.0)
        self.assertEqual(stats['min_time_ms'], 100.0)
        self.assertEqual(stats['max_time_ms'], 100.0)
        self.assertEqual(stats['median_time_ms'], 100.0)
        self.assertEqual(stats['std_dev_ms'], 0.0)
    
    @patch.object(LatencyMeasurer, 'run_measurement_cycle')
    def test_run_multiple_cycles_success(self, mock_cycle):
        """Test running multiple measurement cycles."""
        # Mock cycle results
        mock_cycle.side_effect = [
            {
                'success': True,
                'measurements': [{'success': True, 'query_time_ms': 100.0}],
                'average_time_ms': 100.0,
                'cycle_number': 1
            },
            {
                'success': True,
                'measurements': [{'success': True, 'query_time_ms': 150.0}],
                'average_time_ms': 150.0,
                'cycle_number': 2
            }
        ]
        
        mock_db_connector = Mock()
        
        result = self.measurer.run_multiple_cycles(
            mock_db_connector,
            self.mock_connection,
            "SELECT 1",
            cycles=2,
            iterations_per_cycle=1
        )
        
        self.assertTrue(result['success'])
        self.assertEqual(result['total_cycles'], 2)
        self.assertEqual(result['successful_cycles'], 2)
        self.assertEqual(result['failed_cycles'], 0)
        self.assertEqual(len(result['cycle_results']), 2)
        self.assertEqual(result['overall_average_ms'], 125.0)  # (100+150)/2
        
        # Verify cycles were called correctly
        self.assertEqual(mock_cycle.call_count, 2)
    
    @patch.object(LatencyMeasurer, 'run_measurement_cycle')
    def test_run_multiple_cycles_with_failures(self, mock_cycle):
        """Test running multiple cycles with some failures."""
        # Mock cycle results with one failure
        mock_cycle.side_effect = [
            {
                'success': True,
                'measurements': [{'success': True, 'query_time_ms': 100.0}],
                'average_time_ms': 100.0,
                'cycle_number': 1
            },
            {
                'success': False,
                'measurements': [],
                'average_time_ms': None,
                'cycle_number': 2,
                'error': 'Cycle failed'
            }
        ]
        
        mock_db_connector = Mock()
        
        result = self.measurer.run_multiple_cycles(
            mock_db_connector,
            self.mock_connection,
            "SELECT 1",
            cycles=2,
            iterations_per_cycle=1
        )
        
        self.assertTrue(result['success'])  # Overall success if at least one cycle succeeds
        self.assertEqual(result['total_cycles'], 2)
        self.assertEqual(result['successful_cycles'], 1)
        self.assertEqual(result['failed_cycles'], 1)
        self.assertEqual(len(result['cycle_results']), 2)
        self.assertEqual(result['overall_average_ms'], 100.0)  # Only successful cycle
    
    def test_format_measurement_result(self):
        """Test measurement result formatting."""
        measurement = {
            'success': True,
            'query_time_ms': 123.456,
            'rows': [(1, 'test')],
            'timestamp': '2023-01-01T12:00:00Z'
        }
        
        formatted = self.measurer.format_measurement_result(measurement)
        
        self.assertEqual(formatted['success'], True)
        self.assertEqual(formatted['query_time_ms'], 123.46)  # Rounded to 2 decimal places
        self.assertEqual(formatted['row_count'], 2)
        self.assertEqual(formatted['timestamp'], '2023-01-01T12:00:00Z')
    
    def test_format_measurement_result_failure(self):
        """Test measurement result formatting for failed measurement."""
        measurement = {
            'success': False,
            'query_time_ms': None,
            'rows': None,
            'error': 'Connection failed',
            'timestamp': '2023-01-01T12:00:00Z'
        }
        
        formatted = self.measurer.format_measurement_result(measurement)
        
        self.assertEqual(formatted['success'], False)
        self.assertIsNone(formatted['query_time_ms'])
        self.assertEqual(formatted['row_count'], 0)
        self.assertEqual(formatted['error'], 'Connection failed')
        self.assertEqual(formatted['timestamp'], '2023-01-01T12:00:00Z')


if __name__ == '__main__':
    # Set up logging for tests
    import logging
    logging.basicConfig(level=logging.WARNING)
    
    # Run tests
    unittest.main(verbosity=2)