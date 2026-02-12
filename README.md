# 株価予測Bot - Phase 1 MVP

低位株（1,000円以下）を自動スクリーニングし、テクニカル分析に基づいた投資候補を抽出するシステム。

## 🚀 クイックスタート

### スタンドアロンモード（即座に実行）
```bash
cd ~/stock-prediction
docker compose up -d
docker compose logs -f stock-bot
```

### Discord Botモード（本番運用）
```bash
# 1. Discord Bot Tokenを取得
# https://discord.com/developers/applications

# 2. .envファイルを編集
vim .env
# DISCORD_BOT_TOKEN=your_token_here
# DISCORD_CHANNEL_ID=your_channel_id

# 3. コンテナ再起動
docker compose down
docker compose up -d
```

## 📊 主要機能

### データ取得
- 東証上場銘柄の自動取得
- 株価・出来高フィルタリング（50円〜1,000円、10万株以上）
- yfinanceによる日足OHLCVデータ取得

### テクニカル分析
- SMA (5, 25, 75)
- EMA (12, 26)
- MACD (12, 26, 9)
- RSI (14)
- ボリンジャーバンド (20, ±2σ)
- 出来高分析、OBV

### スクリーニング
- 0-100点のスコアリングシステム
- 逐次処理による安定した分析（スレッド枯渇対策）
- 買い/売りシグナル自動判定
- 100銘柄ごとの進捗表示

### Discord Bot
- `/analyze {銘柄コード}` - 個別分析
- `/screen` - スクリーニング実行
- `/universe` - 母集団情報
- `/help` - ヘルプ

### 自動実行（2段階スクリーニング）
- **Stage 1（3:00 AM）**: データ取得・更新
  - JPX銘柄リスト取得（キャッシング）
  - 低位株フィルタリング（キャッシング）
  - OHLCVデータ更新（差分更新）
- **Stage 2（8:30 AM）**: 分析・通知
  - テクニカル分析実行（キャッシュデータ使用）
  - 結果を自動でDiscordに投稿

### バックテスト
- 過去のスクリーニング結果を検証
- パフォーマンス指標計算（勝率、シャープレシオ、プロフィットファクター）
- CSV/JSONエクスポート機能
- ルックバック・バイアス防止

## 🏗️ プロジェクト構成

```
stock-prediction/
├── config/              # 設定管理
├── data/               # データ取得・保存
│   ├── db/            # データベース
│   └── fetchers/      # データ取得
├── analysis/           # テクニカル分析
├── core/              # スクリーニングエンジン
├── bot/               # Discord Bot
├── jobs/              # スケジューラー
├── main.py            # エントリーポイント
├── .env               # 環境変数
├── docker-compose.yml # Docker設定
└── requirements.txt   # Python依存関係
```

## 📈 実行例

```
━━━━━━━━━━━━━━━━━━━━━━━━
📊 低位株スクリーニング結果 (2026-02-07)
━━━━━━━━━━━━━━━━━━━━━━━━

対象: 株価50～1000円
      出来高100,000株以上
      スコア60.0点以上

母集団: 0銘柄
通過: 1銘柄
平均スコア: 65.79
処理時間: 2.51秒

🔵 買い検討 6758.T - ソニーグループ
   スコア: 65.79
   株価: 3507円
   出来高: 45,791,100株
   理由:
   - MACDクロス
   - RSI反転（売られ過ぎから回復）
   - 出来高増加（2.1倍）
   - OBV上昇トレンド
```

## 🔧 運用コマンド

```bash
# 状態確認
docker compose ps

# ログ確認
docker compose logs -f stock-bot

# 停止
docker compose stop

# 再起動
docker compose restart stock-bot

# リソース確認
docker stats shiinoki_2026 --no-stream
```

## 📝 設定ファイル (.env)

```bash
# Discord設定
DISCORD_BOT_TOKEN=          # Discordボットトークン
DISCORD_CHANNEL_ID=0        # 投稿先チャンネルID

# ログ設定
LOG_LEVEL=INFO              # ログレベル

# データベース
DB_PATH=/app/data/db/stock.db

# スクリーニング条件
SCREENING_MAX_PRICE=1000    # 最大株価
SCREENING_MIN_PRICE=50      # 最小株価
SCREENING_MIN_VOLUME=100000 # 最小出来高

# タイムゾーン
TZ=Asia/Tokyo
```

## 📊 技術スタック

- **言語**: Python 3.11
- **コンテナ**: Docker 28.4.0, Compose v2.39.4
- **データ取得**: yfinance 1.1.0
- **データベース**: SQLite + aiosqlite
- **Bot**: discord.py 2.6.4
- **スケジューラー**: APScheduler 3.11.2
- **ロギング**: loguru 0.7.3
- **分析**: pandas 3.0.0, numpy 2.4.2

## 🎯 スコアリングシステム

| シグナル | 配点 | 検出条件 |
|---------|------|---------|
| ゴールデンクロス | +20点 | SMA5がSMA25を上抜け |
| MACDクロス | +15点 | MACDがシグナルを上抜け |
| RSI反転 | +15点 | RSI<30から回復 |
| 出来高急増 | +25点 | 25日平均の3倍以上 |
| ボリンジャーブレイク | +10点 | スクイーズ後の上抜け |
| OBV上昇 | +10点 | OBVが移動平均を上回る |
| SMA25上抜け | +5点 | 価格がSMA25を上回る |

**判定基準:**
- 75点以上: 🟢 強い買いシグナル
- 60点以上: 🔵 買い検討
- 40-60点: ⚪ 中立
- 25-40点: 🟡 注意
- 25点以下: 🔴 売りシグナル

## 📚 ドキュメント

### 開発レポート
- **📊 開発状況報告書（最新）**: [Phase 1.2 完了報告](docs/reports/DEVELOPMENT_STATUS_REPORT_20260207_PHASE1.2.md)
- **📁 レポート一覧**: [docs/reports/](docs/reports/)
  - [Phase 1.2 安定運用改善・バックテスト基盤構築](docs/reports/DEVELOPMENT_STATUS_REPORT_20260207_PHASE1.2.md)
  - [Phase 1.1 スレッド問題解決](docs/reports/DEVELOPMENT_STATUS_REPORT_20260207.md)
  - [Phase 1.1 スレッド問題報告書](docs/reports/PHASE1.1_THREADING_ISSUE_REPORT.md)
  - [Phase 1.0 修正報告書](docs/reports/PHASE1_FIXES_REPORT.md)
  - [プロジェクト報告書](docs/reports/PROJECT_REPORT.md)

### 設計ドキュメント
- **アーキテクチャ設計**: [stock-prediction-bot-architecture.md](stock-prediction-bot-architecture.md)

## 🔒 セキュリティ

- 専用Dockerコンテナで環境分離
- 専用ネットワーク（shiinoki-2026-net）
- リソース制限（CPU 8コア、メモリ 256GB）
- .gitignore による機密情報保護

## 📈 パフォーマンス（Phase 1.2実測値）

### 全銘柄スクリーニング処理時間

| フェーズ | 合計時間 | JPX取得 | フィルタリング | OHLCV取得 | 分析 |
|---------|---------|---------|--------------|-----------|------|
| **Phase 1.2（初回）** | 11分31秒 | 0.53秒 | 8分45秒 | 2分41秒 | 5.1秒 |
| **Phase 1.2（キャッシュヒット）** | 5.11秒 | 0.01秒 | 0.00秒 | 0.00秒 | 5.1秒 |

**改善率**: 135x高速化（11分31秒 → 5.11秒）

### 2段階スクリーニング（本番運用）

| 実行時刻 | 処理内容 | 処理時間 |
|---------|---------|---------|
| 3:00 AM | データ取得（Stage 1） | 0.04秒（キャッシュヒット時） |
| 8:30 AM | 分析・通知（Stage 2） | 5.21秒 |

**ユーザー体感改善**: 11分31秒 → 5.21秒（**132x高速化**）

### その他の指標

- **分析成功率**: 100%（エラー0件）
- **スレッド安定性**: ✅ スレッド枯渇問題完全解決
- **キャッシュヒット率**: 100%（2回目以降）
- **バックテスト**: ✅ 実装完了

## 🚧 既知の制約と課題

### ✅ 解決済み（Phase 1.2）
1. ~~並列処理によるスレッド枯渇問題~~ → 逐次処理に変更（Phase 1.1）
2. ~~テクニカル分析の80.7%失敗率~~ → 100%成功率達成（Phase 1.1）
3. ~~データベース初期化エラー~~ → 自動初期化実装（Phase 1.1）
4. ~~CSV出力の株価データが0円~~ → データマッピング修正（Phase 1.2 P0）
5. ~~フィルタリング処理時間が長い~~ → 日次キャッシング実装（Phase 1.2 P1-3）
6. ~~JPX銘柄リスト取得が遅い~~ → 日次キャッシング実装（Phase 1.2 P1-1）
7. ~~OHLCVデータの重複取得~~ → 差分更新実装（Phase 1.2 P1-2）
8. ~~朝のスクリーニングが遅い~~ → 2段階スクリーニング実装（Phase 1.2 P2）

### 🔧 既知の制約（仕様）
1. **yfinanceレート制限** - バッチ間に2秒の待機時間（外部API制約）
2. **データ鮮度** - 2段階スクリーニングでは5.5時間前のデータ使用（許容範囲）
3. **対応市場** - 日本市場のみ（JPX銘柄リスト使用）

### 📋 今後の改善予定（Phase 2以降）
1. 機械学習モデル統合（LSTM価格予測）
2. GPU活用（RTX PRO 6000 Ada）
3. ファンダメンタル分析の追加
4. Webダッシュボード構築

## 🔄 今後の予定

### ✅ Phase 1.2: 安定運用改善・バックテスト基盤構築（完了）
- ✅ CSV株価0円問題解決
- ✅ JPX銘柄リスト日次キャッシング（80.3x高速化）
- ✅ OHLCVデータ差分更新
- ✅ フィルタリング済み母集団キャッシング（35,602x高速化）
- ✅ スクリーニング結果のDB保存
- ✅ 2段階スクリーニング実装（132x高速化）
- ✅ バックテスト基盤構築

### Phase 2: 機械学習統合（計画中）
- GPU活用（RTX PRO 6000 Ada）
- LSTMによる価格予測モデル
- バックテストとの統合
- パラメータ最適化

### Phase 3: 高度な分析（計画中）
- ファンダメンタル分析
- センチメント分析
- セクター分析
- ポートフォリオ最適化

### Phase 4: UI/UX改善（計画中）
- Webダッシュボード
- チャート可視化
- リアルタイム通知
- モバイル対応

## 📞 サポート

### トラブルシューティング

**コンテナが起動しない:**
```bash
docker compose down
docker compose build --no-cache
docker compose up -d
```

**データベースエラー:**
```bash
rm ~/stock-prediction/data/db/*.db
docker compose restart stock-bot
```

**ログ確認:**
```bash
docker compose logs stock-bot --tail 100
cat ~/stock-prediction/logs/stock-bot.log
```

## 📄 ライセンス

研究室内部使用のため、ライセンスは未設定。

## 👥 貢献者

- **開発**: Claude Sonnet 4.5
- **プロジェクトマネージャー**: shiinoki
- **環境**: 研究室共有GPUサーバー (gpuserver-crest2025)

## 🎉 謝辞

このプロジェクトは、研究室の共有インフラを活用して開発されました。
既存環境への影響なく、完全に独立したシステムとして稼働しています。

---

**Version**: 1.2.0
**Last Updated**: 2026-02-07
**Phase**: Phase 1.2 Complete
**Status**: ✅ Production Ready with Backtesting
