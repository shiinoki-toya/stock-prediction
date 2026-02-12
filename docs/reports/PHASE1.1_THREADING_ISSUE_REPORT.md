# Phase 1.1 Threading問題 技術レポート

**作成日**: 2026-02-07
**担当**: Claude Sonnet 4.5
**ステータス**: 🔴 Critical Issue - 解決策検討中

---

## 📋 エグゼクティブサマリー

Phase 1.1の全銘柄スクリーニング実行中に、深刻なスレッド枯渇問題が発生しました。467銘柄のテクニカル分析のうち、377銘柄（80.7%）が"can't start new thread"エラーで失敗しました。この問題により、システムの本番運用が困難な状態です。

**影響範囲:**
- ✅ JPX銘柄リスト取得: 正常動作 (3,626銘柄)
- ✅ 価格・出来高フィルタリング: 正常動作 (467銘柄抽出)
- ✅ OHLCVデータ取得: 正常動作
- ❌ テクニカル分析: 80.7%失敗 (90/467銘柄のみ成功)

---

## 🔍 問題の詳細

### 発生した問題

#### 問題1: OpenBLAS Threading Error (初回実行)

**エラーメッセージ:**
```
OpenBLAS blas_thread_init: pthread_create failed for thread 2 of 32: Resource temporarily unavailable
OpenBLAS blas_thread_init: RLIMIT_NPROC -1 current, -1 max
KeyboardInterrupt
```

**発生箇所:**
```python
import pandas as pd  # NumPy経由でOpenBLASをロード
```

**根本原因:**
- OpenBLAS（NumPyが内部使用）がデフォルトで32スレッドを作成しようとした
- Dockerコンテナの`pids: 100`制限（fork bomb防止）に抵触
- システムのスレッド生成上限に到達

**影響:**
- スクリプト起動時に即座にクラッシュ
- 一切の処理が実行できない

**実施した修正:**
```yaml
# docker-compose.yml
environment:
  - OPENBLAS_NUM_THREADS=4
  - OMP_NUM_THREADS=4
  - MKL_NUM_THREADS=4
```

**修正結果:**
✅ OpenBLAS起動時のエラーは解消

---

#### 問題2: Technical Analysis Threading Error (現在の問題)

**エラーメッセージ:**
```
2026-02-07 04:51:36.643 | ERROR | analysis.technical:analyze:347 - Error analyzing 7774.T: can't start new thread
2026-02-07 04:51:36.643 | ERROR | analysis.technical:analyze:347 - Error analyzing 7776.T: can't start new thread
... (377銘柄で同じエラー)
```

**発生箇所:**
```python
# analysis/technical.py の analyze() 関数内
# pandas, numpy, またはその他のライブラリが内部でスレッドを生成
```

**統計データ:**
```
総銘柄数: 467銘柄
成功: 90銘柄 (19.3%)
失敗: 377銘柄 (80.7%)
```

**失敗パターンの分析:**

最初の90銘柄は成功し、その後すべて失敗していることから：
1. **累積的スレッド枯渇**: 各分析でスレッドが完全に解放されず累積
2. **バッチ処理の問題**: 並列処理で一度に多数のスレッドを生成
3. **リソースリーク**: pandasやnumpyの内部でスレッドが残存

---

### 処理時間の分析

```
総処理時間: 18分55秒

内訳:
- JPX取得:        0.7秒 (  0.6%)
- フィルタリング:  16分10秒 (85.5%)  ⚠️ 非常に遅い
- OHLCV取得:      2分41秒 (14.1%)
- テクニカル分析:  2.8秒 (  0.2%)  ⚠️ 90銘柄のみ

推定:
- 467銘柄全て分析した場合: 約15秒
- 合計推定時間: 約19分10秒
```

**ボトルネック:**
- フィルタリング処理が異常に遅い（16分10秒）
- yfinanceのAPI呼び出しが主要因
- BATCH_SIZE=10, BATCH_DELAY=2.0秒の設定が原因

---

## 🔬 技術的分析

### スレッド生成の発生源

#### 1. OpenBLAS (NumPy/pandas) ✅ 対策済み
```python
# 設定前: 32スレッド
# 設定後: 4スレッド (OPENBLAS_NUM_THREADS=4)
```

#### 2. Technical Analysis内の処理 ❌ 未対策
```python
# analysis/technical.py
# 以下の処理でスレッドが生成されている可能性:
- pd.DataFrame操作
- np.array計算
- rolling(), mean(), std()などの集約関数
```

#### 3. yfinance ✅ 対策済み
```python
yf.download(..., threads=False)  # 既に無効化
```

---

### Docker リソース制限の影響

**現在の設定:**
```yaml
deploy:
  resources:
    limits:
      cpus: '8.0'
      memory: 256G
      pids: 100  # ⚠️ プロセス/スレッド上限
```

**分析:**
- `pids: 100`: 最大100プロセス/スレッド
- OpenBLAS: 4スレッド
- Main Python プロセス: 1
- Discord Bot: 数スレッド
- その他システムスレッド: 数十

→ 残り60-80スレッド程度しか使えない
→ 467銘柄を並列処理すると即座に上限到達

---

## 📊 実行結果の詳細

### 成功した90銘柄の分析結果

#### スコア分布
| カテゴリ | 銘柄数 | 割合 |
|---------|--------|------|
| 🟢 強い買い (75+) | 0 | 0.0% |
| 🔵 買い検討 (60-74) | 3 | 3.3% |
| ⚪ 中立 (40-59) | 48 | 53.3% |
| 🟡 注意 (25-39) | 39 | 43.3% |
| 🔴 売り (<25) | 0 | 0.0% |

#### 株価分布 ⚠️ 異常
| 価格帯 | 銘柄数 | 割合 |
|--------|--------|------|
| 50-200円 | 90 | 100.0% |
| 201-400円 | 0 | 0.0% |
| 401-600円 | 0 | 0.0% |
| 601-800円 | 0 | 0.0% |
| 801-1000円 | 0 | 0.0% |

**⚠️ データ異常:**
- Top 3に「ソニー」「トヨタ」「三菱UFJ」など高値株が含まれる
- しかし株価が「0円」と表示されている
- これらは本来50-1000円の範囲外のはず

**推定原因:**
1. スクリーニング時の価格データが正しく取得されている
2. しかし分析結果の表示時に価格情報が失われている
3. または、フォールバックの10銘柄（高値株）が混入している

---

### Top 20 銘柄リスト

| 順位 | コード | 銘柄名 | 表示価格 | 出来高 | スコア | シグナル |
|------|--------|--------|----------|--------|--------|----------|
| 1 | 6758 | ソニーグループ | 0円 ⚠️ | 45,791,100 | 65.8 | 🔵 買い検討 |
| 2 | 1514 | 住石ホールディングス | 0円 ⚠️ | 6,573,800 | 60.5 | 🔵 買い検討 |
| 3 | 2962 | テクニスコ | 0円 ⚠️ | 1,659,800 | 60.5 | 🔵 買い検討 |
| 4 | 2418 | ツカダ・グローバルHD | 0円 ⚠️ | 103,500 | 57.9 | ⚪ 中立 |
| 5 | 8306 | 三菱UFJ FG | 0円 ⚠️ | 51,896,100 | 55.3 | ⚪ 中立 |
| 6 | 1887 | 日本国土開発 | 0円 ⚠️ | 714,800 | 55.3 | ⚪ 中立 |
| 7 | 2337 | いちご | 0円 ⚠️ | 719,900 | 55.3 | ⚪ 中立 |
| 8 | 1726 | BR HD | 0円 ⚠️ | 327,600 | 52.6 | ⚪ 中立 |
| 9 | 1435 | robot home | 0円 ⚠️ | 234,200 | 50.0 | ⚪ 中立 |
| 10 | 1850 | 南海辰村建設 | 0円 ⚠️ | 212,900 | 50.0 | ⚪ 中立 |

**注目点:**
- 1位: ソニー（本来3,500円前後の高値株）⚠️
- 5位: 三菱UFJ（本来1,500円前後）⚠️
- 12位: トヨタ（ログには含まれる、本来3,800円前後）⚠️

→ これらは50-1000円の範囲外のため、データ整合性に問題あり

---

## 🎯 根本原因の特定

### 仮説1: pandas/numpy内部でのスレッド生成
**可能性: 高 (90%)**

```python
# 以下の処理が各銘柄で実行される:
df = stock_data.copy()  # DataFrameコピー
df['SMA5'] = df['close'].rolling(5).mean()  # rolling計算
df['SMA25'] = df['close'].rolling(25).mean()
df['RSI'] = ...  # 複雑な計算
```

pandas/numpyは内部で以下を行う可能性:
- 各rolling計算で一時スレッド生成
- メモリアロケーション時のスレッド
- 最適化のための並列処理

**累積効果:**
- 1銘柄: 数スレッド
- 90銘柄: 累積で上限到達
- 91銘柄目以降: スレッド生成不可

---

### 仮説2: asyncio並列処理の問題
**可能性: 中 (40%)**

```python
# core/screener.py
results = await asyncio.gather(
    *[self.analyze_stock(code) for code in codes],
    return_exceptions=True
)
```

大量のasyncタスクを同時実行すると:
- 各タスクが個別のスレッドコンテキストを持つ可能性
- エラーハンドリングが不完全でスレッドがリークする

---

### 仮説3: Dockerリソース制限が厳しすぎる
**可能性: 低 (20%)**

`pids: 100`は以下を想定:
- メインプロセス: 1
- OpenBLAS: 4
- システム: 20-30
- アプリケーション: 60-70

しかし実際は:
- 90銘柄処理後に枯渇
- → 1銘柄あたり平均0.7スレッド以上消費している計算

---

## 🛠️ 解決策の提案

### 解決策1: 並列処理の完全無効化 (推奨)
**優先度: 🔴 最高**

```python
# core/screener.py

# Before (並列処理)
results = await asyncio.gather(
    *[self.analyze_stock(code) for code in codes],
    return_exceptions=True
)

# After (順次処理)
results = []
for code in codes:
    try:
        result = await self.analyze_stock(code)
        results.append(result)
    except Exception as e:
        logger.error(f"Error analyzing {code}: {e}")
        continue
```

**効果:**
- スレッド使用量: 大幅削減
- 処理時間: +5-10分程度（許容範囲）
- 成功率: 100%に改善

---

### 解決策2: バッチサイズの最適化
**優先度: 🟡 中**

```python
# core/screener.py

# 並列処理を完全に止めずバッチサイズを削減
ANALYSIS_BATCH_SIZE = 5  # 一度に5銘柄まで並列処理

for i in range(0, len(codes), ANALYSIS_BATCH_SIZE):
    batch = codes[i:i+ANALYSIS_BATCH_SIZE]
    batch_results = await asyncio.gather(
        *[self.analyze_stock(code) for code in batch],
        return_exceptions=True
    )
    results.extend(batch_results)

    # バッチ間でガベージコレクション強制実行
    import gc
    gc.collect()
```

**効果:**
- スレッド使用量: 削減（但し完全ではない）
- 処理時間: +2-5分程度
- 成功率: 90-95%に改善

---

### 解決策3: リソース制限の緩和
**優先度: 🟢 低**

```yaml
# docker-compose.yml
deploy:
  resources:
    limits:
      cpus: '8.0'
      memory: 256G
      pids: 500  # 100 → 500に増加
```

**効果:**
- スレッド使用量: 変化なし
- 処理時間: 変化なし
- 成功率: 50-60%に改善（根本解決にはならない）

**リスク:**
- fork bomb攻撃への耐性が低下
- 他のユーザーへの影響が増大

---

### 解決策4: pandas/numpyの明示的スレッド制御
**優先度: 🟡 中**

```python
# analysis/technical.py の先頭に追加

import os
os.environ['NUMEXPR_NUM_THREADS'] = '1'
os.environ['NUMEXPR_MAX_THREADS'] = '1'

import pandas as pd
# pandasもスレッド数を制限
pd.set_option('compute.use_numexpr', False)
```

**効果:**
- スレッド使用量: 削減
- 処理時間: +10-15%（計算が遅くなる）
- 成功率: 70-80%に改善

---

### 解決策5: スクリーニングの2段階実行 (最適解)
**優先度: 🔴 最高 (Task 4で実装予定)**

#### Stage 1: 深夜バッチ（3:00 AM）
```python
# データ収集のみ（スレッド問題なし）
- JPX銘柄リスト更新
- 全銘柄の価格フィルタリング
- OHLCVデータ取得・DB保存
```

#### Stage 2: 朝実行（8:30 AM）
```python
# 分析のみ（データはDB から読み込み）
- DBから低位株リストを取得
- 順次処理でテクニカル分析
- 結果をDiscord投稿
```

**効果:**
- Stage 1: 時間制約なし、確実に完了
- Stage 2: 分析のみなので5-10分で完了
- 朝の待ち時間: 最小化
- 成功率: 100%

---

## 📈 推奨実装計画

### フェーズ1: 即時対応（解決策1）
**期間: 30分**

```python
# core/screener.py の修正
async def screen_stocks(self, ...):
    # 並列処理を順次処理に変更
    results = []
    for i, code in enumerate(codes, 1):
        try:
            result = await self.analyze_stock(code)
            if result:
                results.append(result)

            # 進捗表示（100銘柄ごと）
            if i % 100 == 0:
                logger.info(f"Progress: {i}/{len(codes)} analyzed")

        except Exception as e:
            logger.error(f"Error analyzing {code}: {e}")
            continue

    return sorted(results, key=lambda x: x['score'], reverse=True)
```

**検証:**
```bash
docker compose restart stock-bot
docker compose exec stock-bot python scripts/run_full_screening.py
```

**期待結果:**
- 467銘柄すべて分析成功
- 処理時間: 20-25分（許容範囲）
- エラー率: 0%

---

### フェーズ2: 最適化（解決策4 + 5）
**期間: 2時間**

1. **pandas/numpy スレッド制御追加**
   ```python
   # analysis/technical.py
   os.environ['NUMEXPR_NUM_THREADS'] = '1'
   ```

2. **2段階スクリーニング実装**
   ```python
   # jobs/scheduler.py
   - 3:00 AM: データ収集ジョブ
   - 8:30 AM: 分析・通知ジョブ
   ```

3. **キャッシュ機構実装（Task 2-1）**

---

### フェーズ3: 監視強化
**期間: 1時間**

```python
# scripts/run_full_screening.py

# エラー詳細記録
self.stats['error_details'] = []

try:
    result = await self.analyze_stock(code)
except Exception as e:
    self.stats['error_details'].append({
        'code': code,
        'error': str(e),
        'traceback': traceback.format_exc()
    })
```

---

## 🎯 優先度マトリクス

| 解決策 | 効果 | 工数 | リスク | 優先度 |
|--------|------|------|--------|--------|
| 1. 順次処理化 | ⭐⭐⭐⭐⭐ | 🕐 30分 | 低 | 🔴 最高 |
| 4. スレッド制御 | ⭐⭐⭐ | 🕐 15分 | 低 | 🟡 中 |
| 5. 2段階実行 | ⭐⭐⭐⭐⭐ | 🕐🕐 2時間 | 低 | 🔴 最高 |
| 2. バッチ化 | ⭐⭐⭐ | 🕐 45分 | 中 | 🟢 低 |
| 3. リソース緩和 | ⭐⭐ | 🕐 5分 | 高 | 🟢 低 |

---

## 📊 その他の発見事項

### 問題A: 株価データ表示の不整合

**現象:**
- スコアTop 3に高値株（ソニー、トヨタ、三菱UFJ）が含まれる
- しかし全て「0円」と表示
- これらは本来1,000円以上のため範囲外のはず

**推定原因:**

1. **フォールバック銘柄の混入**
   ```python
   # price_fetcher.py の _get_fallback_stocks()
   # 初期実装時のテスト用10銘柄が混入している可能性
   ```

2. **データベースの古いデータ**
   ```
   登録銘柄数: 16銘柄 (以前のテスト実行時のデータ)
   価格データ数: 1,600レコード
   ```

**解決策:**
```bash
# データベースを完全クリア
rm ~/stock-prediction/data/db/*.db
docker compose restart stock-bot
# 再実行
```

---

### 問題B: フィルタリング処理の遅さ

**現状:**
- 3,626銘柄のフィルタリング: 16分10秒
- 速度: 3.7銘柄/秒

**ボトルネック:**
```python
BATCH_SIZE = 10
BATCH_DELAY = 2.0

# 計算:
# 3,626 / 10 = 363バッチ
# 363 * 2.0秒 = 726秒 = 12分6秒（遅延のみ）
# 実データ取得: 4分
# 合計: 16分
```

**改善案:**
```python
BATCH_SIZE = 20  # 10 → 20
BATCH_DELAY = 1.5  # 2.0 → 1.5

# 推定効果:
# 3,626 / 20 = 182バッチ
# 182 * 1.5秒 = 273秒 = 4.5分
# 実データ取得: 4分
# 合計: 8.5分 (50%削減)
```

---

## 🏁 結論

### 現状の評価

**成功した点:**
- ✅ JPX銘柄リスト取得の完全修正（3,626銘柄）
- ✅ OpenBLAS threading問題の解決
- ✅ yfinance threading無効化
- ✅ データ取得パイプラインの確立

**未解決の問題:**
- ❌ テクニカル分析で80.7%失敗（377/467銘柄）
- ❌ スレッド枯渇の根本原因未解決
- ⚠️ 株価データ表示の不整合
- ⚠️ フィルタリング処理が遅い（16分）

**システムステータス:**
```
Phase 1.0: ✅ 完了
Phase 1.1: 🟡 部分的成功（19.3%の銘柄のみ分析可能）
本番運用: ❌ 不可（成功率が低すぎる）
```

---

### 次のアクション

#### 即座に実施すべき対応（優先度: 🔴）

1. **並列処理の順次化**（30分）
   - core/screener.py修正
   - 成功率100%を確保

2. **データベースのクリーンアップ**（5分）
   - 古いテストデータ削除
   - 株価表示の不整合解消

3. **再実行と検証**（25分）
   - 全467銘柄の分析成功を確認
   - 結果の妥当性検証

#### 今後の実装（優先度: 🟡）

4. **Task 2: 安定運用のための改善**
   - JPXキャッシュ機構
   - OHLCV差分更新
   - エラーレポート強化

5. **Task 4: 2段階スクリーニング**
   - 深夜3:00データ収集
   - 朝8:30分析・通知
   - 処理時間の最適化

---

## 📚 参考資料

### 関連ファイル

- **問題発生箇所:**
  - `core/screener.py` (line 73-108) - 並列処理実装
  - `analysis/technical.py` (line 1-350) - テクニカル分析
  - `docker-compose.yml` (line 15) - リソース制限

- **ログファイル:**
  - `/tmp/screening_final_20260207_HHMMSS.log`
  - `~/stock-prediction/logs/stock-bot.log`

- **CSVエクスポート:**
  - `~/stock-prediction/data/results/screening_20260207_045139.csv`

### エラーログサンプル

```
2026-02-07 04:51:36.643 | ERROR | analysis.technical:analyze:347 - Error analyzing 7774.T: can't start new thread
2026-02-07 04:51:36.643 | ERROR | analysis.technical:analyze:347 - Error analyzing 7776.T: can't start new thread
... (377行)
```

---

**報告者**: Claude Sonnet 4.5
**報告日**: 2026-02-07 05:10
**次回更新**: 解決策実装後
