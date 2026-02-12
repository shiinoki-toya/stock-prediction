# 開発報告書 — Task 3: アラート閾値の設定可能化（Phase 3.4 P4）

**提出日**: 2026-02-11  
**タスク**: Phase 3.4 P4 — 出来高倍率・RSI 閾値を設定で変更可能にする  
**ステータス**: ✅ 完了  
**参照**: [NEXT_DEVELOPMENT_PLAN.md](./NEXT_DEVELOPMENT_PLAN.md) Phase 3.4 P4

---

## 1. 実施内容

- 出来高急増アラートの閾値（3倍／5倍）と RSI の売られ過ぎ・買われ過ぎ閾値（30／70）を、環境変数（.env）および `config.settings` で変更可能にした。
- 既存の挙動はデフォルト値で維持（3.0 / 5.0 / 30 / 70）。運用でチューニングする場合は .env に任意の値を設定する。

---

## 2. 変更ファイル

| ファイル | 変更内容 |
|----------|----------|
| `config/settings.py` | 4項目追加: SCREENING_VOLUME_ALERT_RATIO_LOW, SCREENING_VOLUME_ALERT_RATIO_HIGH, SCREENING_RSI_OVERSOLD, SCREENING_RSI_OVERBOUGHT |
| `core/screener.py` | 出来高アラート・RSI アラート判定で上記設定を参照するよう変更 |
| `analysis/signal_logger.py` | 出来高「強」アラート（volume_alert_high）の分岐で SCREENING_VOLUME_ALERT_RATIO_HIGH を参照 |
| `.env.example` | 上記4項目のコメント付きサンプルを追記 |

---

## 3. 設定項目

| 設定名 | 型 | デフォルト | 説明 |
|--------|-----|-----------|------|
| SCREENING_VOLUME_ALERT_RATIO_LOW | float | 3.0 | 出来高急増「アラート」とする倍率（25日平均の何倍か） |
| SCREENING_VOLUME_ALERT_RATIO_HIGH | float | 5.0 | 出来高急増「強」アラート（volume_alert_high）とする倍率 |
| SCREENING_RSI_OVERSOLD | int | 30 | RSI 売られ過ぎ（この値以下で oversold として記録） |
| SCREENING_RSI_OVERBOUGHT | int | 70 | RSI 買われ過ぎ（この値以上で overbought として記録） |

---

## 4. 確認方法

- デフォルトのまま起動し、従来どおり 3倍／5倍・RSI 30／70 でアラートが動作すること。
- .env に例として `SCREENING_RSI_OVERSOLD=25` を設定し、再起動後に RSI 25 以下で oversold が記録されること（該当銘柄がある場合）。
- `docker compose restart stock-bot` 後、日次ダッシュボード・シグナル記録がエラーなく動作すること。

---

## 5. 備考

- 既存の DB スキーマ・signal_type 名は変更していない。閾値のみ設定で変更可能。
- フォーマッタの「RSI≤30」「RSI≥70」等の表示ラベルは現状のまま（閾値を動的に表示する拡張は今後の検討事項）。

---

**以上、Task 3 完了報告とする。**
