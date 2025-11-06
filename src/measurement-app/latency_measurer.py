#!/usr/bin/env python3
"""
遅延測定モジュール
RDSクエリの実行時間を測定し、統計情報を計算
"""

import time
import statistics
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from dataclasses import dataclass
from database_connector import DatabaseConnector, ConnectionRetryHandler

@dataclass
class MeasurementResult:
    """単一測定の結果"""
    timestamp: datetime
    query_time_ms: float
    success: bool
    error_message: Optional[str] = None

@dataclass
class CycleMeasurement:
    """測定サイクルの結果"""
    cycle_number: int
    az_combination: str
    measurements: List[MeasurementResult]
    average_time_ms: float
    min_time_ms: float
    max_time_ms: float
    std_deviation_ms: float
    success_rate: float

class LatencyMeasurer:
    """RDSクエリの遅延測定を行うクラス"""
    
    def __init__(self, db_connector: DatabaseConnector):
        self.db_connector = db_connector
        self.retry_handler = ConnectionRetryHandler(max_retries=3, retry_delay=0.5)
        self.logger = logging.getLogger(__name__)
        
    def measure_query_time(self, pool_key: str, query: str) -> MeasurementResult:
        """単一クエリの実行時間を測定"""
        start_time = time.perf_counter()
        timestamp = datetime.now(timezone.utc)
        
        try:
            # クエリ実行
            self.db_connector.execute_query(pool_key, query)
            
            end_time = time.perf_counter()
            query_time_ms = (end_time - start_time) * 1000
            
            return MeasurementResult(
                timestamp=timestamp,
                query_time_ms=query_time_ms,
                success=True
            )
            
        except Exception as e:
            end_time = time.perf_counter()
            query_time_ms = (end_time - start_time) * 1000
            
            self.logger.error(f"Query execution failed: {e}")
            return MeasurementResult(
                timestamp=timestamp,
                query_time_ms=query_time_ms,
                success=False,
                error_message=str(e)
            )
    
    def run_measurement_cycle(self, pool_key: str, query: str, 
                            iterations: int = 10, az_combination: str = "unknown",
                            cycle_number: int = 1) -> CycleMeasurement:
        """測定サイクルを実行（指定回数の測定を行い統計を計算）"""
        self.logger.info(f"Starting measurement cycle {cycle_number} for {az_combination} ({iterations} iterations)")
        
        measurements = []
        
        for i in range(iterations):
            try:
                # 再試行ロジック付きで測定実行
                measurement = self.retry_handler.execute_with_retry(
                    self.measure_query_time, pool_key, query
                )
                measurements.append(measurement)
                
                self.logger.debug(f"Measurement {i+1}/{iterations}: {measurement.query_time_ms:.2f}ms")
                
                # 測定間隔を空ける（ネットワークの安定化）
                if i < iterations - 1:
                    time.sleep(0.1)
                    
            except Exception as e:
                self.logger.error(f"Failed to measure iteration {i+1}: {e}")
                # エラーの場合もMeasurementResultを作成
                measurements.append(MeasurementResult(
                    timestamp=datetime.now(timezone.utc),
                    query_time_ms=0.0,
                    success=False,
                    error_message=str(e)
                ))
        
        # 統計計算
        successful_measurements = [m for m in measurements if m.success]
        
        if successful_measurements:
            times = [m.query_time_ms for m in successful_measurements]
            average_time = statistics.mean(times)
            min_time = min(times)
            max_time = max(times)
            std_deviation = statistics.stdev(times) if len(times) > 1 else 0.0
        else:
            average_time = min_time = max_time = std_deviation = 0.0
        
        success_rate = len(successful_measurements) / len(measurements) * 100
        
        cycle_result = CycleMeasurement(
            cycle_number=cycle_number,
            az_combination=az_combination,
            measurements=measurements,
            average_time_ms=average_time,
            min_time_ms=min_time,
            max_time_ms=max_time,
            std_deviation_ms=std_deviation,
            success_rate=success_rate
        )
        
        self.logger.info(
            f"Cycle {cycle_number} completed: avg={average_time:.2f}ms, "
            f"min={min_time:.2f}ms, max={max_time:.2f}ms, "
            f"success_rate={success_rate:.1f}%"
        )
        
        return cycle_result
    
    def calculate_overall_statistics(self, cycles: List[CycleMeasurement]) -> Dict[str, Any]:
        """複数サイクルの全体統計を計算"""
        if not cycles:
            return {}
        
        # 成功したサイクルのみを対象
        successful_cycles = [c for c in cycles if c.success_rate > 0]
        
        if not successful_cycles:
            return {
                'total_cycles': len(cycles),
                'successful_cycles': 0,
                'overall_success_rate': 0.0
            }
        
        # 各サイクルの平均時間を使用して全体統計を計算
        cycle_averages = [c.average_time_ms for c in successful_cycles]
        
        overall_stats = {
            'total_cycles': len(cycles),
            'successful_cycles': len(successful_cycles),
            'overall_success_rate': len(successful_cycles) / len(cycles) * 100,
            'overall_average_ms': statistics.mean(cycle_averages),
            'overall_min_ms': min(cycle_averages),
            'overall_max_ms': max(cycle_averages),
            'overall_std_deviation_ms': statistics.stdev(cycle_averages) if len(cycle_averages) > 1 else 0.0,
            'overall_median_ms': statistics.median(cycle_averages)
        }
        
        # パーセンタイル計算
        sorted_averages = sorted(cycle_averages)
        n = len(sorted_averages)
        
        overall_stats.update({
            'percentile_95_ms': sorted_averages[int(n * 0.95)] if n > 0 else 0.0,
            'percentile_99_ms': sorted_averages[int(n * 0.99)] if n > 0 else 0.0
        })
        
        return overall_stats
    
    def detect_anomalies(self, measurements: List[MeasurementResult], 
                        threshold_multiplier: float = 3.0) -> List[MeasurementResult]:
        """異常値を検出（平均から標準偏差の3倍以上離れた値）"""
        successful_measurements = [m for m in measurements if m.success]
        
        if len(successful_measurements) < 3:
            return []
        
        times = [m.query_time_ms for m in successful_measurements]
        mean_time = statistics.mean(times)
        std_dev = statistics.stdev(times)
        
        threshold = std_dev * threshold_multiplier
        anomalies = []
        
        for measurement in successful_measurements:
            if abs(measurement.query_time_ms - mean_time) > threshold:
                anomalies.append(measurement)
        
        return anomalies
    
    def warm_up_connection(self, pool_key: str, query: str, warm_up_count: int = 5):
        """接続のウォームアップ（初回接続の遅延を除去）"""
        self.logger.info(f"Warming up connection for {pool_key}")
        
        for i in range(warm_up_count):
            try:
                self.measure_query_time(pool_key, query)
                time.sleep(0.1)
            except Exception as e:
                self.logger.warning(f"Warm-up iteration {i+1} failed: {e}")
        
        self.logger.info("Connection warm-up completed")


class MeasurementValidator:
    """測定結果の妥当性を検証するクラス"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def validate_measurement(self, measurement: MeasurementResult) -> bool:
        """単一測定の妥当性を検証"""
        if not measurement.success:
            return False
        
        # 異常に短い時間（0.1ms未満）をチェック
        if measurement.query_time_ms < 0.1:
            self.logger.warning(f"Suspiciously short query time: {measurement.query_time_ms}ms")
            return False
        
        # 異常に長い時間（30秒以上）をチェック
        if measurement.query_time_ms > 30000:
            self.logger.warning(f"Suspiciously long query time: {measurement.query_time_ms}ms")
            return False
        
        return True
    
    def validate_cycle(self, cycle: CycleMeasurement, min_success_rate: float = 80.0) -> bool:
        """サイクル測定の妥当性を検証"""
        if cycle.success_rate < min_success_rate:
            self.logger.warning(
                f"Cycle {cycle.cycle_number} has low success rate: {cycle.success_rate:.1f}%"
            )
            return False
        
        return True


if __name__ == "__main__":
    # テスト用コード
    logging.basicConfig(level=logging.INFO)
    
    from database_connector import DatabaseConnector
    
    connector = DatabaseConnector()
    measurer = LatencyMeasurer(connector)
    
    # テスト実行例
    try:
        pool_key = connector.create_connection_pool("test-endpoint.amazonaws.com")
        
        # ウォームアップ
        measurer.warm_up_connection(pool_key, "SELECT 1")
        
        # 測定サイクル実行
        cycle_result = measurer.run_measurement_cycle(
            pool_key, "SELECT 1", iterations=5, az_combination="test", cycle_number=1
        )
        
        print(f"Average time: {cycle_result.average_time_ms:.2f}ms")
        print(f"Success rate: {cycle_result.success_rate:.1f}%")
        
    except Exception as e:
        print(f"Error: {e}")
    finally:
        connector.close_all_pools()