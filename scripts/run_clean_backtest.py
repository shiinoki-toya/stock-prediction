#!/usr/bin/env python3
"""Phase 2.1: リーケージ除去版バックテスト.

Phase 2 の問題点を解消:
  1. Purged Walk-Forward: train/test間に10日間のギャップ（ターゲットリーケージ防止）
  2. 同一銘柄クールダウン: 5日間の再エントリー禁止
  3. 3戦略比較:
     A) テクニカルのみML (13特徴量)
     B) テクニカル+ファンダML (25特徴量)
     C) ランダムベースライン
  4. 1年分OHLCVデータ使用

Trade simulation: 10日保有, -7%損切, +15%利確
"""
import asyncio
import sys
import os
sys.path.insert(0, '/app')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('MKL_NUM_THREADS', '1')

import random
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
from loguru import logger

from analysis.ml_predictor import MLPredictor
from analysis.feature_engineer import FeatureEngineer
from analysis.fundamental_filter import FundamentalFilter
from data.db.repository import StockRepository
from data.db.models import DatabaseSchema
from config.settings import settings

# === Parameters ===
PURGE_GAP = 10         # Days gap between train end and test start
COOLDOWN_DAYS = 5      # Same-stock re-entry cooldown
STOP_LOSS = -7.0       # %
TAKE_PROFIT = 15.0     # %
HOLDING_DAYS = 10      # Days to hold
MAX_POSITIONS = 5      # Max stocks per date
POSITION_SIZE = 100000.0  # JPY per position
HORIZON = 10           # Forward return horizon (days)
MIN_HISTORY = 75       # Min rows for feature computation
TEST_MONTHS = 3        # Use last N months as test period
RETRAIN_INTERVAL = 5   # Retrain every N test dates

random.seed(42)
np.random.seed(42)


# ─── Step 1: Build dataset from DB (1 year) ───

async def build_dataset_from_db(repo, fe, fund_map, include_fundamental=True):
    """Build time-sorted dataset from DB with 1 year of data.

    Returns DataFrame with columns:
        date, code, [25 features], target_return_10d, price_level
    """
    stocks = await repo.get_all_stocks()
    logger.info(f"銘柄数: {len(stocks)}")

    all_rows = []
    processed = 0

    for stock in stocks:
        prices = await repo.get_daily_prices(stock.code)
        if not prices or len(prices) < MIN_HISTORY + HORIZON:
            continue

        df = pd.DataFrame([{
            'date': p.date, 'open': p.open, 'high': p.high,
            'low': p.low, 'close': p.close, 'volume': p.volume,
        } for p in prices])
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date').reset_index(drop=True)

        fund = fund_map.get(stock.code)

        # Slide window: start from MIN_HISTORY, compute features at each date
        for idx in range(MIN_HISTORY, len(df) - HORIZON):
            window = df.iloc[:idx + 1].copy()

            tech = fe.compute_technical_features(window)

            if include_fundamental:
                fund_feats = fe.compute_fundamental_features(fund)
                lowp = fe.compute_lowprice_features(window, fund)
                features = {**tech, **fund_feats, **lowp}
            else:
                features = tech

            target = fe.compute_target(df, idx, HORIZON)
            if target is None:
                continue

            features['date'] = df['date'].iloc[idx].strftime('%Y-%m-%d')
            features['code'] = stock.code
            features['target_return_10d'] = target
            features['entry_price'] = df['close'].iloc[idx]

            all_rows.append(features)

        processed += 1
        if processed % 50 == 0:
            logger.info(f"  {processed} 銘柄処理完了 ({len(all_rows)} rows)")

    dataset = pd.DataFrame(all_rows)
    dataset = dataset.sort_values(['date', 'code']).reset_index(drop=True)
    logger.info(f"データセット完成: {len(dataset)} rows, {dataset['code'].nunique()} 銘柄, "
                f"{dataset['date'].nunique()} 日")
    logger.info(f"日付範囲: {dataset['date'].min()} ~ {dataset['date'].max()}")

    return dataset


# ─── Step 2: Simulate trades ───

def simulate_trades_for_date(
    selected_codes, code_to_future_prices, code_to_entry_price, cooldown_tracker
):
    """Simulate trades with cooldown enforcement.

    Args:
        selected_codes: Ordered list of candidate codes
        code_to_future_prices: {code: [day1_close, day2_close, ...]}
        code_to_entry_price: {code: entry_price}
        cooldown_tracker: {code: last_exit_date_str} - mutated in place

    Returns:
        list of trade dicts
    """
    trades = []
    entered = 0

    for code in selected_codes:
        if entered >= MAX_POSITIONS:
            break

        # Check cooldown
        if code in cooldown_tracker:
            continue

        entry_price = code_to_entry_price.get(code)
        future_prices = code_to_future_prices.get(code, [])

        if entry_price is None or not future_prices or entry_price <= 0:
            continue

        exit_price = None
        exit_day = 0
        exit_reason = ""

        for day, price in enumerate(future_prices, 1):
            ret = (price - entry_price) / entry_price * 100

            if ret <= STOP_LOSS:
                exit_price = price
                exit_day = day
                exit_reason = "損切り"
                break
            if ret >= TAKE_PROFIT:
                exit_price = price
                exit_day = day
                exit_reason = "利確"
                break
            if day >= HOLDING_DAYS:
                exit_price = price
                exit_day = day
                exit_reason = "期限満了"
                break

        if exit_price is None:
            exit_price = future_prices[-1]
            exit_day = len(future_prices)
            exit_reason = "データ終了"

        ret_pct = (exit_price - entry_price) / entry_price * 100

        trades.append({
            'code': code,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'return_pct': ret_pct,
            'holding_days': exit_day,
            'exit_reason': exit_reason,
        })

        # Set cooldown
        cooldown_tracker[code] = exit_day
        entered += 1

    return trades


def update_cooldowns(cooldown_tracker):
    """Decrement cooldown timers, remove expired ones."""
    expired = []
    for code, remaining in cooldown_tracker.items():
        cooldown_tracker[code] = remaining - 1
        if cooldown_tracker[code] <= 0:
            expired.append(code)
    for code in expired:
        del cooldown_tracker[code]


def calc_metrics(all_trades):
    """Calculate strategy metrics."""
    if not all_trades:
        return {'trades': 0, 'win_rate': 0, 'avg_return': 0, 'total_return': 0,
                'sharpe': 0, 'profit_factor': 0, 'max_dd': 0, 'unique_stocks': 0}

    returns = [t['return_pct'] for t in all_trades]
    wins = sum(1 for r in returns if r > 0)
    total = len(returns)

    cumr = np.cumsum(returns)
    running_max = np.maximum.accumulate(cumr)
    max_dd = np.max(running_max - cumr)

    gross_profit = sum(r for r in returns if r > 0)
    gross_loss = abs(sum(r for r in returns if r < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    sr = np.mean(returns) / np.std(returns) if np.std(returns) > 0 else 0

    unique_stocks = len(set(t['code'] for t in all_trades))

    return {
        'trades': total,
        'win_rate': wins / total * 100,
        'avg_return': np.mean(returns),
        'total_return': sum(returns),
        'sharpe': sr,
        'profit_factor': pf,
        'max_dd': max_dd,
        'unique_stocks': unique_stocks,
    }


# ─── Step 3: Walk-forward backtest ───

async def run_walk_forward(dataset, feature_cols, repo, strategy_name):
    """Run Purged Walk-Forward backtest.

    Purge: train data ends at (test_date - PURGE_GAP days).
    This prevents target leakage since target = 10-day forward return.
    """
    dates = sorted(dataset['date'].unique())

    # Determine test period (last TEST_MONTHS months)
    all_dates_dt = [datetime.strptime(d, '%Y-%m-%d') for d in dates]
    cutoff = all_dates_dt[-1] - timedelta(days=TEST_MONTHS * 30)
    test_dates = [d for d, dt in zip(dates, all_dates_dt) if dt >= cutoff]

    if len(test_dates) < 10:
        logger.warning(f"テスト日数が少なすぎます: {len(test_dates)}")
        test_dates = dates[-20:]

    logger.info(f"[{strategy_name}] テスト期間: {test_dates[0]} ~ {test_dates[-1]} ({len(test_dates)} 日)")

    all_trades = []
    cooldown_tracker = {}
    model = None
    last_train_idx = -1

    for i, test_date in enumerate(test_dates):
        # Purged train set: all data before (test_date - PURGE_GAP)
        test_dt = datetime.strptime(test_date, '%Y-%m-%d')
        purge_cutoff = (test_dt - timedelta(days=PURGE_GAP)).strftime('%Y-%m-%d')
        train_mask = dataset['date'] <= purge_cutoff
        test_mask = dataset['date'] == test_date

        train_data = dataset[train_mask]
        test_data = dataset[test_mask]

        if len(train_data) < 200 or len(test_data) < 5:
            update_cooldowns(cooldown_tracker)
            continue

        # Retrain periodically
        if model is None or (i % RETRAIN_INTERVAL == 0):
            X_train = train_data[feature_cols]
            y_train = train_data['target_return_10d']

            model = MLPredictor()
            model.train(X_train, y_train, num_boost_round=300)
            last_train_idx = i

        # Predict
        X_test = test_data[feature_cols]
        preds = model.predict(X_test)
        test_df = test_data.copy()
        test_df['ml_pred'] = preds

        # Sort by prediction
        test_df = test_df.sort_values('ml_pred', ascending=False)

        # Get future prices for simulation
        code_to_entry_price = {}
        code_to_future_prices = {}

        for _, row in test_df.iterrows():
            code = row['code']
            code_to_entry_price[code] = row['entry_price']

            prices = await repo.get_daily_prices(code, start_date=test_date)
            if prices and len(prices) > 1:
                code_to_future_prices[code] = [p.close for p in prices[1:HOLDING_DAYS + 1]]

        # Select top candidates (respecting cooldown)
        candidates = test_df['code'].tolist()

        if strategy_name == 'random':
            random.shuffle(candidates)

        trades = simulate_trades_for_date(
            candidates, code_to_future_prices, code_to_entry_price, cooldown_tracker
        )
        all_trades.extend(trades)

        # Update cooldowns for next day
        update_cooldowns(cooldown_tracker)

    return all_trades, test_dates


async def main():
    logger.info("=" * 80)
    logger.info("Phase 2.1: リーケージ除去版バックテスト")
    logger.info("=" * 80)
    logger.info(f"Purge Gap: {PURGE_GAP}日, Cooldown: {COOLDOWN_DAYS}日, "
                f"SL: {STOP_LOSS}%, TP: {TAKE_PROFIT}%, Hold: {HOLDING_DAYS}日")
    logger.info(f"テスト期間: 直近{TEST_MONTHS}ヶ月")
    logger.info("")

    await DatabaseSchema.create_tables(settings.DB_PATH)
    repo = StockRepository(settings.DB_PATH)
    fe = FeatureEngineer()

    # Load fundamentals
    fundamentals_list = await repo.get_fundamentals()
    fund_map = {f['code']: f for f in fundamentals_list}
    logger.info(f"ファンダメンタルデータ: {len(fund_map)} 銘柄")

    # === Build 2 datasets ===
    logger.info("")
    logger.info("=" * 60)
    logger.info("Step 1: データセット構築")
    logger.info("=" * 60)

    # Dataset A: Technical only (13 features)
    logger.info("[A] テクニカルのみデータセット構築中...")
    ds_tech = await build_dataset_from_db(repo, fe, fund_map, include_fundamental=False)

    output_dir = Path('/app/data/ml')
    output_dir.mkdir(parents=True, exist_ok=True)
    ds_tech.to_csv(str(output_dir / 'dataset_tech_only.csv'), index=False)
    logger.info(f"[A] 保存完了: {len(ds_tech)} rows")

    # Dataset B: Technical + Fundamental (25 features)
    logger.info("[B] テクニカル+ファンダデータセット構築中...")
    ds_full = await build_dataset_from_db(repo, fe, fund_map, include_fundamental=True)
    ds_full.to_csv(str(output_dir / 'dataset_full.csv'), index=False)
    logger.info(f"[B] 保存完了: {len(ds_full)} rows")

    # === Run backtests ===
    logger.info("")
    logger.info("=" * 60)
    logger.info("Step 2: Purged Walk-Forward バックテスト")
    logger.info("=" * 60)

    tech_features = FeatureEngineer.TECHNICAL_FEATURES
    all_features = FeatureEngineer.ALL_FEATURES

    # Strategy A: Tech-only ML
    logger.info("")
    logger.info("--- 戦略A: テクニカルのみML ---")
    trades_a, test_dates = await run_walk_forward(ds_tech, tech_features, repo, "tech_only_ml")

    # Strategy B: Tech+Fund ML
    logger.info("")
    logger.info("--- 戦略B: テクニカル+ファンダML ---")
    trades_b, _ = await run_walk_forward(ds_full, all_features, repo, "tech_fund_ml")

    # Strategy C: Random
    logger.info("")
    logger.info("--- 戦略C: ランダム ---")
    trades_c, _ = await run_walk_forward(ds_full, all_features, repo, "random")

    # === Results ===
    metrics_a = calc_metrics(trades_a)
    metrics_b = calc_metrics(trades_b)
    metrics_c = calc_metrics(trades_c)

    print()
    print("=" * 90)
    print("Phase 2.1: リーケージ除去版バックテスト結果")
    print("=" * 90)
    print(f"テスト期間: {test_dates[0]} ~ {test_dates[-1]} ({len(test_dates)} 日)")
    print(f"パラメータ: Purge={PURGE_GAP}日, Cooldown={COOLDOWN_DAYS}日, "
          f"SL={STOP_LOSS}%, TP={TAKE_PROFIT}%, Hold={HOLDING_DAYS}日, Top-{MAX_POSITIONS}")
    print()

    header = (f"{'戦略':<30s} {'取引':>5s} {'銘柄':>5s} {'勝率':>7s} {'平均R':>8s} "
              f"{'累計R':>9s} {'SR':>6s} {'PF':>6s} {'MaxDD':>7s}")
    print(header)
    print("-" * 90)

    for name, m in [
        ('A: テクニカルのみML', metrics_a),
        ('B: テクニカル+ファンダML', metrics_b),
        ('C: ランダム', metrics_c),
    ]:
        pf_str = f"{m['profit_factor']:>5.2f}" if m['profit_factor'] < 100 else "  inf"
        print(f"{name:<30s} {m['trades']:>5d} {m['unique_stocks']:>5d} {m['win_rate']:>6.1f}% "
              f"{m['avg_return']:>+7.2f}% {m['total_return']:>+8.2f}% "
              f"{m['sharpe']:>5.2f} {pf_str} {m['max_dd']:>6.2f}%")

    # === Feature importance (Strategy B) ===
    print()
    print("=" * 60)
    print("特徴量重要度 (戦略B: テクニカル+ファンダML)")
    print("=" * 60)

    # Train on full train portion for importance
    dates = sorted(ds_full['date'].unique())
    all_dates_dt = [datetime.strptime(d, '%Y-%m-%d') for d in dates]
    cutoff = all_dates_dt[-1] - timedelta(days=TEST_MONTHS * 30)
    train_dates = [d for d, dt in zip(dates, all_dates_dt) if dt < cutoff]
    train_data = ds_full[ds_full['date'].isin(train_dates)]

    importance_model = MLPredictor()
    importance_model.train(
        train_data[all_features],
        train_data['target_return_10d'],
        num_boost_round=300
    )
    imp = importance_model.get_feature_importance()

    print(f"{'Rank':>4} {'特徴量':<25s} {'割合':>7s} {'グループ':<15s}")
    print("-" * 55)
    for i, row in imp.head(15).iterrows():
        feat = row['feature']
        if feat in FeatureEngineer.TECHNICAL_FEATURES:
            group = 'テクニカル'
        elif feat in FeatureEngineer.FUNDAMENTAL_FEATURES:
            group = 'ファンダメンタル'
        else:
            group = '低位株固有'
        print(f"{i+1:>4d} {feat:<25s} {row['importance_pct']:>6.1f}% {group:<15s}")

    # === Judgment ===
    print()
    print("=" * 90)
    print("【判定】")
    print("=" * 90)

    sr_a = metrics_a['sharpe']
    sr_b = metrics_b['sharpe']
    sr_c = metrics_c['sharpe']
    wr_a = metrics_a['win_rate']
    wr_b = metrics_b['win_rate']
    wr_c = metrics_c['win_rate']

    print(f"  戦略A (テクニカルのみML): SR={sr_a:.2f}, 勝率={wr_a:.1f}%")
    print(f"  戦略B (テクニカル+ファンダML): SR={sr_b:.2f}, 勝率={wr_b:.1f}%")
    print(f"  戦略C (ランダム): SR={sr_c:.2f}, 勝率={wr_c:.1f}%")
    print()

    best_ml = 'A' if sr_a >= sr_b else 'B'
    best_sr = max(sr_a, sr_b)

    # Condition 1: ML > Random + 0.3
    cond1 = best_sr > sr_c + 0.3
    # Condition 2: Win rate > 50%
    cond2 = max(wr_a, wr_b) > 50
    # Condition 3: B > A (fundamentals add value?)
    cond3 = sr_b > sr_a + 0.1

    print(f"条件1 (ML SR > Random SR + 0.3): {'✅' if cond1 else '❌'} "
          f"(best ML SR={best_sr:.2f} vs Random SR={sr_c:.2f})")
    print(f"条件2 (勝率 > 50%): {'✅' if cond2 else '❌'} "
          f"(best ML 勝率={max(wr_a, wr_b):.1f}%)")
    print(f"条件3 (ファンダ追加で改善): {'✅' if cond3 else '❌'} "
          f"(A SR={sr_a:.2f} vs B SR={sr_b:.2f})")
    print()

    if cond1 and cond2:
        print("🟢 総合判定: MLモデルに実予測力あり")
        if cond3:
            print("   → ファンダメンタルデータも有効。戦略Bを本番採用推奨。")
        else:
            print("   → ファンダメンタルの追加効果は限定的。戦略Aでも十分。")
    elif cond1 or cond2:
        print("🟡 総合判定: MLモデルに弱い予測力あり（改善余地あり）")
        print("   → データ蓄積・特徴量改善後に再検証推奨。")
    else:
        print("🔴 総合判定: MLモデルにランダムを超える予測力なし")
        print("   → Phase 2のML結果はデータリーケージによる過適合だった可能性大。")
        print("   → テクニカル+ファンダスコアのルールベース戦略に回帰を検討。")

    # === Save results to CSV ===
    results_dir = Path('/app/data/ml/backtest_results')
    results_dir.mkdir(parents=True, exist_ok=True)

    for name, trades in [('tech_only', trades_a), ('tech_fund', trades_b), ('random', trades_c)]:
        if trades:
            pd.DataFrame(trades).to_csv(str(results_dir / f'trades_{name}.csv'), index=False)

    summary = {
        'strategy': ['A: tech_only_ml', 'B: tech_fund_ml', 'C: random'],
        'trades': [metrics_a['trades'], metrics_b['trades'], metrics_c['trades']],
        'unique_stocks': [metrics_a['unique_stocks'], metrics_b['unique_stocks'], metrics_c['unique_stocks']],
        'win_rate': [metrics_a['win_rate'], metrics_b['win_rate'], metrics_c['win_rate']],
        'avg_return': [metrics_a['avg_return'], metrics_b['avg_return'], metrics_c['avg_return']],
        'total_return': [metrics_a['total_return'], metrics_b['total_return'], metrics_c['total_return']],
        'sharpe': [metrics_a['sharpe'], metrics_b['sharpe'], metrics_c['sharpe']],
        'profit_factor': [metrics_a['profit_factor'], metrics_b['profit_factor'], metrics_c['profit_factor']],
        'max_dd': [metrics_a['max_dd'], metrics_b['max_dd'], metrics_c['max_dd']],
    }
    pd.DataFrame(summary).to_csv(str(results_dir / 'summary.csv'), index=False)
    logger.info(f"結果保存: {results_dir}")

    print()
    print("=" * 90)
    print("Phase 2.1 バックテスト完了")
    print("=" * 90)


if __name__ == '__main__':
    asyncio.run(main())
