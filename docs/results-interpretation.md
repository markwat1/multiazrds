# 測定結果の解釈ガイド

このドキュメントでは、AWS RDS Latency Testシステムで生成される測定結果の読み方と解釈方法を説明します。

## 結果ファイルの種類

### 1. 詳細結果ファイル (`rds_latency_test_detailed_YYYYMMDD_HHMMSS.csv`)

全ての個別測定データを含む詳細なファイルです。

#### ファイル形式
```csv
timestamp,az_combination,cycle_number,measurement_number,query_time_ms,average_cycle_time_ms,success,error_message
2024-01-01T10:00:01.123Z,same_az,1,1,2.5,,true,
2024-01-01T10:00:01.456Z,same_az,1,2,2.3,,true,
2024-01-01T10:00:01.789Z,same_az,1,3,2.7,,true,
...
2024-01-01T10:00:05.123Z,same_az,1,10,2.1,2.45,true,
2024-01-01T10:00:06.456Z,different_az,1,1,4.2,,true,
```

#### カラムの説明

| カラム名 | 説明 | 例 |
|----------|------|-----|
| `timestamp` | 測定実行時刻（UTC） | `2024-01-01T10:00:01.123Z` |
| `az_combination` | AZ組み合わせ | `same_az` または `different_az` |
| `cycle_number` | 測定サイクル番号 | `1`, `2`, ..., `100` |
| `measurement_number` | サイクル内の測定番号 | `1`, `2`, ..., `10` |
| `query_time_ms` | クエリ実行時間（ミリ秒） | `2.5` |
| `average_cycle_time_ms` | サイクル平均時間（最後の測定のみ） | `2.45` |
| `success` | 測定成功フラグ | `true` または `false` |
| `error_message` | エラーメッセージ（失敗時のみ） | `Connection timeout` |

### 2. サマリー結果ファイル (`rds_latency_test_summary_YYYYMMDD_HHMMSS.csv`)

統計サマリーを含むファイルです。

#### ファイル形式
```csv
az_combination,total_cycles,successful_cycles,overall_success_rate,overall_average_ms,overall_min_ms,overall_max_ms,overall_std_deviation_ms,overall_median_ms,percentile_95_ms,percentile_99_ms
same_az,100,98,98.0,2.45,1.2,4.8,0.65,2.4,3.8,4.2
different_az,100,97,97.0,4.15,2.1,8.3,1.23,4.0,6.5,7.8
```

#### カラムの説明

| カラム名 | 説明 | 単位 |
|----------|------|------|
| `az_combination` | AZ組み合わせ | - |
| `total_cycles` | 総測定サイクル数 | 回 |
| `successful_cycles` | 成功したサイクル数 | 回 |
| `overall_success_rate` | 全体成功率 | % |
| `overall_average_ms` | 全体平均時間 | ms |
| `overall_min_ms` | 最小時間 | ms |
| `overall_max_ms` | 最大時間 | ms |
| `overall_std_deviation_ms` | 標準偏差 | ms |
| `overall_median_ms` | 中央値 | ms |
| `percentile_95_ms` | 95パーセンタイル | ms |
| `percentile_99_ms` | 99パーセンタイル | ms |

### 3. JSONレポート (`rds_latency_test_report_YYYYMMDD_HHMMSS.json`)

構造化されたレポートファイルです。

#### ファイル構造
```json
{
  "metadata": {
    "test-start-time": "2024-01-01T10:00:00Z",
    "test-end-time": "2024-01-01T10:30:00Z",
    "test-duration-seconds": "1800",
    "measurement-cycles": "100",
    "measurements-per-cycle": "10",
    "test-query": "SELECT 1;",
    "region": "ap-northeast-1",
    "instance-type": "t3.micro",
    "db-instance-class": "db.t3.micro"
  },
  "overall_statistics": {
    "same_az": {
      "total_cycles": 100,
      "successful_cycles": 98,
      "overall_success_rate": 98.0,
      "overall_average_ms": 2.45,
      "overall_min_ms": 1.2,
      "overall_max_ms": 4.8,
      "overall_std_deviation_ms": 0.65,
      "overall_median_ms": 2.4,
      "percentile_95_ms": 3.8,
      "percentile_99_ms": 4.2
    },
    "different_az": {
      "total_cycles": 100,
      "successful_cycles": 97,
      "overall_success_rate": 97.0,
      "overall_average_ms": 4.15,
      "overall_min_ms": 2.1,
      "overall_max_ms": 8.3,
      "overall_std_deviation_ms": 1.23,
      "overall_median_ms": 4.0,
      "percentile_95_ms": 6.5,
      "percentile_99_ms": 7.8
    }
  },
  "cycle_summaries": [
    {
      "cycle_number": 1,
      "az_combination": "same_az",
      "average_time_ms": 2.45,
      "min_time_ms": 2.1,
      "max_time_ms": 2.8,
      "std_deviation_ms": 0.25,
      "success_rate": 100.0,
      "measurement_count": 10
    }
  ]
}
```

## 結果の解釈

### 1. 基本的な解釈

#### AZ間の遅延差
```
同一AZ平均: 2.45ms
異なるAZ平均: 4.15ms
遅延差: 4.15 - 2.45 = 1.70ms (約69%増加)
```

この例では、異なるAZ間の通信により約1.7msの追加遅延が発生しています。

#### 成功率の評価
```
同一AZ成功率: 98.0%
異なるAZ成功率: 97.0%
```

両方とも95%以上の成功率であれば、ネットワークの安定性は良好です。

### 2. 統計指標の意味

#### 平均値 (Average)
- 最も基本的な指標
- 全測定値の算術平均
- 一般的なパフォーマンスの目安

#### 中央値 (Median)
- データを昇順に並べた時の中央の値
- 外れ値の影響を受けにくい
- 平均値と大きく異なる場合は外れ値の存在を示唆

#### 標準偏差 (Standard Deviation)
- データのばらつきを示す
- 小さいほど安定したパフォーマンス
- 大きい場合は測定値にばらつきがある

#### パーセンタイル
- **95パーセンタイル**: 95%の測定値がこの値以下
- **99パーセンタイル**: 99%の測定値がこの値以下
- SLA設定の参考値として重要

### 3. パフォーマンス評価基準

#### 遅延レベルの目安

| 遅延範囲 | 評価 | 説明 |
|----------|------|------|
| 0-2ms | 優秀 | 同一AZ内の理想的な遅延 |
| 2-5ms | 良好 | 一般的なAZ間遅延 |
| 5-10ms | 普通 | 許容範囲内だが最適化の余地あり |
| 10ms以上 | 要改善 | ネットワークまたは設定の問題の可能性 |

#### 安定性評価基準

| 標準偏差 | 評価 | 説明 |
|----------|------|------|
| 0-0.5ms | 非常に安定 | 一貫したパフォーマンス |
| 0.5-1.0ms | 安定 | 軽微なばらつき |
| 1.0-2.0ms | やや不安定 | 調査が必要 |
| 2.0ms以上 | 不安定 | 問題の特定と対策が必要 |

### 4. 異常値の検出

#### 外れ値の特定
```python
# 例：Pythonでの外れ値検出
import pandas as pd
import numpy as np

# CSVファイルの読み込み
df = pd.read_csv('rds_latency_test_detailed_20240101_100000.csv')

# 同一AZデータの抽出
same_az_data = df[df['az_combination'] == 'same_az']['query_time_ms']

# 四分位範囲による外れ値検出
Q1 = same_az_data.quantile(0.25)
Q3 = same_az_data.quantile(0.75)
IQR = Q3 - Q1
lower_bound = Q1 - 1.5 * IQR
upper_bound = Q3 + 1.5 * IQR

outliers = same_az_data[(same_az_data < lower_bound) | (same_az_data > upper_bound)]
print(f"外れ値の数: {len(outliers)}")
print(f"外れ値の割合: {len(outliers) / len(same_az_data) * 100:.2f}%")
```

#### 異常パターンの例

1. **突発的な高遅延**
   - 99パーセンタイルが平均の3倍以上
   - ネットワーク輻輳やリソース競合の可能性

2. **段階的な遅延増加**
   - 時系列で遅延が徐々に増加
   - リソース枯渇やメモリリークの可能性

3. **周期的な遅延変動**
   - 一定間隔での遅延スパイク
   - バックアップやメンテナンス処理の影響

### 5. ビジネス影響の評価

#### アプリケーション種別による許容遅延

| アプリケーション種別 | 許容遅延 | 評価基準 |
|---------------------|----------|----------|
| リアルタイム取引 | 1-2ms | 99パーセンタイル基準 |
| Webアプリケーション | 5-10ms | 95パーセンタイル基準 |
| バッチ処理 | 50-100ms | 平均値基準 |
| レポート生成 | 100ms以上 | 平均値基準 |

#### コスト対効果の分析

```
遅延改善によるビジネス価値 = 
  (改善前遅延 - 改善後遅延) × 処理回数 × 単位時間あたりの価値
```

例：
- 遅延改善: 4.15ms → 2.45ms (1.7ms短縮)
- 1日の処理回数: 100万回
- 短縮時間: 1.7ms × 100万回 = 1,700秒 ≈ 28分
- 時間単価: 1,000円/時間
- 1日あたりの価値: 28分 × 1,000円/60分 ≈ 467円

## データ分析のベストプラクティス

### 1. 時系列分析

```python
import matplotlib.pyplot as plt
import pandas as pd

# データの読み込み
df = pd.read_csv('detailed_results.csv')
df['timestamp'] = pd.to_datetime(df['timestamp'])

# 時系列プロット
plt.figure(figsize=(12, 6))
for az in ['same_az', 'different_az']:
    data = df[df['az_combination'] == az]
    plt.plot(data['timestamp'], data['query_time_ms'], 
             label=az, alpha=0.7)

plt.xlabel('時刻')
plt.ylabel('遅延 (ms)')
plt.title('RDS遅延の時系列変化')
plt.legend()
plt.grid(True)
plt.show()
```

### 2. 分布分析

```python
import seaborn as sns

# ヒストグラムの作成
plt.figure(figsize=(12, 5))

plt.subplot(1, 2, 1)
same_az_data = df[df['az_combination'] == 'same_az']['query_time_ms']
plt.hist(same_az_data, bins=50, alpha=0.7, label='Same AZ')
plt.xlabel('遅延 (ms)')
plt.ylabel('頻度')
plt.title('同一AZ遅延分布')

plt.subplot(1, 2, 2)
diff_az_data = df[df['az_combination'] == 'different_az']['query_time_ms']
plt.hist(diff_az_data, bins=50, alpha=0.7, label='Different AZ')
plt.xlabel('遅延 (ms)')
plt.ylabel('頻度')
plt.title('異なるAZ遅延分布')

plt.tight_layout()
plt.show()
```

### 3. 統計的検定

```python
from scipy import stats

# t検定による有意差の検定
same_az_data = df[df['az_combination'] == 'same_az']['query_time_ms']
diff_az_data = df[df['az_combination'] == 'different_az']['query_time_ms']

t_stat, p_value = stats.ttest_ind(same_az_data, diff_az_data)

print(f"t統計量: {t_stat:.4f}")
print(f"p値: {p_value:.4f}")

if p_value < 0.05:
    print("統計的に有意な差があります (p < 0.05)")
else:
    print("統計的に有意な差はありません (p >= 0.05)")
```

## レポート作成のテンプレート

### エグゼクティブサマリー

```
【RDS遅延測定結果サマリー】

測定期間: 2024年1月1日 10:00-10:30 (30分間)
測定回数: 同一AZ 1,000回、異なるAZ 1,000回

主要結果:
- 同一AZ平均遅延: 2.45ms
- 異なるAZ平均遅延: 4.15ms
- 遅延差: 1.70ms (69%増加)
- 成功率: 同一AZ 98%, 異なるAZ 97%

推奨事項:
1. 現在の遅延レベルは許容範囲内
2. 高頻度アクセスには同一AZ配置を推奨
3. 継続的な監視体制の構築を推奨
```

### 詳細分析レポート

```
【詳細分析結果】

1. 基本統計
   - 同一AZ: 平均2.45ms, 中央値2.4ms, 標準偏差0.65ms
   - 異なるAZ: 平均4.15ms, 中央値4.0ms, 標準偏差1.23ms

2. パーセンタイル分析
   - 95%の処理が同一AZ 3.8ms、異なるAZ 6.5ms以内で完了
   - 99%の処理が同一AZ 4.2ms、異なるAZ 7.8ms以内で完了

3. 異常値分析
   - 外れ値は全体の2%未満で正常範囲
   - 最大遅延は同一AZ 4.8ms、異なるAZ 8.3ms

4. 時系列分析
   - 測定期間中に明確なトレンドは見られず
   - 遅延は安定して推移
```

このガイドを参考に、測定結果を適切に解釈し、システムのパフォーマンス改善に活用してください。