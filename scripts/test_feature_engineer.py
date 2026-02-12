#!/usr/bin/env python3
"""Test script for FeatureEngineer.

Shows feature coverage, distributions, and correlations with forward returns.
"""
import asyncio
import sys
import os
sys.path.insert(0, '/app')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('MKL_NUM_THREADS', '1')

import numpy as np
import pandas as pd
from loguru import logger

from analysis.feature_engineer import FeatureEngineer
from data.db.repository import StockRepository
from data.db.models import DatabaseSchema
from config.settings import settings


async def main():
    logger.info("=" * 70)
    logger.info("Task 4: 特徴量エンジニアリング テスト")
    logger.info("=" * 70)

    await DatabaseSchema.create_tables(settings.DB_PATH)

    repo = StockRepository(settings.DB_PATH)
    fe = FeatureEngineer()

    # Get all stock codes
    import aiosqlite
    async with aiosqlite.connect(settings.DB_PATH) as db:
        async with db.execute(
            "SELECT DISTINCT code FROM stocks WHERE code NOT LIKE '100_.T' ORDER BY code"
        ) as cursor:
            codes = [row[0] for row in await cursor.fetchall()]

    logger.info(f"対象銘柄数: {len(codes)}")

    # Load all fundamentals
    fundamentals_list = await repo.get_fundamentals()
    fund_map = {f['code']: f for f in fundamentals_list}
    logger.info(f"ファンダメンタルデータ: {len(fund_map)} 銘柄")

    # Process a sample of stocks
    sample_size = min(50, len(codes))
    sample_codes = codes[:sample_size]

    all_features = []
    all_targets = []
    success = 0
    errors = 0

    for code in sample_codes:
        prices = await repo.get_daily_prices(code)
        if not prices or len(prices) < 80:
            errors += 1
            continue

        df = pd.DataFrame([{
            'date': p.date, 'open': p.open, 'high': p.high,
            'low': p.low, 'close': p.close, 'volume': p.volume,
        } for p in prices])
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date').reset_index(drop=True)

        fund = fund_map.get(code)

        # Compute features at the latest point (using all data)
        features = fe.compute_all_features(df, fund)
        features['code'] = code
        all_features.append(features)

        # Compute target at day -15 (so we have 10-day forward return)
        if len(df) >= 90:
            target_idx = len(df) - 11
            sub_df = df.iloc[:target_idx + 1].reset_index(drop=True)
            feat_at_target = fe.compute_all_features(sub_df, fund)
            target = fe.compute_target(df, target_idx, horizon=10)
            if target is not None:
                feat_at_target['code'] = code
                feat_at_target['target_return_10d'] = target
                all_targets.append(feat_at_target)

        success += 1

    logger.info(f"処理完了: 成功={success}, エラー={errors}")

    # === Feature coverage ===
    print()
    print("=" * 70)
    print(f"特徴量カバレッジ ({success} 銘柄)")
    print("=" * 70)

    feat_df = pd.DataFrame(all_features)
    print(f"{'特徴量':<25s} {'非NaN':>6s} {'カバー率':>8s} {'平均':>12s} {'標準偏差':>12s} {'最小':>12s} {'最大':>12s}")
    print("-" * 95)

    for feat in FeatureEngineer.ALL_FEATURES:
        if feat in feat_df.columns:
            col = feat_df[feat]
            non_null = col.notna().sum()
            pct = non_null / len(feat_df) * 100
            if non_null > 0:
                mean = col.mean()
                std = col.std()
                mn = col.min()
                mx = col.max()
                print(f"{feat:<25s} {non_null:>5d} {pct:>7.1f}% {mean:>12.4f} {std:>12.4f} {mn:>12.4f} {mx:>12.4f}")
            else:
                print(f"{feat:<25s} {non_null:>5d} {pct:>7.1f}%")
        else:
            print(f"{feat:<25s}    N/A")

    total_features = len(FeatureEngineer.ALL_FEATURES)
    avg_coverage = sum(
        feat_df[f].notna().sum() / len(feat_df) * 100
        for f in FeatureEngineer.ALL_FEATURES if f in feat_df.columns
    ) / total_features
    print(f"\n平均カバー率: {avg_coverage:.1f}%")
    print(f"特徴量数: {total_features}")

    # === Correlation with target ===
    if all_targets:
        print()
        print("=" * 70)
        print(f"特徴量と10日後リターンの相関 ({len(all_targets)} サンプル)")
        print("=" * 70)

        target_df = pd.DataFrame(all_targets)
        target_col = target_df['target_return_10d']

        correlations = []
        for feat in FeatureEngineer.ALL_FEATURES:
            if feat in target_df.columns:
                valid = target_df[[feat, 'target_return_10d']].dropna()
                if len(valid) >= 10:
                    corr = valid[feat].corr(valid['target_return_10d'])
                    correlations.append((feat, corr, len(valid)))

        correlations.sort(key=lambda x: abs(x[1]), reverse=True)

        print(f"{'特徴量':<25s} {'相関係数':>10s} {'サンプル数':>10s} {'判定':>10s}")
        print("-" * 60)
        for feat, corr, n in correlations:
            if abs(corr) >= 0.15:
                judge = "★★★"
            elif abs(corr) >= 0.10:
                judge = "★★"
            elif abs(corr) >= 0.05:
                judge = "★"
            else:
                judge = "-"
            print(f"{feat:<25s} {corr:>+10.4f} {n:>10d} {judge:>10s}")

        # Target distribution
        print()
        print("=" * 70)
        print("ターゲット変数（10日後リターン）の分布")
        print("=" * 70)
        print(f"件数: {len(target_col)}")
        print(f"平均: {target_col.mean():+.2f}%")
        print(f"中央値: {target_col.median():+.2f}%")
        print(f"標準偏差: {target_col.std():.2f}%")
        print(f"最小: {target_col.min():+.2f}%")
        print(f"最大: {target_col.max():+.2f}%")
        print(f"正リターン率: {(target_col > 0).sum() / len(target_col) * 100:.1f}%")
    else:
        print("\nターゲット計算に十分なデータがありません")

    # === Sample output ===
    print()
    print("=" * 70)
    print("サンプル出力（先頭5銘柄の特徴量）")
    print("=" * 70)

    display_cols = ['code'] + FeatureEngineer.ALL_FEATURES
    display_df = feat_df[[c for c in display_cols if c in feat_df.columns]].head(5)
    pd.set_option('display.max_columns', 30)
    pd.set_option('display.width', 200)
    pd.set_option('display.float_format', '{:.4f}'.format)
    print(display_df.to_string(index=False))


if __name__ == "__main__":
    asyncio.run(main())
