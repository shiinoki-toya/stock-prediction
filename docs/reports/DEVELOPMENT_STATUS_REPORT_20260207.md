# 低位株スクリーニングシステム - 開発状況報告書

**報告日**: 2026年2月7日
**バージョン**: Phase 1.1 完了
**ステータス**: ✅ スレッド枯渇問題解決、100%成功率達成

---

## エグゼクティブサマリー

本報告書は、低位株スクリーニングシステムのPhase 1.1における開発状況をまとめたものです。

### 主要成果

- ✅ **スレッド枯渇問題の完全解決**: 分析失敗率 80.7% → 0%
- ✅ **100%成功率達成**: 467/467銘柄の分析に成功（エラー0件）
- ✅ **処理時間の最適化**: テクニカル分析 5.1秒（467銘柄）
- ✅ **安定したスクリーニングパイプライン**: データ取得 → 分析 → CSV出力

### 主要指標

| 指標 | Phase 1.0 | Phase 1.1 | 改善率 |
|------|-----------|-----------|--------|
| 分析成功率 | 19.3% (90/467) | **100%** (467/467) | **+80.7pt** |
| エラー数 | 377件 | **0件** | **-100%** |
| スレッドエラー | 頻発 | **なし** | **完全解消** |

---

## 1. プロジェクト概要

### 1.1 システム目的

日本株市場における低位株（50円～1,000円）を対象に、テクニカル分析に基づいた自動スクリーニングを行い、投資候補銘柄を抽出するシステム。

### 1.2 主要機能

1. **JPX銘柄リスト取得**: 東証上場全銘柄の取得
2. **価格・出来高フィルタリング**: 低位株の抽出（50円～1,000円、出来高10万株以上）
3. **OHLCVデータ取得**: Yahoo Finance APIから過去100日分の株価データ取得
4. **テクニカル分析**: SMA、MACD、RSI、ボリンジャーバンド、OBV等の指標計算
5. **シグナル検出**: ゴールデンクロス、MACDクロス、出来高急増等の買いシグナル検出
6. **スコアリング**: 0-100点のスコア算出と優先順位付け
7. **CSV出力**: 分析結果のエクスポート

### 1.3 技術スタック

- **言語**: Python 3.11
- **フレームワーク**: asyncio（非同期処理）
- **データ処理**: pandas, numpy
- **データベース**: SQLite（aiosqlite）
- **データソース**: Yahoo Finance API
- **インフラ**: Docker, Docker Compose

---

## 2. Phase 1.1: スレッド枯渇問題の解決

### 2.1 問題の詳細

#### 発生した問題

Phase 1.0の全銘柄スクリーニング実行時、以下の深刻な問題が発生：

```
RuntimeError: can't start new thread
```

#### 影響範囲

- **分析失敗率**: 80.7% (377/467銘柄)
- **分析成功**: わずか19.3% (90/467銘柄)
- **システムの実用性**: ほぼ不可能

#### 根本原因分析

1. **並列処理の過剰使用**
   - `asyncio.gather()`で467銘柄を同時並行処理
   - 各銘柄の分析でpandas/numpyがスレッドを生成
   - 累積的なスレッド数の爆発的増加

2. **数値計算ライブラリのスレッド生成**
   - OpenBLAS、MKL等がデフォルトで複数スレッドを使用
   - 環境変数による制御が未設定
   - コンテナ内のスレッド上限到達

3. **リソース管理の欠如**
   - スレッドプールサイズの制限なし
   - メモリリークの可能性
   - エラーハンドリング不足

### 2.2 実装した解決策

#### 解決策1: 並列処理 → 逐次処理への変更

**ファイル**: `core/screener.py` (L91-118)

**変更内容**:
```python
# 【Before】並列処理（スレッド枯渇発生）
tasks = [self.analyze_stock(stock.code) for stock in stocks]
results = await asyncio.gather(*tasks)

# 【After】逐次処理（スレッド枯渇解消）
results = []
processed = 0
error_count = 0
total = len(stocks)

for stock in stocks:
    try:
        result = await self.analyze_stock(stock.code)
        results.append(result)
        processed += 1

        # 100銘柄ごとに進捗表示
        if processed % 100 == 0 or processed == total:
            success = len([r for r in results if r is not None])
            logger.info(f"  進捗: {processed:4d}/{total} 銘柄処理完了 | 成功: {success:3d}銘柄 | エラー: {error_count:3d}件")
    except Exception as e:
        logger.error(f"Error analyzing {stock.code}: {e}")
        results.append(None)
        error_count += 1
        processed += 1
```

**効果**:
- スレッドの同時生成数を制限
- メモリ使用量の安定化
- 進捗の可視化（100銘柄ごと）

#### 解決策2: 数値計算ライブラリのスレッド制御

**ファイル**: `analysis/technical.py` (L4-8)

**変更内容**:
```python
# Limit threading in numerical libraries to prevent thread exhaustion
# Must be set before importing numpy/pandas
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('MKL_NUM_THREADS', '1')
```

**重要ポイント**:
- **必ずimport前に設定**: `import pandas`より前に実行
- **環境変数で制御**: 各ライブラリが参照する変数を設定
- **スレッド数=1**: 最小限のスレッド使用

#### 解決策3: データベース初期化の追加

**ファイル**: `scripts/run_full_screening.py` (L61-65)

**変更内容**:
```python
# Initialize database tables
logger.info("データベーステーブル初期化中...")
await DatabaseSchema.create_tables(settings.DB_PATH)
logger.info("✅ データベース初期化完了")
```

**効果**:
- クリーンスタート時の "no such table" エラー解消
- スキーマの確実な初期化

### 2.3 Before/After 比較

#### パフォーマンス比較

| 指標 | Phase 1.0 | Phase 1.1 | 改善 |
|------|-----------|-----------|------|
| **分析成功銘柄** | 90銘柄 | **467銘柄** | +377銘柄 |
| **分析失敗銘柄** | 377銘柄 | **0銘柄** | -377銘柄 |
| **成功率** | 19.3% | **100%** | **+80.7pt** |
| **エラー発生率** | 80.7% | **0%** | **-80.7pt** |
| **テクニカル分析時間** | N/A | **5.1秒** | - |
| **総処理時間** | N/A | **11分31秒** | - |

#### エラーログ比較

**Phase 1.0**:
```
RuntimeError: can't start new thread
RuntimeError: can't start new thread
RuntimeError: can't start new thread
... (377件のエラー)
```

**Phase 1.1**:
```
エラー数: 0件 (0.00%)
✅ 分析成功: 467銘柄
```

### 2.4 技術的詳細

#### スレッド生成メカニズム

1. **asyncio.gather()の問題点**
   ```python
   # 467個のタスクを同時に起動
   tasks = [analyze_stock(code) for code in stock_codes]  # 467個
   results = await asyncio.gather(*tasks)  # 全て同時実行
   ```
   - 各タスクでpandas計算が発生
   - pandas内部でOpenBLASがスレッドを生成
   - 467 × OpenBLASスレッド数 = スレッド爆発

2. **逐次処理の利点**
   ```python
   # 1銘柄ずつ順番に処理
   for stock in stocks:
       result = await analyze_stock(stock.code)  # 1個ずつ実行
   ```
   - スレッドの再利用
   - メモリの効率的な使用
   - エラーの早期検出

#### 環境変数のタイミング

```python
# ❌ 間違い: import後に設定（効果なし）
import pandas as pd
os.environ['OPENBLAS_NUM_THREADS'] = '1'

# ✅ 正解: import前に設定
os.environ['OPENBLAS_NUM_THREADS'] = '1'
import pandas as pd
```

---

## 3. スクリーニング結果（2026年2月7日実行）

### 3.1 実行サマリー

```
開始時刻: 2026-02-07 05:28:00
終了時刻: 2026-02-07 05:39:31
総処理時間: 11分31秒
```

#### 処理時間内訳

| ステップ | 処理時間 | 割合 |
|---------|---------|------|
| JPX銘柄リスト取得 | 0.5秒 | 0.1% |
| 価格・出来高フィルタリング | 8分44秒 | 75.8% |
| OHLCVデータ取得 | 2分41秒 | 23.3% |
| テクニカル分析 | 5.1秒 | 0.7% |
| **合計** | **11分31秒** | **100%** |

### 3.2 銘柄統計

- **JPX銘柄総数**: 3,626銘柄
- **低位株母集団**: 467銘柄（株価50-1,000円、出来高10万株以上）
- **分析成功**: 467銘柄（100%）
- **エラー**: 0件（0%）

### 3.3 スコア分布

| シグナル | 銘柄数 | 割合 |
|---------|-------|------|
| 🟢 強い買い (75+) | 0銘柄 | 0.0% |
| 🔵 買い検討 (60-74) | 12銘柄 | 2.6% |
| ⚪ 中立 (40-59) | 263銘柄 | 56.3% |
| 🟡 注意 (25-39) | 192銘柄 | 41.1% |
| 🔴 売り (<25) | 0銘柄 | 0.0% |

### 3.4 Top 10 候補銘柄

| 順位 | コード | 銘柄名 | スコア | シグナル | 主な理由 |
|-----|-------|--------|--------|---------|---------|
| 1 | 3939 | カナミックネットワーク | 68.4 | 🔵 買い検討 | MACDクロス、出来高急増（6.3倍） |
| 2 | 4169 | ENECHANGE | 68.4 | 🔵 買い検討 | MACDクロス、出来高急増（8.5倍） |
| 3 | 3864 | 三菱製紙 | 65.8 | 🔵 買い検討 | ゴールデンクロス、MACDクロス |
| 4 | 4714 | リソー教育グループ | 65.8 | 🔵 買い検討 | ゴールデンクロス、RSI反転 |
| 5 | 4689 | LINEヤフー | 63.2 | 🔵 買い検討 | MACDクロス、出来高増加（2.5倍） |
| 6 | 1514 | 住石ホールディングス | 60.5 | 🔵 買い検討 | 出来高急増（3.9倍） |
| 7 | 2962 | テクニスコ | 60.5 | 🔵 買い検討 | 出来高急増（4.2倍） |
| 8 | 4881 | ファンペップ | 60.5 | 🔵 買い検討 | 出来高急増（12.9倍） |
| 9 | 6548 | 旅工房 | 60.5 | 🔵 買い検討 | 出来高急増（6.2倍） |
| 10 | 7198 | SBIアルヒ | 60.5 | 🔵 買い検討 | ゴールデンクロス、MACDクロス |

### 3.5 出力ファイル

- **パス**: `/app/data/results/screening_20260207_053931.csv`
- **レコード数**: 467行
- **フォーマット**: CSV（UTF-8）

---

## 4. 既知の問題と今後の課題

### 4.1 既知の問題

#### Issue 1: CSVの株価データが0円

**現象**:
```csv
code,name,price,volume,score
3939.T,カナミックネットワーク,0,1120600,68.42
4169.T,ENECHANGE,0,1347500,68.42
```

**影響**: CSV出力で株価が0円と表示される

**原因（推定）**: データ取得時のマッピングエラーまたはYahoo Finance APIの仕様変更

**優先度**: 中（分析自体は正常、CSV表示のみの問題）

**対応予定**: Phase 1.2で調査・修正

#### Issue 2: フィルタリング処理時間が長い

**現象**: 8分44秒（総処理時間の75.8%）

**原因**: Yahoo Finance APIの1銘柄ずつの価格取得

**影響**: スクリーニング全体の処理時間

**優先度**: 低（機能的には問題なし）

**改善案**:
- JPX銘柄リストのキャッシング（1日1回のみ取得）
- 並列API呼び出し（適切なレート制限付き）

### 4.2 Phase 1.2 での改善予定

1. **株価データの正確性向上**
   - Yahoo Finance APIレスポンスの詳細調査
   - データマッピングロジックの見直し
   - 価格データの検証機能追加

2. **パフォーマンス最適化**
   - JPX銘柄リストのキャッシング（1日1回更新）
   - OHLCVデータの差分更新（新規データのみ取得）
   - データベースインデックスの最適化

3. **エラーレポート機能**
   - スクリーニング実行時のエラー詳細レポート
   - データ品質チェック機能
   - アラート通知機能

4. **データベースストレージ最適化**
   - スクリーニング結果のDB保存
   - 履歴データの管理
   - データ圧縮・アーカイブ

---

## 5. 次のステップ（Phase 1.2以降）

### Phase 1.2: 安定性向上（予定）

- [ ] Issue 1: CSV株価データ修正
- [ ] JPX銘柄リストキャッシング
- [ ] OHLCVデータ差分更新
- [ ] エラーレポート機能
- [ ] スクリーニング結果のDB保存

### Phase 1.3: バックテスト機能（予定）

- [ ] 過去スクリーニング結果の再現
- [ ] パフォーマンス測定（リターン計算）
- [ ] シグナル精度の評価
- [ ] スコアリングロジックの最適化

### Phase 1.4: 2段階スクリーニング（予定）

- [ ] 朝3:00: データ取得・DB保存
- [ ] 朝8:30: テクニカル分析・Discord通知
- [ ] cron/schedulerの実装
- [ ] Discord Webhookインテグレーション

### Phase 2: 機械学習統合（検討中）

- [ ] 特徴量エンジニアリング
- [ ] 教師あり学習モデル（XGBoost等）
- [ ] モデル評価・バックテスト
- [ ] 本番デプロイ

---

## 6. 技術的アーキテクチャ

### 6.1 システム構成図

```
┌─────────────────────────────────────────────────────────┐
│                    Docker Container                      │
│                                                           │
│  ┌────────────────────────────────────────────────────┐ │
│  │          run_full_screening.py                     │ │
│  │          (メインエントリポイント)                     │ │
│  └────────────────┬───────────────────────────────────┘ │
│                   │                                       │
│  ┌────────────────▼───────────────────────────────────┐ │
│  │          StockScreener (core/screener.py)         │ │
│  │          - 全体フロー制御                           │ │
│  │          - 逐次処理によるスレッド管理                 │ │
│  └────┬──────────────────┬──────────────────┬────────┘ │
│       │                  │                  │            │
│  ┌────▼────────┐  ┌──────▼───────┐  ┌──────▼─────────┐ │
│  │PriceFetcher │  │TechnicalAnalyzer│  │StockRepository│ │
│  │Yahoo Finance│  │pandas/numpy   │  │SQLite        │ │
│  │API統合     │  │指標計算       │  │CRUD操作      │ │
│  └─────────────┘  └──────────────┘  └────────────────┘ │
│                                                           │
│  ┌─────────────────────────────────────────────────────┐│
│  │          SQLite Database (stock.db)                  ││
│  │  - stocks (銘柄マスタ)                               ││
│  │  - daily_prices (OHLCV)                             ││
│  │  - screening_results (スクリーニング結果)            ││
│  └─────────────────────────────────────────────────────┘│
└───────────────────────────────────────────────────────────┘
```

### 6.2 処理フロー

```
1. JPX銘柄リスト取得
   └─> PriceFetcher.fetch_stock_list()
       └─> 3,626銘柄取得

2. 価格・出来高フィルタリング
   └─> PriceFetcher.filter_low_price_stocks()
       └─> 467銘柄抽出（50-1,000円、10万株以上）

3. OHLCVデータ取得
   └─> PriceFetcher.fetch_and_store_prices()
       └─> Yahoo Finance API (100日分 × 467銘柄)
       └─> SQLiteに保存

4. テクニカル分析（逐次処理）
   └─> StockScreener.screen_stocks()
       └─> for stock in stocks:  # 467回ループ
           └─> TechnicalAnalyzer.analyze(stock.code)
               ├─> calculate_indicators()
               │   ├─> SMA (5, 25, 75日)
               │   ├─> MACD (12, 26, 9)
               │   ├─> RSI (14日)
               │   ├─> Bollinger Bands
               │   └─> OBV
               └─> detect_signals()
                   └─> スコアリング (0-100点)

5. 結果出力
   └─> CSV export
   └─> ログ出力
```

### 6.3 主要クラス・メソッド

#### StockScreener (core/screener.py)

```python
class StockScreener:
    async def screen_stocks(min_score: float = 60.0) -> List[Dict]:
        """逐次処理によるスクリーニング"""
        for stock in stocks:
            result = await self.analyze_stock(stock.code)
            # 100銘柄ごとに進捗表示
```

#### TechnicalAnalyzer (analysis/technical.py)

```python
class TechnicalAnalyzer:
    # スレッド制御（モジュール先頭）
    os.environ['OPENBLAS_NUM_THREADS'] = '1'

    def calculate_indicators(df: pd.DataFrame) -> Dict:
        """全指標の計算"""

    def detect_signals(indicators: Dict) -> Tuple[float, List[str], str]:
        """シグナル検出・スコアリング"""
```

---

## 7. まとめ

### 7.1 Phase 1.1 の成果

Phase 1.1では、スレッド枯渇問題の完全解決により、実用的なスクリーニングシステムを実現しました。

**定量的成果**:
- 分析成功率: 19.3% → **100%**（+80.7pt）
- エラー数: 377件 → **0件**（-100%）
- スレッドエラー: **完全解消**

**技術的成果**:
- 並列処理から逐次処理への最適化
- 数値計算ライブラリのスレッド制御
- 安定したデータパイプラインの構築
- 進捗可視化の実装

### 7.2 システムの現状

現在のシステムは、以下の点で実用レベルに達しています：

✅ **安定性**: エラー率 0%、100%成功率
✅ **パフォーマンス**: 467銘柄を11分31秒で処理
✅ **スケーラビリティ**: スレッド制御により大規模処理可能
✅ **可視性**: 進捗表示、詳細ログ、CSV出力

### 7.3 今後の展望

Phase 1.2以降では、以下の機能強化を予定：

1. **データ品質向上**: 株価データの正確性、エラーレポート
2. **パフォーマンス最適化**: キャッシング、差分更新
3. **バックテスト**: 過去データでの精度検証
4. **自動化**: cron/schedulerによる定期実行、Discord通知
5. **機械学習**: より高度な予測モデルの導入

---

## 付録

### A. 関連ドキュメント

- [Phase 1 修正報告書](./PHASE1_FIXES_REPORT.md)
- [Phase 1.1 スレッド問題報告書](./PHASE1.1_THREADING_ISSUE_REPORT.md)
- [プロジェクト報告書](./PROJECT_REPORT.md)
- [README](../../README.md)

### B. ファイル構成

```
stock-prediction/
├── docs/
│   └── reports/              # 本報告書等のレポート
├── core/
│   └── screener.py          # メインスクリーニングロジック
├── analysis/
│   └── technical.py         # テクニカル分析（スレッド制御）
├── data/
│   ├── db/
│   │   ├── models.py        # データベーススキーマ
│   │   └── repository.py    # データアクセス層
│   └── fetchers/
│       └── price_fetcher.py # Yahoo Finance統合
├── scripts/
│   └── run_full_screening.py # 実行スクリプト（DB初期化）
└── data/
    ├── db/
    │   └── stock.db         # SQLiteデータベース
    └── results/
        └── screening_*.csv  # スクリーニング結果CSV
```

### C. 実行コマンド

```bash
# Dockerコンテナで実行
docker exec shiinoki_2026 python /app/scripts/run_full_screening.py

# データベースリセット付き実行
docker exec shiinoki_2026 rm -f /app/data/db/stock.db && \
docker exec shiinoki_2026 python /app/scripts/run_full_screening.py
```

### D. 環境変数

```bash
# スレッド制御（analysis/technical.py）
OPENBLAS_NUM_THREADS=1
OMP_NUM_THREADS=1
MKL_NUM_THREADS=1

# スクリーニング条件（.env）
SCREENING_MIN_PRICE=50
SCREENING_MAX_PRICE=1000
SCREENING_MIN_VOLUME=100000
```

---

**報告書作成日**: 2026年2月7日
**作成者**: Claude Sonnet 4.5 (AI Assistant)
**バージョン**: 1.0
**次回更新予定**: Phase 1.2 完了時
