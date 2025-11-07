# 要件書

## 概要

AWS CDKを使用してマルチAZ環境でのRDSアクセス速度を検証するためのテストシステムを構築します。東京リージョン（ap-northeast-1）において、異なるアベイラビリティゾーン間でのRDS PostgreSQLへのアクセス遅延を測定し、結果をS3に保存します。

## 用語集

- **Test_System**: RDSアクセス速度検証システム
- **EC2_Instance**: テスト実行用のEC2インスタンス
- **RDS_Same_AZ**: EC2と同じAZ（ap-northeast-1c）に配置されたRDS PostgreSQLインスタンス
- **RDS_Different_AZ**: EC2と異なるAZ（ap-northeast-1d）に配置されたRDS PostgreSQLインスタンス
- **Query_Executor**: EC2上でSQLクエリを実行し測定を行うアプリケーション
- **S3_Bucket**: 測定結果を保存するS3バケット
- **Measurement_Cycle**: 10回の測定を1セットとする測定サイクル
- **SSM_Service**: AWS Systems Manager サービス
- **IAM_Role**: EC2インスタンスに割り当てられるIAMロール
- **AmazonSSMManagedInstanceCore**: SSMアクセスに必要なAWS管理ポリシー
- **Internet_Gateway**: VPCからインターネットへのアクセスを提供するゲートウェイ
- **Route_Table**: ネットワークトラフィックのルーティングを制御するテーブル
- **Public_Subnet**: インターネットゲートウェイへのルートを持つサブネット

## 要件

### 要件1

**ユーザーストーリー:** インフラエンジニアとして、マルチAZ環境でのRDSアクセス遅延を測定したいので、CDKで自動化されたテスト環境を構築できるようにしたい

#### 受け入れ基準

1. THE Test_System SHALL ap-northeast-1リージョンにVPCとサブネットを作成する
2. THE Test_System SHALL Internet_Gatewayを作成してVPCにアタッチする
3. THE Test_System SHALL Public_SubnetからInternet_Gatewayへのルートを含むRoute_Tableを作成する
4. THE Test_System SHALL ap-northeast-1cのPublic_SubnetにEC2インスタンスを配置する
5. THE Test_System SHALL ap-northeast-1cとap-northeast-1dにRDS PostgreSQLインスタンスを配置する
6. THE Test_System SHALL 測定結果を保存するS3バケットを作成する
7. THE Test_System SHALL EC2からRDSへの接続に必要なセキュリティグループを設定する
8. THE Test_System SHALL EC2_InstanceのIAM_RoleにAmazonSSMManagedInstanceCoreポリシーをアタッチする

### 要件2

**ユーザーストーリー:** テストエンジニアとして、RDSへのクエリ実行時間を正確に測定したいので、自動化された測定システムを使用できるようにしたい

#### 受け入れ基準

1. WHEN Query_Executorが起動される時、THE Query_Executor SHALL 両方のRDSインスタンスへの接続を確立する
2. THE Query_Executor SHALL 単純なSELECTクエリを実行してレスポンス時間を測定する
3. THE Query_Executor SHALL 各RDSインスタンスに対して10回の測定を1サイクルとして実行する
4. THE Query_Executor SHALL 各RDSインスタンスに対して100サイクルの測定を実行する
5. THE Query_Executor SHALL 測定開始時刻から完了時刻までの時間をミリ秒単位で記録する

### 要件3

**ユーザーストーリー:** データアナリストとして、測定結果を分析したいので、構造化されたデータ形式で結果を取得できるようにしたい

#### 受け入れ基準

1. THE Test_System SHALL 測定結果をCSV形式でフォーマットする
2. THE Test_System SHALL CSVファイルにタイムスタンプ、AZ情報、測定値、サイクル番号を含める
3. WHEN 測定が完了した時、THE Test_System SHALL 結果をS3バケットにアップロードする
4. THE Test_System SHALL 各測定サイクルの平均値を計算して記録する
5. THE Test_System SHALL ファイル名に実行日時を含めて一意性を保証する

### 要件4

**ユーザーストーリー:** システム管理者として、EC2インスタンスをSSMで管理したいので、適切なIAM権限が自動的に設定されるようにしたい

#### 受け入れ基準

1. WHEN EC2_Instanceが作成される時、THE Test_System SHALL IAM_RoleにAmazonSSMManagedInstanceCorePolicyをアタッチする
2. THE Test_System SHALL SSM_Serviceへのアクセス権限エラーを防ぐ
3. THE Test_System SHALL EC2_InstanceがSSM_Serviceと通信できることを保証する
4. THE Test_System SHALL 最小権限の原則に従ってSSM権限のみを付与する
5. WHEN スタックがデプロイされる時、THE Test_System SHALL SSMポリシーアタッチメントの成功を確認する

### 要件5

**ユーザーストーリー:** ネットワークエンジニアとして、EC2インスタンスがインターネットにアクセスできるようにしたいので、適切なルーティング設定が自動的に構成されるようにしたい

#### 受け入れ基準

1. THE Test_System SHALL Public_SubnetにInternet_Gatewayへのデフォルトルート（0.0.0.0/0）を設定する
2. THE Test_System SHALL Route_TableをPublic_Subnetに関連付ける
3. WHEN EC2_Instanceが起動される時、THE EC2_Instance SHALL インターネットへのアクセスが可能である
4. THE Test_System SHALL EC2_InstanceがS3_ServiceとSSM_Serviceにアクセスできることを保証する
5. THE Test_System SHALL ネットワーク接続の問題を防ぐためのルーティング設定を検証する

### 要件6

**ユーザーストーリー:** システム管理者として、テスト環境を簡単にデプロイ・削除したいので、CDKによる自動化されたインフラ管理を使用できるようにしたい

#### 受け入れ基準

1. THE Test_System SHALL CDKスタックとしてすべてのリソースを定義する
2. THE Test_System SHALL 単一のコマンドでインフラ全体をデプロイできる機能を提供する
3. THE Test_System SHALL 単一のコマンドでインフラ全体を削除できる機能を提供する
4. THE Test_System SHALL 環境変数やパラメータを通じて設定を変更できる機能を提供する
5. THE Test_System SHALL デプロイ時にEC2インスタンスに測定アプリケーションを自動インストールする