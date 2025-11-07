#!/usr/bin/env python3
"""
データベース接続モジュール
PostgreSQL接続の管理、接続プール、エラーハンドリングを提供
"""

# Import psycopg2 with fallback for testing
try:
    import psycopg2
    import psycopg2.pool
    PSYCOPG2_AVAILABLE = True
except ImportError:
    # Create mock objects for testing
    class MockPsycopg2:
        class Error(Exception):
            pass
        class OperationalError(Exception):
            pass
        class DatabaseError(Exception):
            pass
        
        @staticmethod
        def connect(*args, **kwargs):
            raise ImportError("psycopg2 not available")
    
    class MockPool:
        pass
    
    psycopg2 = MockPsycopg2()
    psycopg2.pool = MockPool()
    PSYCOPG2_AVAILABLE = False

import json
import boto3
import logging
import time
from typing import Optional, Dict, Any
from contextlib import contextmanager

class DatabaseConnector:
    """PostgreSQL接続を管理するクラス"""
    
    def __init__(self, region: str = 'ap-northeast-1'):
        self.region = region
        self.logger = logging.getLogger(__name__)
        self.connection_pools: Dict[str, psycopg2.pool.SimpleConnectionPool] = {}
        self.secrets_client = boto3.client('secretsmanager', region_name=region)
        self._credentials: Optional[Dict[str, str]] = None
        
    def _get_db_credentials(self) -> Dict[str, str]:
        """Secrets Managerからデータベース認証情報を取得"""
        if self._credentials is not None:
            return self._credentials
            
        try:
            # Secrets Managerから認証情報を取得
            response = self.secrets_client.get_secret_value(
                SecretId='DBCredentials'  # CDKで作成したシークレット名
            )
            
            secret_string = response['SecretString']
            credentials = json.loads(secret_string)
            
            self._credentials = {
                'username': credentials['username'],
                'password': credentials['password']
            }
            
            self.logger.info("Database credentials retrieved successfully")
            return self._credentials
            
        except Exception as e:
            self.logger.error(f"Failed to retrieve database credentials: {e}")
            raise
    
    def create_connection_pool(self, endpoint: str, database: str = 'latencytest', 
                             min_connections: int = 1, max_connections: int = 5) -> str:
        """指定されたエンドポイントに対する接続プールを作成"""
        pool_key = f"{endpoint}:{database}"
        
        if pool_key in self.connection_pools:
            self.logger.info(f"Connection pool already exists for {pool_key}")
            return pool_key
            
        try:
            credentials = self._get_db_credentials()
            
            connection_pool = psycopg2.pool.SimpleConnectionPool(
                min_connections,
                max_connections,
                host=endpoint,
                database=database,
                user=credentials['username'],
                password=credentials['password'],
                port=5432,
                connect_timeout=30
            )
            
            self.connection_pools[pool_key] = connection_pool
            self.logger.info(f"Connection pool created for {pool_key}")
            return pool_key
            
        except Exception as e:
            self.logger.error(f"Failed to create connection pool for {endpoint}: {e}")
            raise
    
    @contextmanager
    def get_connection(self, pool_key: str):
        """接続プールから接続を取得するコンテキストマネージャー"""
        if pool_key not in self.connection_pools:
            raise ValueError(f"Connection pool not found: {pool_key}")
            
        connection = None
        try:
            connection = self.connection_pools[pool_key].getconn()
            yield connection
        except Exception as e:
            if connection:
                connection.rollback()
            self.logger.error(f"Database connection error: {e}")
            raise
        finally:
            if connection:
                self.connection_pools[pool_key].putconn(connection)
    
    def execute_query(self, pool_key: str, query: str, params: Optional[tuple] = None) -> Any:
        """クエリを実行し、結果を返す"""
        with self.get_connection(pool_key) as connection:
            with connection.cursor() as cursor:
                cursor.execute(query, params)
                
                # SELECTクエリの場合は結果を取得
                if query.strip().upper().startswith('SELECT'):
                    return cursor.fetchall()
                else:
                    connection.commit()
                    return cursor.rowcount
    
    def test_connection(self, pool_key: str) -> bool:
        """接続テストを実行"""
        try:
            result = self.execute_query(pool_key, "SELECT 1")
            return result is not None and len(result) > 0
        except Exception as e:
            self.logger.error(f"Connection test failed for {pool_key}: {e}")
            return False
    
    def close_all_pools(self):
        """すべての接続プールを閉じる"""
        for pool_key, pool in self.connection_pools.items():
            try:
                pool.closeall()
                self.logger.info(f"Connection pool closed: {pool_key}")
            except Exception as e:
                self.logger.error(f"Error closing connection pool {pool_key}: {e}")
        
        self.connection_pools.clear()
    
    def get_connection_info(self, pool_key: str) -> Dict[str, Any]:
        """接続プールの情報を取得"""
        if pool_key not in self.connection_pools:
            return {}
            
        pool = self.connection_pools[pool_key]
        return {
            'pool_key': pool_key,
            'min_connections': pool.minconn,
            'max_connections': pool.maxconn,
            'closed': pool.closed
        }


class ConnectionRetryHandler:
    """接続再試行ハンドラー"""
    
    def __init__(self, max_retries: int = 3, retry_delay: float = 1.0):
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.logger = logging.getLogger(__name__)
    
    def execute_with_retry(self, func, *args, **kwargs):
        """指定された関数を再試行ロジック付きで実行"""
        last_exception = None
        
        for attempt in range(self.max_retries + 1):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                last_exception = e
                if attempt < self.max_retries:
                    self.logger.warning(
                        f"Attempt {attempt + 1} failed: {e}. Retrying in {self.retry_delay} seconds..."
                    )
                    time.sleep(self.retry_delay)
                else:
                    self.logger.error(f"All {self.max_retries + 1} attempts failed")
        
        raise last_exception


if __name__ == "__main__":
    # テスト用コード
    logging.basicConfig(level=logging.INFO)
    
    connector = DatabaseConnector()
    
    # 接続テスト例
    try:
        pool_key = connector.create_connection_pool("test-endpoint.amazonaws.com")
        if connector.test_connection(pool_key):
            print("Connection test successful")
        else:
            print("Connection test failed")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        connector.close_all_pools()