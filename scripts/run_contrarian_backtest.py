#!/usr/bin/env python3
"""
Phase 1.5: 逆張り戦略バックテスト

Phase 1.4 で判明した「高スコア = 過熱 = 反落リスク」の仮説を検証。
低スコア銘柄（売られ過ぎ）を買う逆張り戦略をテストする。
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
    logger.info("Phase 1.5: 逆張り戦略バックテスト")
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

    # === テスト1: 逆張り基本 (30+/10日) ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト1: 逆張り基本（スコア30+, 10日保有, -7%/+15%）")
    logger.info("█" * 80)
    logger.info("")

    bt1 = Backtester(
        min_score=30.0,
        holding_days=10,
        stop_loss_pct=-7.0,
        take_profit_pct=15.0,
        position_size=100000.0,
        contrarian_mode=True,  # 逆張り: 低スコアを選択
    )
    results['contrarian_basic'] = await bt1.run(
        start_date=start_date,
        end_date=end_date,
        max_positions=5,
        random_select=False,
    )

    # === テスト2: 逆張り長期 (30+/15日) ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト2: 逆張り長期（スコア30+, 15日保有, -10%/+20%）")
    logger.info("█" * 80)
    logger.info("")

    bt2 = Backtester(
        min_score=30.0,
        holding_days=15,
        stop_loss_pct=-10.0,
        take_profit_pct=20.0,
        position_size=100000.0,
        contrarian_mode=True,
    )
    results['contrarian_long'] = await bt2.run(
        start_date=start_date,
        end_date=end_date,
        max_positions=5,
        random_select=False,
    )

    # === テスト3: 逆張りアグレッシブ (30+/10日, 狭い損益幅) ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト3: 逆張りアグレッシブ（スコア30+, 10日保有, -5%/+10%）")
    logger.info("█" * 80)
    logger.info("")

    bt3 = Backtester(
        min_score=30.0,
        holding_days=10,
        stop_loss_pct=-5.0,
        take_profit_pct=10.0,
        position_size=100000.0,
        contrarian_mode=True,
    )
    results['contrarian_aggressive'] = await bt3.run(
        start_date=start_date,
        end_date=end_date,
        max_positions=5,
        random_select=False,
    )

    # === テスト4: 順張り比較 (60+/10日) - Phase 1.4の順張り戦略 ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト4: 順張り比較（スコア60+, 10日保有, -7%/+15%）")
    logger.info("█" * 80)
    logger.info("")

    bt4 = Backtester(
        min_score=60.0,
        holding_days=10,
        stop_loss_pct=-7.0,
        take_profit_pct=15.0,
        position_size=100000.0,
        contrarian_mode=False,  # 順張り: 高スコアを選択
    )
    results['momentum_comparison'] = await bt4.run(
        start_date=start_date,
        end_date=end_date,
        max_positions=5,
        random_select=False,
    )

    # === テスト5: ランダムベースライン (全/10日) ===
    logger.info("")
    logger.info("█" * 80)
    logger.info("テスト5: ランダムベースライン（全銘柄, 10日保有, -7%/+15%）")
    logger.info("█" * 80)
    logger.info("")

    bt5 = Backtester(
        min_score=0.0,
        holding_days=10,
        stop_loss_pct=-7.0,
        take_profit_pct=15.0,
        position_size=100000.0,
    )
    results['random'] = await bt5.run(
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
    print(f"{'テスト':<35} {'取引数':>6} {'勝率':>6} {'平均R':>8} {'累計R':>8} {'SR':>6} {'PF':>6} {'DD':>6}")
    print("-" * 80)

    test_names = [
        ("1:逆張り基本(30+/10日/-7/+15)", 'contrarian_basic'),
        ("2:逆張り長期(30+/15日/-10/+20)", 'contrarian_long'),
        ("3:逆張りアグレ(30+/10日/-5/+10)", 'contrarian_aggressive'),
        ("4:順張り比較(60+/10日/-7/+15)", 'momentum_comparison'),
        ("5:ランダム(全/10日/-7/+15)", 'random'),
    ]

    for name, key in test_names:
        r = results[key]
        print(f"{name:<35} {r.total_trades:>6d} {r.win_rate:>5.1f}% {r.average_return:>+7.2f}% "
              f"{r.total_return:>+7.2f}% {r.sharpe_ratio:>5.2f} "
              f"{r.profit_factor:>5.2f} {r.max_drawdown:>5.2f}%")

    # === 判定 ===
    logger.info("")
    logger.info("=" * 80)
    logger.info("【判定】")
    logger.info("=" * 80)

    # Best contrarian strategy
    contrarian_strategies = ['contrarian_basic', 'contrarian_long', 'contrarian_aggressive']
    best_contrarian_key = max(contrarian_strategies, key=lambda k: results[k].sharpe_ratio)
    best_contrarian = results[best_contrarian_key]

    random_sr = results['random'].sharpe_ratio
    momentum_sr = results['momentum_comparison'].sharpe_ratio

    logger.info(f"最良の逆張り戦略: {best_contrarian_key}")
    logger.info(f"  SR: {best_contrarian.sharpe_ratio:.2f}, Return: {best_contrarian.total_return:+.2f}%, Win: {best_contrarian.win_rate:.1f}%")
    logger.info("")

    if best_contrarian.sharpe_ratio > random_sr + 0.1:
        logger.info("✅ 逆張り戦略が有効（ランダムを大きく上回っている）")
        logger.info(f"   逆張りSR: {best_contrarian.sharpe_ratio:.2f} vs ランダムSR: {random_sr:.2f} (差: {best_contrarian.sharpe_ratio - random_sr:+.2f})")
    elif best_contrarian.sharpe_ratio > random_sr:
        logger.info("⚠️ 逆張り戦略は微弱（ランダムとほぼ同等）")
        logger.info(f"   逆張りSR: {best_contrarian.sharpe_ratio:.2f} vs ランダムSR: {random_sr:.2f} (差: {best_contrarian.sharpe_ratio - random_sr:+.2f})")
    else:
        logger.info("❌ 逆張り戦略に予測力なし（ランダム以下）")
        logger.info(f"   逆張りSR: {best_contrarian.sharpe_ratio:.2f} vs ランダムSR: {random_sr:.2f} (差: {best_contrarian.sharpe_ratio - random_sr:+.2f})")

    logger.info("")
    logger.info("【順張りとの比較】")
    if best_contrarian.sharpe_ratio > momentum_sr:
        logger.info("✅ 逆張りが順張りより優れている")
        logger.info(f"   逆張りSR: {best_contrarian.sharpe_ratio:.2f} vs 順張りSR: {momentum_sr:.2f} (差: {best_contrarian.sharpe_ratio - momentum_sr:+.2f})")
    else:
        logger.info("❌ 順張りが逆張りより優れている")
        logger.info(f"   逆張りSR: {best_contrarian.sharpe_ratio:.2f} vs 順張りSR: {momentum_sr:.2f} (差: {best_contrarian.sharpe_ratio - momentum_sr:+.2f})")

    # トレード詳細をCSVエクスポート
    output_dir = Path("/app/data/results")
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime('%Y%m%d')
    for name, key in test_names:
        r = results[key]
        csv_path = output_dir / f"backtest_phase15_{key}_{timestamp}.csv"
        export_trades(r.trades, str(csv_path))

    logger.info("")
    logger.info("=" * 80)
    logger.info("全テスト完了")
    logger.info("=" * 80)

    # 最良の逆張り戦略の全トレード詳細を表示
    logger.info("")
    logger.info("=" * 80)
    logger.info(f"【最良の逆張り戦略: {best_contrarian_key} の全トレード詳細】")
    logger.info("=" * 80)

    if best_contrarian.trades:
        print(f"{'No':>3} {'銘柄':8s} {'スコア':>5s} {'エントリー日':12s} {'エグジット日':12s} "
              f"{'保有日数':>6s} {'リターン':>8s} {'損益':>12s} {'理由':30s}")
        print("-" * 105)

        for i, trade in enumerate(best_contrarian.trades, 1):
            code = trade.code.replace('.T', '')
            print(f"{i:3d} {code:8s} {trade.entry_score:>5.1f} {trade.entry_date:12s} {trade.exit_date:12s} "
                  f"{trade.holding_days:6d}日 {trade.return_pct:+7.2f}% "
                  f"¥{trade.profit_loss:>11,.0f} {trade.exit_reason:30s}")
    else:
        logger.warning("取引なし")


if __name__ == "__main__":
    asyncio.run(main())
