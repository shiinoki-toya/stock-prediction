#!/usr/bin/env python3
"""
実データでのバックテスト実行スクリプト

複数のパラメータ組み合わせでバックテストを回し、
スコアリングの有効性を多角的に検証する。
"""

import asyncio
import sys
import os
from datetime import datetime, timedelta
from pathlib import Path
import csv

sys.path.insert(0, '/app')

# Limit threading in numerical libraries
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('MKL_NUM_THREADS', '1')

from loguru import logger
from analysis.backtester import Backtester, BacktestResult
from data.db.models import DatabaseSchema
from config.settings import settings


def export_trades(trades, output_path: str):
    """Export trade records to CSV."""
    if not trades:
        logger.warning(f"No trades to export to {output_path}")
        return

    fieldnames = [
        'code', 'name', 'entry_date', 'entry_price', 'entry_score', 'entry_signal',
        'exit_date', 'exit_price', 'holding_days', 'return_pct', 'profit_loss', 'exit_reason'
    ]

    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for trade in trades:
            writer.writerow(trade.to_dict())

    logger.info(f"Exported {len(trades)} trades to {output_path}")


async def main():
    """メイン関数"""
    logger.info("=" * 80)
    logger.info("実データバックテスト - スコアリング有効性検証")
    logger.info("=" * 80)
    logger.info("")

    # Initialize database
    await DatabaseSchema.create_tables(settings.DB_PATH)

    # Calculate backtest period
    # Data available: 2025-09-09 ~ 2026-02-06
    # Need 75 days for indicators, so start from 2025-11-23
    data_start = datetime(2025, 9, 9)
    backtest_start = data_start + timedelta(days=75)
    backtest_end = datetime(2026, 2, 6)

    start_date = backtest_start.strftime('%Y-%m-%d')
    end_date = backtest_end.strftime('%Y-%m-%d')

    logger.info(f"データ期間: 2025-09-09 ~ 2026-02-06")
    logger.info(f"バックテスト期間: {start_date} ~ {end_date}")
    logger.info(f"期間: {(backtest_end - backtest_start).days}日間")
    logger.info("")

    results = {}

    # === テスト1: 基本設定 ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト1: 基本設定（スコア60+, 5日保有）")
    logger.info("█" * 80)
    logger.info("")

    bt1 = Backtester(
        min_score=60.0,
        holding_days=5,
        stop_loss_pct=-5.0,
        take_profit_pct=10.0,
        position_size=100000.0,
    )
    results['basic'] = await bt1.run(
        start_date=start_date,
        end_date=end_date,
        max_positions=5,
        random_select=False,
    )

    # === テスト2: スコア閾値を下げる ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト2: 閾値緩和（スコア40+, 5日保有）")
    logger.info("█" * 80)
    logger.info("")

    bt2 = Backtester(
        min_score=40.0,
        holding_days=5,
        stop_loss_pct=-5.0,
        take_profit_pct=10.0,
        position_size=100000.0,
    )
    results['relaxed'] = await bt2.run(
        start_date=start_date,
        end_date=end_date,
        max_positions=5,
        random_select=False,
    )

    # === テスト3: 保有期間を変える ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト3: 長期保有（スコア60+, 10日保有）")
    logger.info("█" * 80)
    logger.info("")

    bt3 = Backtester(
        min_score=60.0,
        holding_days=10,
        stop_loss_pct=-5.0,
        take_profit_pct=10.0,
        position_size=100000.0,
    )
    results['longhold'] = await bt3.run(
        start_date=start_date,
        end_date=end_date,
        max_positions=5,
        random_select=False,
    )

    # === テスト4: ランダムベースライン ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト4: ランダムベースライン（全銘柄からランダム, 5日保有）")
    logger.info("█" * 80)
    logger.info("")

    bt4 = Backtester(
        min_score=0.0,  # No score filter
        holding_days=5,
        stop_loss_pct=-5.0,
        take_profit_pct=10.0,
        position_size=100000.0,
    )
    results['random'] = await bt4.run(
        start_date=start_date,
        end_date=end_date,
        max_positions=5,
        random_select=True,
        random_seed=42,
    )

    # === 比較サマリー ===
    logger.info("")
    logger.info("=" * 80)
    logger.info("比較サマリー")
    logger.info("=" * 80)
    print(f"{'テスト':<30} {'取引数':>6} {'勝率':>6} {'平均R':>8} {'累計R':>8} {'SR':>6} {'PF':>6} {'DD':>6}")
    print("-" * 80)

    test_names = [
        ("1:基本(60+/5日)", 'basic'),
        ("2:閾値緩和(40+/5日)", 'relaxed'),
        ("3:長期(60+/10日)", 'longhold'),
        ("4:ランダム(全/5日)", 'random'),
    ]

    for name, key in test_names:
        r = results[key]
        print(f"{name:<30} {r.total_trades:>6d} {r.win_rate:>5.1f}% {r.average_return:>+7.2f}% "
              f"{r.total_return:>+7.2f}% {r.sharpe_ratio:>5.2f} "
              f"{r.profit_factor:>5.2f} {r.max_drawdown:>5.2f}%")

    # === 判定 ===
    logger.info("")
    logger.info("=" * 80)
    logger.info("【判定】")
    logger.info("=" * 80)

    basic_sr = results['basic'].sharpe_ratio
    random_sr = results['random'].sharpe_ratio

    if basic_sr > random_sr + 0.1:
        logger.info("✅ スコアリングに予測力あり（ランダムを上回っている）")
        logger.info(f"   基本SR: {basic_sr:.2f} vs ランダムSR: {random_sr:.2f} (差: {basic_sr - random_sr:+.2f})")
    elif basic_sr > random_sr:
        logger.info("⚠️ スコアリングの予測力は微弱（ランダムとほぼ同等）")
        logger.info(f"   基本SR: {basic_sr:.2f} vs ランダムSR: {random_sr:.2f} (差: {basic_sr - random_sr:+.2f})")
    else:
        logger.info("❌ スコアリングに予測力なし（ランダム以下）→ ロジック見直し必要")
        logger.info(f"   基本SR: {basic_sr:.2f} vs ランダムSR: {random_sr:.2f} (差: {basic_sr - random_sr:+.2f})")

    # トレード詳細をCSVエクスポート
    output_dir = Path("/app/data/results")
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime('%Y%m%d')
    for name, key in test_names:
        r = results[key]
        csv_path = output_dir / f"backtest_{key}_{timestamp}.csv"
        export_trades(r.trades, str(csv_path))

    logger.info("")
    logger.info("=" * 80)
    logger.info("全テスト完了")
    logger.info("=" * 80)

    # テスト1の全トレード詳細を表示
    logger.info("")
    logger.info("=" * 80)
    logger.info("【テスト1: 基本設定の全トレード詳細】")
    logger.info("=" * 80)

    if results['basic'].trades:
        print(f"{'No':>3} {'銘柄':8s} {'エントリー日':12s} {'エグジット日':12s} "
              f"{'保有日数':>6s} {'リターン':>8s} {'損益':>12s} {'理由':30s}")
        print("-" * 100)

        for i, trade in enumerate(results['basic'].trades, 1):
            code = trade.code.replace('.T', '')
            print(f"{i:3d} {code:8s} {trade.entry_date:12s} {trade.exit_date:12s} "
                  f"{trade.holding_days:6d}日 {trade.return_pct:+7.2f}% "
                  f"¥{trade.profit_loss:>11,.0f} {trade.exit_reason:30s}")
    else:
        logger.warning("取引なし")


if __name__ == "__main__":
    asyncio.run(main())
