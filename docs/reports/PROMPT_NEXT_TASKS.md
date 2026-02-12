# 次タスク実行用プロンプト

以下のブロックをコピーし、Cursor または Claude の新規チャットに貼り付けて実行してください。

---

## プロンプト（コピー用）

```
プロジェクト: /home/shiinoki/stock-prediction（株価予測アプリ、表示は Discord Bot）

【前提】
- Phase 3.3 まで完了。2026-02-11 に以下を実施済み:
  - 報告書一覧の整理（docs/reports/README.md）
  - Phase 3.4 P1: /performance 先頭にシグナル信頼度要約を表示
  - Phase 3.4 P4: アラート閾値（出来高倍率・RSI）の設定可能化
- 次期開発プラン: docs/reports/NEXT_DEVELOPMENT_PLAN.md
- タスク完了時の報告書例: docs/reports/DEVELOPMENT_REPORT_20260211_TASK1.md 〜 TASK3.md

【依頼】
次の実行可能なタスクを実施してください。

1. **Phase 3.4 P2: 複合シグナルの検出・表示**
   - 同一銘柄で同日に複数シグナル（例: RSI oversold + 出来高急増）が出た場合に「複合シグナル」として検出する。
   - ダッシュボードまたは /alert の出力で、複合シグナルを優先して表示する（例: セクション「🔀 複合シグナル」を先頭または目立つ位置に追加）。
   - 実装方針: signal_logger で記録時に同一 date/code のシグナル数を集計する、または screener の generate_daily_dashboard で複合を算出し dashboard にキーを追加 → formatters で表示。既存の signal_type は変えず、表示上の「複合」マークまたは別セクションで対応すること。

2. **Phase 3.4 P3: シグナル重みの設定可能化（任意・余力があれば）**
   - signal_type ごとに「表示優先度」や「アラート対象にするか」を config（または .env）で切り替え可能にする。将来的に実績ベースで重みを変える土台とする。
   - 成果物: config/settings にシグナル種別ごとのフラグまたは重みの定義、screener/formatters または signal_logger で参照。

【開発ルール】
- 今までの開発手順・開発環境に倣う（config/core/analysis/bot のレイヤー、config.settings と .env の利用、既存報告書の文体）。
- タスク終了ごとに、マネージャー提出用の開発報告書を docs/reports/ に作成する。ファイル名: DEVELOPMENT_REPORT_YYYYMMDD_TASKx.md（x は 4, 5, ...）。内容: 実施内容・変更ファイル・変更の要点・確認方法・備考。
- 報告書一覧 docs/reports/README.md の「タスク完了報告書」に、今回作成した報告書を追記する。
- 実行可能なタスクから順に実行し、実装できないもの（例: Discord 実機テスト）は報告書に「要・手動確認」として記載する。
```

---

## プロンプト（短文版・最小指示）

```
/home/shiinoki/stock-prediction は株価予測アプリで、表示は Discord Bot。Phase 3.4 の P1 と P4 は完了済み。

次のタスクを実行せよ:
1) Phase 3.4 P2: 同一銘柄・同日に複数シグナルが出た場合に「複合シグナル」として検出し、ダッシュボードまたは /alert で優先表示する。
2) 余力があれば Phase 3.4 P3: シグナル種別ごとの表示優先度・アラート対象を config で設定可能にする。

開発手順・環境は既存に倣う。タスクごとに docs/reports/ に開発報告書（DEVELOPMENT_REPORT_YYYYMMDD_TASKx.md）を作成し、README のタスク一覧に追記する。
```

---

## 参照ファイル

| 用途 | パス |
|------|------|
| 次期プラン | docs/reports/NEXT_DEVELOPMENT_PLAN.md |
| 報告書例 | docs/reports/DEVELOPMENT_REPORT_20260211_TASK1.md |
| 報告書一覧 | docs/reports/README.md |
| シグナル記録 | analysis/signal_logger.py |
| ダッシュボード生成 | core/screener.py |
| フォーマット | bot/formatters.py, bot/commands.py |
| 設定 | config/settings.py |

---

**最終更新**: 2026-02-11
