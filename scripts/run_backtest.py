#!/usr/bin/env python3
"""
バックテスト実行スクリプト

過去のスクリーニング結果を使って、スコアリングシステムの有効性を検証します。

使用方法:
    python run_backtest.py --start 2026-01-01 --end 2026-01-31 --min-score 60
"""

import asyncio
import sys
import argparse
import json
from datetime import datetime
from pathlib import Path

sys.path.insert(0, '/app')

from loguru import logger
from analysis.backtester import Backtester
from data.db.models import DatabaseSchema
from config.settings import settings


async def export_results_to_json(result, output_dir: Path):
    """Export backtest results to JSON file."""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    json_path = output_dir / f"backtest_{timestamp}.json"

    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)

    logger.info(f"Results exported to: {json_path}")
    return json_path


async def export_trades_to_csv(result, output_dir: Path):
    """Export trade records to CSV file."""
    import csv

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    csv_path = output_dir / f"backtest_trades_{timestamp}.csv"

    if not result.trades:
        logger.warning("No trades to export")
        return None

    fieldnames = [
        'code', 'name', 'entry_date', 'entry_price', 'entry_score', 'entry_signal',
        'exit_date', 'exit_price', 'holding_days', 'return_pct', 'profit_loss', 'exit_reason'
    ]

    with open(csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for trade in result.trades:
            writer.writerow(trade.to_dict())

    logger.info(f"Trades exported to: {csv_path}")
    return csv_path


async def print_trade_summary(result):
    """Print detailed trade summary."""
    if not result.trades:
        logger.info("No trades executed")
        return

    logger.info("")
    logger.info("=" * 100)
    logger.info("取引詳細")
    logger.info("=" * 100)

    # Print header
    logger.info(f"{'No':3s} {'銘柄コード':8s} {'銘柄名':20s} {'エントリー日':12s} {'エグジット日':12s} "
                f"{'保有日数':6s} {'リターン':8s} {'損益':12s} {'理由':20s}")
    logger.info("-" * 100)

    # Print trades
    for i, trade in enumerate(result.trades, 1):
        code = trade.code.replace('.T', '')
        name = trade.name[:20].ljust(20)
        entry_date = trade.entry_date
        exit_date = trade.exit_date
        holding_days = f"{trade.holding_days}日".rjust(6)
        return_pct = f"{trade.return_pct:+.2f}%".rjust(8)
        profit_loss = f"¥{trade.profit_loss:,.0f}".rjust(12)
        exit_reason = trade.exit_reason[:20].ljust(20)

        logger.info(f"{i:3d} {code:8s} {name} {entry_date:12s} {exit_date:12s} "
                    f"{holding_days} {return_pct} {profit_loss} {exit_reason}")

    logger.info("=" * 100)
    logger.info("")

    # Print top performers
    logger.info("トップ10（利益順）:")
    top_winners = sorted(result.trades, key=lambda t: t.profit_loss, reverse=True)[:10]
    for i, trade in enumerate(top_winners, 1):
        logger.info(f"  {i:2d}. {trade.code.replace('.T', ''):8s} {trade.name[:20]:20s} "
                    f"{trade.return_pct:+6.2f}%  ¥{trade.profit_loss:,.0f}")

    logger.info("")
    logger.info("ワースト10（損失順）:")
    top_losers = sorted(result.trades, key=lambda t: t.profit_loss)[:10]
    for i, trade in enumerate(top_losers, 1):
        logger.info(f"  {i:2d}. {trade.code.replace('.T', ''):8s} {trade.name[:20]:20s} "
                    f"{trade.return_pct:+6.2f}%  ¥{trade.profit_loss:,.0f}")

    logger.info("")


async def main():
    """メイン関数"""
    parser = argparse.ArgumentParser(description='株式スクリーニングのバックテスト')
    parser.add_argument('--start', type=str, required=True, help='開始日 (YYYY-MM-DD)')
    parser.add_argument('--end', type=str, required=True, help='終了日 (YYYY-MM-DD)')
    parser.add_argument('--min-score', type=float, default=60.0, help='最小スコア (デフォルト: 60.0)')
    parser.add_argument('--holding-days', type=int, default=5, help='保有日数 (デフォルト: 5)')
    parser.add_argument('--stop-loss', type=float, default=-10.0, help='損切りパーセント (デフォルト: -10.0)')
    parser.add_argument('--take-profit', type=float, default=15.0, help='利確パーセント (デフォルト: 15.0)')
    parser.add_argument('--position-size', type=float, default=100000.0, help='ポジションサイズ (デフォルト: 100,000円)')
    parser.add_argument('--max-positions', type=int, default=5, help='最大同時ポジション数 (デフォルト: 5)')
    parser.add_argument('--export', action='store_true', help='結果をエクスポート')

    args = parser.parse_args()

    logger.info("=" * 80)
    logger.info("バックテスト実行スクリプト")
    logger.info("=" * 80)
    logger.info("")

    # Initialize database
    logger.info("データベース初期化中...")
    await DatabaseSchema.create_tables(settings.DB_PATH)
    logger.info("✅ データベース初期化完了")
    logger.info("")

    # Create backtester
    backtester = Backtester(
        min_score=args.min_score,
        holding_days=args.holding_days,
        stop_loss_pct=args.stop_loss,
        take_profit_pct=args.take_profit,
        position_size=args.position_size,
    )

    # Run backtest
    result = await backtester.run(
        start_date=args.start,
        end_date=args.end,
        max_positions=args.max_positions,
    )

    # Print detailed trade summary
    await print_trade_summary(result)

    # Export results if requested
    if args.export:
        output_dir = Path("/app/data/results")
        output_dir.mkdir(parents=True, exist_ok=True)

        logger.info("")
        logger.info("結果をエクスポート中...")
        await export_results_to_json(result, output_dir)
        await export_trades_to_csv(result, output_dir)
        logger.info("✅ エクスポート完了")

    # Print final summary
    logger.info("")
    logger.info("=" * 80)
    logger.info("バックテスト完了")
    logger.info("=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
