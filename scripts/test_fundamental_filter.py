#!/usr/bin/env python3
"""Test script for FundamentalFilter.

Shows filter pass rates at each stage and score distribution.
"""
import asyncio
import sys
sys.path.insert(0, '/app')

from loguru import logger
from analysis.fundamental_filter import FundamentalFilter
from data.fetchers.fundamental_fetcher import FundamentalFetcher
from data.db.models import DatabaseSchema
from config.settings import settings


async def main():
    logger.info("=" * 70)
    logger.info("Task 3: ファンダメンタルフィルタ テスト")
    logger.info("=" * 70)

    await DatabaseSchema.create_tables(settings.DB_PATH)

    # Load fundamentals from DB
    fetcher = FundamentalFetcher()
    fundamentals = await fetcher.load_from_db()
    logger.info(f"DB から {len(fundamentals)} 件のファンダメンタルデータを取得")

    if not fundamentals:
        logger.error("ファンダメンタルデータがありません。先に Task 2 を実行してください。")
        return

    # === Apply filter ===
    ff = FundamentalFilter()
    passed, stats = ff.apply(fundamentals)

    # === Stage-by-stage report ===
    print()
    print("=" * 70)
    print("フィルタ各段階の通過率")
    print("=" * 70)
    print(f"{'段階':<25} {'通過数':>8} {'通過率':>8}")
    print("-" * 45)
    print(f"{'0. 入力':25s} {stats['total']:>8d} {'100.0%':>8s}")
    print(f"{'1. 安全性フィルタ':25s} {stats['after_safety']:>8d} {stats['safety_pass_rate']:>7.1f}%")
    print(f"{'2. バリューフィルタ':25s} {stats['after_value']:>8d} {stats['value_pass_rate']:>7.1f}%")
    print(f"{'3. 成長性フィルタ':25s} {stats['after_growth']:>8d} {stats['growth_pass_rate']:>7.1f}%")
    print(f"{'4. 低位株フィルタ':25s} {stats['after_lowprice']:>8d} {stats['lowprice_pass_rate']:>7.1f}%")
    print("-" * 45)
    print(f"{'最終通過':25s} {stats['final']:>8d} {stats['final_pass_rate']:>7.1f}%")

    # Check threshold
    print()
    if stats['final'] < 50:
        print("⚠️  最終通過が50未満。MLの学習データが不足する可能性あり → フィルタ緩和を検討")
    elif stats['final'] >= 200:
        print("✅ 200銘柄以上通過。ML学習に十分なデータ量")
    else:
        print(f"🔶 {stats['final']}銘柄通過。ML学習には使えるが、200+が理想的")

    # === Score distribution ===
    print()
    print("=" * 70)
    print("ファンダメンタルスコア分布（フィルタ通過銘柄）")
    print("=" * 70)

    scores = []
    for d in passed:
        s = FundamentalFilter.score_fundamental(d)
        d['fundamental_score'] = s
        scores.append(s)

    if not scores:
        print("通過銘柄なし")
        return

    scores.sort()
    n = len(scores)
    avg = sum(scores) / n
    median = scores[n // 2]
    min_s = scores[0]
    max_s = scores[-1]

    print(f"件数: {n}")
    print(f"平均: {avg:.1f}")
    print(f"中央値: {median:.1f}")
    print(f"最小: {min_s:.1f}")
    print(f"最大: {max_s:.1f}")

    # Histogram
    print()
    bins = [(0, 10), (10, 20), (20, 30), (30, 40), (40, 50),
            (50, 60), (60, 70), (70, 80), (80, 90), (90, 101)]
    print(f"{'スコア帯':>10s} {'件数':>6s} {'割合':>6s}  棒グラフ")
    print("-" * 60)
    for lo, hi in bins:
        count = sum(1 for s in scores if lo <= s < hi)
        pct = count / n * 100 if n else 0
        bar = "█" * int(pct / 2)
        label = f"{lo:2d}-{hi-1:2d}" if hi <= 100 else f"{lo:2d}-100"
        print(f"  {label:>7s}   {count:>5d} {pct:>5.1f}%  {bar}")

    # === Top 20 by score ===
    print()
    print("=" * 70)
    print("ファンダメンタルスコア Top 20")
    print("=" * 70)

    passed_sorted = sorted(passed, key=lambda x: x.get('fundamental_score', 0), reverse=True)
    print(f"{'No':>3} {'銘柄':8s} {'スコア':>6s} {'PER':>7s} {'PBR':>6s} "
          f"{'配当利回':>7s} {'ROE':>6s} {'D/E':>6s} {'売上成長':>7s} {'セクター':20s}")
    print("-" * 90)

    for i, d in enumerate(passed_sorted[:20], 1):
        code = d.get('code', '?').replace('.T', '')
        fs = d.get('fundamental_score', 0)
        pe = d.get('trailing_pe')
        pbr = d.get('price_to_book')
        dy = d.get('dividend_yield')
        roe = d.get('roe')
        de = d.get('debt_to_equity')
        rg = d.get('revenue_growth')
        sector = d.get('sector', '-')

        pe_s = f"{pe:.1f}" if pe is not None else "-"
        pbr_s = f"{pbr:.2f}" if pbr is not None else "-"
        dy_s = f"{dy*100:.1f}%" if dy is not None else "-"
        roe_s = f"{roe*100:.1f}%" if roe is not None else "-"
        de_s = f"{de:.0f}" if de is not None else "-"
        rg_s = f"{rg*100:.1f}%" if rg is not None else "-"

        print(f"{i:3d} {code:8s} {fs:>6.0f} {pe_s:>7s} {pbr_s:>6s} "
              f"{dy_s:>7s} {roe_s:>6s} {de_s:>6s} {rg_s:>7s} {sector:20s}")

    # === Score distribution for ALL stocks (before filter) ===
    print()
    print("=" * 70)
    print("参考: フィルタ前の全銘柄スコア分布")
    print("=" * 70)

    all_scores = [FundamentalFilter.score_fundamental(d) for d in fundamentals]
    all_scores.sort()
    n_all = len(all_scores)
    avg_all = sum(all_scores) / n_all if n_all else 0

    print(f"件数: {n_all}, 平均: {avg_all:.1f}, "
          f"最小: {all_scores[0]:.1f}, 最大: {all_scores[-1]:.1f}")

    print(f"{'スコア帯':>10s} {'件数':>6s} {'割合':>6s}  棒グラフ")
    print("-" * 60)
    for lo, hi in bins:
        count = sum(1 for s in all_scores if lo <= s < hi)
        pct = count / n_all * 100 if n_all else 0
        bar = "█" * int(pct / 2)
        label = f"{lo:2d}-{hi-1:2d}" if hi <= 100 else f"{lo:2d}-100"
        print(f"  {label:>7s}   {count:>5d} {pct:>5.1f}%  {bar}")


if __name__ == "__main__":
    asyncio.run(main())
