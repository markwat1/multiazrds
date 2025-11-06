#!/usr/bin/env python3
"""
テストオーケストレーター
RDS遅延測定テストの全体制御、並列実行、結果統合を行う
"""

import os
import sys
import json
import logging
import asyncio
import concurrent.futures
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import asdict

from database_connector import DatabaseConnector
from latency_measurer import LatencyMeasurer, CycleMeasurement, MeasurementValidator
from results_manager import ResultsManager, ResultsValidator

class TestOrchestrator:
    """RDS遅延測定テストの全体制御を行うクラス"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.logger = logging.getLogger(__name__)
        
        # コンポーネントの初期化
        self.db_connector = DatabaseConnector(region=config['region'])
        self.latency_measurer = LatencyMeasurer(self.db_connector)
        self.results_manager = ResultsManager(
            s3_bucket_name=config['s3_bucket_name'],
            region=config['region']
        )
        
        # バリデーター
        self.measurement_validator = MeasurementValidator()
        self.results_validator = ResultsValidator()
        
        # テスト状態
        self.test_start_time: Optional[datetime] = None
        self.test_end_time: Optional[datetime] = None
        self.rds_endpoints: List[Dict[str, str]] = []
        
    def initialize_connections(self) -> bool:
        """RDSインスタンスへの接続を初期化"""
        self.logger.info("Initializing database connections...")
        
        try:
            # RDSエンドポイント情報を取得
            self.rds_endpoints = [
                {
                    'endpoint': self.config['rds_instance_1_endpoint'],
                    'az': self.config['availability_zones'][0],
                    'pool_key': f"rds1_{self.config['rds_instance_1_endpoint']}"
                },
                {
                    'endpoint': self.config['rds_instance_2_endpoint'],
                    'az': self.config['availability_zones'][1],
                    'pool_key': f"rds2_{self.config['rds_instance_2_endpoint']}"
                }
            ]
            
            # 各RDSインスタンスに対して接続プールを作成
            for rds_info in self.rds_endpoints:
                pool_key = self.db_connector.create_connection_pool(
                    endpoint=rds_info['endpoint'],
                    database=self.config.get('database_name', 'latencytest')
                )
                rds_info['pool_key'] = pool_key
                
                # 接続テスト
                if not self.db_connector.test_connection(pool_key):
                    self.logger.error(f"Connection test failed for {rds_info['endpoint']}")
                    return False
                
                self.logger.info(f"Connection established to {rds_info['endpoint']} ({rds_info['az']})")
            
            # 接続のウォームアップ
            for rds_info in self.rds_endpoints:
                self.latency_measurer.warm_up_connection(
                    rds_info['pool_key'], 
                    self.config['test_query']
                )
            
            self.logger.info("All database connections initialized successfully")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to initialize connections: {e}")
            return False
    
    def run_single_az_test(self, rds_info: Dict[str, str], cycles: int) -> List[CycleMeasurement]:
        """単一AZに対するテストを実行"""
        ec2_az = self.config['availability_zones'][0]  # EC2は常にap-northeast-1c
        
        if rds_info['az'] == ec2_az:
            az_combination = "same_az"
        else:
            az_combination = "different_az"
        
        self.logger.info(f"Starting test for {az_combination} ({rds_info['endpoint']})")
        
        cycle_results = []
        
        for cycle_num in range(1, cycles + 1):
            try:
                cycle_result = self.latency_measurer.run_measurement_cycle(
                    pool_key=rds_info['pool_key'],
                    query=self.config['test_query'],
                    iterations=self.config['measurements_per_cycle'],
                    az_combination=az_combination,
                    cycle_number=cycle_num
                )
                
                # 結果の妥当性を検証
                if self.measurement_validator.validate_cycle(cycle_result):
                    cycle_results.append(cycle_result)
                else:
                    self.logger.warning(f"Cycle {cycle_num} failed validation")
                
                # プログレス表示
                if cycle_num % 10 == 0:
                    self.logger.info(f"Completed {cycle_num}/{cycles} cycles for {az_combination}")
                
            except Exception as e:
                self.logger.error(f"Error in cycle {cycle_num} for {az_combination}: {e}")
                continue
        
        self.logger.info(f"Completed {len(cycle_results)}/{cycles} cycles for {az_combination}")
        return cycle_results
    
    def run_parallel_tests(self, cycles: int) -> Dict[str, List[CycleMeasurement]]:
        """両方のRDSインスタンスに対して並列でテストを実行"""
        self.logger.info(f"Starting parallel tests with {cycles} cycles each")
        
        results = {}
        
        # ThreadPoolExecutorを使用して並列実行
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            # 各RDSインスタンスに対してテストを開始
            future_to_rds = {
                executor.submit(self.run_single_az_test, rds_info, cycles): rds_info
                for rds_info in self.rds_endpoints
            }
            
            # 結果を収集
            for future in concurrent.futures.as_completed(future_to_rds):
                rds_info = future_to_rds[future]
                try:
                    cycle_results = future.get()
                    
                    ec2_az = self.config['availability_zones'][0]
                    az_combination = "same_az" if rds_info['az'] == ec2_az else "different_az"
                    
                    results[az_combination] = cycle_results
                    
                except Exception as e:
                    self.logger.error(f"Test failed for {rds_info['endpoint']}: {e}")
                    results[f"error_{rds_info['az']}"] = []
        
        return results
    
    def run_full_test(self, cycles: Optional[int] = None) -> Dict[str, Any]:
        """完全なテストを実行"""
        if cycles is None:
            cycles = self.config['measurement_cycles']
        
        self.test_start_time = datetime.now(timezone.utc)
        self.logger.info(f"Starting full RDS latency test at {self.test_start_time.isoformat()}")
        
        try:
            # 接続初期化
            if not self.initialize_connections():
                raise Exception("Failed to initialize database connections")
            
            # 並列テスト実行
            test_results = self.run_parallel_tests(cycles)
            
            # 統計計算
            overall_stats = {}
            all_cycles = []
            
            for az_combination, cycle_results in test_results.items():
                if cycle_results and not az_combination.startswith('error_'):
                    stats = self.latency_measurer.calculate_overall_statistics(cycle_results)
                    overall_stats[az_combination] = stats
                    all_cycles.extend(cycle_results)
            
            self.test_end_time = datetime.now(timezone.utc)
            
            # 結果の保存
            save_results = self.save_test_results(all_cycles, overall_stats)
            
            # テスト完了ログ
            duration = (self.test_end_time - self.test_start_time).total_seconds()
            self.logger.info(f"Test completed in {duration:.1f} seconds")
            
            return {
                'success': True,
                'test_duration_seconds': duration,
                'cycles_completed': len(all_cycles),
                'overall_statistics': overall_stats,
                'saved_files': save_results
            }
            
        except Exception as e:
            self.test_end_time = datetime.now(timezone.utc)
            self.logger.error(f"Test failed: {e}")
            return {
                'success': False,
                'error': str(e),
                'test_duration_seconds': (self.test_end_time - self.test_start_time).total_seconds() if self.test_start_time else 0
            }
        
        finally:
            self.cleanup_resources()
    
    def save_test_results(self, cycles: List[CycleMeasurement], 
                         overall_stats: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """テスト結果を保存"""
        self.logger.info("Saving test results...")
        
        saved_files = {}
        timestamp = self.test_start_time or datetime.now(timezone.utc)
        
        # テストメタデータの作成
        test_metadata = self.results_manager.create_test_metadata(
            self.config, self.test_start_time, self.test_end_time
        )
        
        try:
            # 詳細結果のCSV保存
            detailed_csv = self.results_manager.format_to_csv(cycles, test_metadata)
            
            if self.results_validator.validate_csv_data(detailed_csv):
                detailed_filename = self.results_manager.generate_filename("detailed", timestamp)
                detailed_results = self.results_manager.upload_with_backup(
                    detailed_csv, detailed_filename, test_metadata
                )
                saved_files['detailed'] = detailed_results
            
            # サマリー結果のCSV保存
            summary_csv = self.results_manager.format_summary_to_csv(overall_stats, test_metadata)
            summary_filename = self.results_manager.generate_filename("summary", timestamp)
            summary_results = self.results_manager.upload_with_backup(
                summary_csv, summary_filename, test_metadata
            )
            saved_files['summary'] = summary_results
            
            # JSON レポートの保存
            json_report = self.results_manager.generate_json_report(
                cycles, overall_stats, test_metadata
            )
            json_filename = self.results_manager.generate_filename("report", timestamp).replace('.csv', '.json')
            json_results = self.results_manager.upload_with_backup(
                json_report, json_filename, test_metadata
            )
            saved_files['json_report'] = json_results
            
            self.logger.info("All test results saved successfully")
            
        except Exception as e:
            self.logger.error(f"Failed to save test results: {e}")
            saved_files['error'] = str(e)
        
        return saved_files
    
    def cleanup_resources(self):
        """リソースのクリーンアップ"""
        self.logger.info("Cleaning up resources...")
        
        try:
            self.db_connector.close_all_pools()
            self.logger.info("Database connections closed")
        except Exception as e:
            self.logger.error(f"Error during cleanup: {e}")
    
    def get_test_status(self) -> Dict[str, Any]:
        """現在のテスト状態を取得"""
        return {
            'test_running': self.test_start_time is not None and self.test_end_time is None,
            'test_start_time': self.test_start_time.isoformat() if self.test_start_time else None,
            'test_end_time': self.test_end_time.isoformat() if self.test_end_time else None,
            'rds_endpoints_count': len(self.rds_endpoints),
            'config': self.config
        }


def load_config_from_environment() -> Dict[str, Any]:
    """環境変数から設定を読み込み"""
    return {
        'region': os.getenv('AWS_DEFAULT_REGION', 'ap-northeast-1'),
        'availability_zones': ['ap-northeast-1c', 'ap-northeast-1d'],
        'measurement_cycles': int(os.getenv('MEASUREMENT_CYCLES', '100')),
        'measurements_per_cycle': int(os.getenv('MEASUREMENTS_PER_CYCLE', '10')),
        'test_query': os.getenv('TEST_QUERY', 'SELECT 1;'),
        'database_name': os.getenv('DATABASE_NAME', 'latencytest'),
        's3_bucket_name': os.getenv('S3_BUCKET_NAME', ''),
        'rds_instance_1_endpoint': os.getenv('RDS_INSTANCE_1_ENDPOINT', ''),
        'rds_instance_2_endpoint': os.getenv('RDS_INSTANCE_2_ENDPOINT', ''),
        'instance_type': os.getenv('INSTANCE_TYPE', 't3.micro'),
        'db_instance_class': os.getenv('DB_INSTANCE_CLASS', 'db.t3.micro')
    }


def setup_logging(log_level: str = 'INFO') -> None:
    """ログ設定"""
    log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    
    # コンソール出力
    logging.basicConfig(
        level=getattr(logging, log_level.upper()),
        format=log_format,
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler('/var/log/latency-test/test_orchestrator.log')
        ]
    )


def main():
    """メイン実行関数"""
    setup_logging()
    logger = logging.getLogger(__name__)
    
    try:
        # 設定読み込み
        config = load_config_from_environment()
        
        # 必須設定の確認
        required_configs = ['s3_bucket_name', 'rds_instance_1_endpoint', 'rds_instance_2_endpoint']
        for key in required_configs:
            if not config.get(key):
                raise ValueError(f"Required configuration missing: {key}")
        
        logger.info("Starting RDS Latency Test Orchestrator")
        logger.info(f"Configuration: {json.dumps(config, indent=2)}")
        
        # テスト実行
        orchestrator = TestOrchestrator(config)
        results = orchestrator.run_full_test()
        
        if results['success']:
            logger.info("Test completed successfully")
            logger.info(f"Results: {json.dumps(results, indent=2)}")
            sys.exit(0)
        else:
            logger.error("Test failed")
            logger.error(f"Error: {results.get('error', 'Unknown error')}")
            sys.exit(1)
            
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()