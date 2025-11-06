#!/bin/bash

# Setup script for measurement application on EC2
# This script is executed via User Data during EC2 instance launch

set -e

# Logging
LOG_FILE="/var/log/latency-test/setup.log"
mkdir -p /var/log/latency-test
exec > >(tee -a $LOG_FILE)
exec 2>&1

echo "$(date): Starting measurement application setup"

# Create application directory
mkdir -p /opt/latency-test
cd /opt/latency-test

# Download measurement application files from S3 or create them locally
# For now, we'll create them directly on the instance

# Create database_connector.py
cat > database_connector.py << 'EOF'
#!/usr/bin/env python3
"""
データベース接続モジュール
PostgreSQL接続の管理、接続プール、エラーハンドリングを提供
"""

import psycopg2
import psycopg2.pool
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
EOF

# Set permissions
chmod +x /opt/latency-test/database_connector.py
chown -R ec2-user:ec2-user /opt/latency-test

# Create systemd service for the measurement application
cat > /etc/systemd/system/latency-test.service << 'EOF'
[Unit]
Description=RDS Latency Test Service
After=network.target

[Service]
Type=oneshot
User=ec2-user
WorkingDirectory=/opt/latency-test
Environment=AWS_DEFAULT_REGION=ap-northeast-1
ExecStart=/usr/bin/python3 /opt/latency-test/test_orchestrator.py
StandardOutput=journal
StandardError=journal
RemainAfterExit=no

[Install]
WantedBy=multi-user.target
EOF

# Create timer for periodic execution (optional)
cat > /etc/systemd/system/latency-test.timer << 'EOF'
[Unit]
Description=Run RDS Latency Test periodically
Requires=latency-test.service

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
EOF

# Reload systemd
systemctl daemon-reload

# Create run script for manual execution
cat > /opt/latency-test/run_test.sh << 'EOF'
#!/bin/bash

# Manual test execution script
cd /opt/latency-test

# Set environment variables
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-1}
export S3_BUCKET_NAME=${S3_BUCKET_NAME}
export RDS_INSTANCE_1_ENDPOINT=${RDS_INSTANCE_1_ENDPOINT}
export RDS_INSTANCE_2_ENDPOINT=${RDS_INSTANCE_2_ENDPOINT}

# Run the test
python3 test_orchestrator.py
EOF

chmod +x /opt/latency-test/run_test.sh
chown ec2-user:ec2-user /opt/latency-test/run_test.sh

echo "$(date): Measurement application setup completed"