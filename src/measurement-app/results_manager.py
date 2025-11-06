#!/usr/bin/env python3
"""
結果管理モジュール
測定結果のCSV形式変換、S3アップロード、ファイル管理を提供
"""

import csv
import json
import boto3
import logging
import os
import tempfile
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from io import StringIO
from dataclasses import asdict
from latency_measurer import CycleMeasurement, MeasurementResult

class ResultsManager:
    """測定結果の管理とS3アップロードを行うクラス"""
    
    def __init__(self, s3_bucket_name: str, region: str = 'ap-northeast-1'):
        self.s3_bucket_name = s3_bucket_name
        self.region = region
        self.s3_client = boto3.client('s3', region_name=region)
        self.logger = logging.getLogger(__name__)
        
    def format_to_csv(self, cycles: List[CycleMeasurement], 
                     test_metadata: Optional[Dict[str, Any]] = None) -> str:
        """測定結果をCSV形式に変換"""
        csv_buffer = StringIO()
        
        # CSVヘッダー
        fieldnames = [
            'timestamp',
            'az_combination', 
            'cycle_number',
            'measurement_number',
            'query_time_ms',
            'average_cycle_time_ms',
            'success',
            'error_message'
        ]
        
        writer = csv.DictWriter(csv_buffer, fieldnames=fieldnames)
        writer.writeheader()
        
        # データ行の書き込み
        for cycle in cycles:
            for i, measurement in enumerate(cycle.measurements, 1):
                row = {
                    'timestamp': measurement.timestamp.isoformat(),
                    'az_combination': cycle.az_combination,
                    'cycle_number': cycle.cycle_number,
                    'measurement_number': i,
                    'query_time_ms': round(measurement.query_time_ms, 3),
                    'average_cycle_time_ms': round(cycle.average_time_ms, 3) if i == len(cycle.measurements) else '',
                    'success': measurement.success,
                    'error_message': measurement.error_message or ''
                }
                writer.writerow(row)
        
        return csv_buffer.getvalue()
    
    def format_summary_to_csv(self, overall_stats: Dict[str, Dict[str, Any]], 
                            test_metadata: Optional[Dict[str, Any]] = None) -> str:
        """全体統計をCSV形式に変換"""
        csv_buffer = StringIO()
        
        # サマリーCSVヘッダー
        fieldnames = [
            'az_combination',
            'total_cycles',
            'successful_cycles',
            'overall_success_rate',
            'overall_average_ms',
            'overall_min_ms',
            'overall_max_ms',
            'overall_std_deviation_ms',
            'overall_median_ms',
            'percentile_95_ms',
            'percentile_99_ms'
        ]
        
        writer = csv.DictWriter(csv_buffer, fieldnames=fieldnames)
        writer.writeheader()
        
        # 各AZ組み合わせの統計を書き込み
        for az_combination, stats in overall_stats.items():
            row = {'az_combination': az_combination}
            row.update({k: round(v, 3) if isinstance(v, float) else v 
                       for k, v in stats.items()})
            writer.writerow(row)
        
        return csv_buffer.getvalue()
    
    def generate_filename(self, test_type: str = "detailed", 
                         timestamp: Optional[datetime] = None) -> str:
        """ファイル名を生成（タイムスタンプ付き）"""
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)
        
        timestamp_str = timestamp.strftime("%Y%m%d_%H%M%S")
        return f"rds_latency_test_{test_type}_{timestamp_str}.csv"
    
    def upload_to_s3(self, csv_data: str, filename: str, 
                    metadata: Optional[Dict[str, str]] = None) -> str:
        """CSV データをS3にアップロード"""
        try:
            # メタデータの準備
            s3_metadata = {
                'Content-Type': 'text/csv',
                'Content-Encoding': 'utf-8'
            }
            
            if metadata:
                s3_metadata.update(metadata)
            
            # S3にアップロード
            self.s3_client.put_object(
                Bucket=self.s3_bucket_name,
                Key=filename,
                Body=csv_data.encode('utf-8'),
                Metadata=s3_metadata,
                ServerSideEncryption='AES256'
            )
            
            s3_url = f"s3://{self.s3_bucket_name}/{filename}"
            self.logger.info(f"Successfully uploaded results to {s3_url}")
            return s3_url
            
        except Exception as e:
            self.logger.error(f"Failed to upload to S3: {e}")
            raise
    
    def save_local_backup(self, csv_data: str, filename: str, 
                         backup_dir: str = "/var/log/latency-test") -> str:
        """ローカルバックアップファイルを保存"""
        try:
            os.makedirs(backup_dir, exist_ok=True)
            local_path = os.path.join(backup_dir, filename)
            
            with open(local_path, 'w', encoding='utf-8') as f:
                f.write(csv_data)
            
            self.logger.info(f"Local backup saved to {local_path}")
            return local_path
            
        except Exception as e:
            self.logger.error(f"Failed to save local backup: {e}")
            raise
    
    def upload_with_backup(self, csv_data: str, filename: str, 
                          metadata: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        """S3アップロードとローカルバックアップを実行"""
        results = {}
        
        # ローカルバックアップを先に保存
        try:
            local_path = self.save_local_backup(csv_data, filename)
            results['local_backup'] = local_path
        except Exception as e:
            self.logger.warning(f"Local backup failed: {e}")
        
        # S3アップロード
        try:
            s3_url = self.upload_to_s3(csv_data, filename, metadata)
            results['s3_url'] = s3_url
        except Exception as e:
            self.logger.error(f"S3 upload failed: {e}")
            # S3アップロードが失敗してもローカルバックアップがあれば続行
            if 'local_backup' not in results:
                raise
        
        return results
    
    def create_test_metadata(self, test_config: Dict[str, Any], 
                           start_time: datetime, end_time: datetime) -> Dict[str, str]:
        """テストメタデータを作成"""
        duration_seconds = (end_time - start_time).total_seconds()
        
        return {
            'test-start-time': start_time.isoformat(),
            'test-end-time': end_time.isoformat(),
            'test-duration-seconds': str(duration_seconds),
            'measurement-cycles': str(test_config.get('measurementCycles', 0)),
            'measurements-per-cycle': str(test_config.get('measurementsPerCycle', 0)),
            'test-query': test_config.get('testQuery', ''),
            'region': test_config.get('region', ''),
            'instance-type': test_config.get('instanceType', ''),
            'db-instance-class': test_config.get('dbInstanceClass', '')
        }
    
    def generate_json_report(self, cycles: List[CycleMeasurement], 
                           overall_stats: Dict[str, Dict[str, Any]],
                           test_metadata: Dict[str, Any]) -> str:
        """JSON形式のレポートを生成"""
        report = {
            'metadata': test_metadata,
            'overall_statistics': overall_stats,
            'cycle_summaries': []
        }
        
        # サイクルサマリーを追加
        for cycle in cycles:
            cycle_summary = {
                'cycle_number': cycle.cycle_number,
                'az_combination': cycle.az_combination,
                'average_time_ms': round(cycle.average_time_ms, 3),
                'min_time_ms': round(cycle.min_time_ms, 3),
                'max_time_ms': round(cycle.max_time_ms, 3),
                'std_deviation_ms': round(cycle.std_deviation_ms, 3),
                'success_rate': round(cycle.success_rate, 1),
                'measurement_count': len(cycle.measurements)
            }
            report['cycle_summaries'].append(cycle_summary)
        
        return json.dumps(report, indent=2, ensure_ascii=False)
    
    def list_s3_results(self, prefix: str = "rds_latency_test") -> List[Dict[str, Any]]:
        """S3バケット内の結果ファイル一覧を取得"""
        try:
            response = self.s3_client.list_objects_v2(
                Bucket=self.s3_bucket_name,
                Prefix=prefix
            )
            
            files = []
            for obj in response.get('Contents', []):
                files.append({
                    'key': obj['Key'],
                    'size': obj['Size'],
                    'last_modified': obj['LastModified'],
                    'etag': obj['ETag']
                })
            
            return sorted(files, key=lambda x: x['last_modified'], reverse=True)
            
        except Exception as e:
            self.logger.error(f"Failed to list S3 objects: {e}")
            return []
    
    def download_from_s3(self, filename: str, local_path: Optional[str] = None) -> str:
        """S3からファイルをダウンロード"""
        if local_path is None:
            local_path = f"/tmp/{filename}"
        
        try:
            self.s3_client.download_file(
                self.s3_bucket_name, 
                filename, 
                local_path
            )
            
            self.logger.info(f"Downloaded {filename} to {local_path}")
            return local_path
            
        except Exception as e:
            self.logger.error(f"Failed to download from S3: {e}")
            raise


class ResultsValidator:
    """結果データの妥当性を検証するクラス"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def validate_csv_data(self, csv_data: str) -> bool:
        """CSV データの妥当性を検証"""
        try:
            csv_reader = csv.DictReader(StringIO(csv_data))
            row_count = 0
            
            for row in csv_reader:
                row_count += 1
                
                # 必須フィールドの存在確認
                required_fields = ['timestamp', 'az_combination', 'cycle_number', 'query_time_ms']
                for field in required_fields:
                    if field not in row or not row[field]:
                        self.logger.error(f"Missing required field '{field}' in row {row_count}")
                        return False
                
                # データ型の確認
                try:
                    float(row['query_time_ms'])
                    int(row['cycle_number'])
                except ValueError as e:
                    self.logger.error(f"Invalid data type in row {row_count}: {e}")
                    return False
            
            if row_count == 0:
                self.logger.error("CSV data is empty")
                return False
            
            self.logger.info(f"CSV validation passed: {row_count} rows")
            return True
            
        except Exception as e:
            self.logger.error(f"CSV validation failed: {e}")
            return False


if __name__ == "__main__":
    # テスト用コード
    logging.basicConfig(level=logging.INFO)
    
    # テスト用のダミーデータ
    from latency_measurer import CycleMeasurement, MeasurementResult
    from datetime import datetime, timezone
    
    # ダミー測定結果
    measurements = [
        MeasurementResult(
            timestamp=datetime.now(timezone.utc),
            query_time_ms=2.5,
            success=True
        )
    ]
    
    cycle = CycleMeasurement(
        cycle_number=1,
        az_combination="same_az",
        measurements=measurements,
        average_time_ms=2.5,
        min_time_ms=2.5,
        max_time_ms=2.5,
        std_deviation_ms=0.0,
        success_rate=100.0
    )
    
    # ResultsManagerのテスト
    manager = ResultsManager("test-bucket")
    csv_data = manager.format_to_csv([cycle])
    print("Generated CSV:")
    print(csv_data)