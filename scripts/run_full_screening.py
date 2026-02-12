#!/usr/bin/env python3
"""
全銘柄スクリーニング実行スクリプト

処理フロー:
1. JPX銘柄リスト取得（3,626銘柄）
2. 全銘柄の価格・出来高フィルタリング → 低位株の母集団を確定
3. 低位株のOHLCVデータ取得（100日分）
4. 各銘柄のテクニカル分析 + スコアリング
5. 結果サマリー出力
6. CSVエクスポート
"""

import asyncio
import sys
import os
import csv
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any

sys.path.insert(0, '/app')

from loguru import logger
from core.screener import StockScreener
from data.fetchers.price_fetcher import PriceFetcher
from data.db.models import DatabaseSchema, ScreeningResult
from config.settings import settings


class FullScreeningRunner:
    """全銘柄スクリーニング実行クラス"""

    def __init__(self):
        self.screener = StockScreener()
        self.fetcher = PriceFetcher()
        self.results_dir = Path("/app/data/results")
        self.results_dir.mkdir(parents=True, exist_ok=True)

        # 統計情報
        self.stats = {
            'total_stocks': 0,
            'filtered_stocks': 0,
            'analyzed_stocks': 0,
            'errors': [],
            'processing_times': {}
        }

    async def run(self):
        """全銘柄スクリーニング実行"""
        start_time = datetime.now()

        logger.info("=" * 80)
        logger.info("全銘柄スクリーニング開始")
        logger.info("=" * 80)
        logger.info(f"開始時刻: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"条件: 株価 {settings.SCREENING_MIN_PRICE}-{settings.SCREENING_MAX_PRICE}円")
        logger.info(f"      出来高 {settings.SCREENING_MIN_VOLUME:,}株以上")
        logger.info("")

        try:
            # Initialize database tables
            logger.info("データベーステーブル初期化中...")
            await DatabaseSchema.create_tables(settings.DB_PATH)
            logger.info("✅ データベース初期化完了")
            logger.info("")
            # Step 1: JPX銘柄リスト取得
            step1_start = datetime.now()
            logger.info("━━━ Step 1: JPX銘柄リスト取得 ━━━")
            all_stocks = self.fetcher.fetch_stock_list()
            self.stats['total_stocks'] = len(all_stocks)
            logger.info(f"✅ 取得完了: {len(all_stocks)}銘柄")
            self.stats['processing_times']['jpx_fetch'] = (datetime.now() - step1_start).total_seconds()
            logger.info("")

            # Step 2: 価格・出来高フィルタリング
            step2_start = datetime.now()
            logger.info("━━━ Step 2: 価格・出来高フィルタリング ━━━")
            logger.info(f"処理対象: {len(all_stocks)}銘柄（進捗100銘柄ごとに表示）")

            filtered_stocks = await self._filter_with_progress(all_stocks)
            self.stats['filtered_stocks'] = len(filtered_stocks)

            logger.info(f"✅ フィルタリング完了: {len(filtered_stocks)}銘柄が条件を満たす")
            self.stats['processing_times']['filtering'] = (datetime.now() - step2_start).total_seconds()
            logger.info("")

            if not filtered_stocks:
                logger.warning("⚠️  条件を満たす銘柄が見つかりませんでした")
                return

            # Step 3: OHLCVデータ取得
            step3_start = datetime.now()
            logger.info("━━━ Step 3: OHLCVデータ取得 ━━━")
            logger.info(f"対象: {len(filtered_stocks)}銘柄、期間: 100日分")

            # データベースに保存
            await self.fetcher.repository.insert_stocks_batch(filtered_stocks)

            # 価格データ取得
            price_count = await self.fetcher.fetch_and_store_prices(filtered_stocks, period="100d")
            logger.info(f"✅ データ取得完了: {price_count}レコード")
            self.stats['processing_times']['ohlcv_fetch'] = (datetime.now() - step3_start).total_seconds()
            logger.info("")

            # Step 4: テクニカル分析 & スコアリング
            step4_start = datetime.now()
            logger.info("━━━ Step 4: テクニカル分析 & スコアリング ━━━")

            results = await self.screener.screen_stocks(min_score=0.0, max_results=None)
            self.stats['analyzed_stocks'] = len(results)

            logger.info(f"✅ 分析完了: {len(results)}銘柄")
            self.stats['processing_times']['analysis'] = (datetime.now() - step4_start).total_seconds()
            logger.info("")

            # Step 5: 結果サマリー
            logger.info("━━━ Step 5: 結果サマリー ━━━")
            self._print_summary(results)
            logger.info("")

            # Step 6: CSVエクスポート
            logger.info("━━━ Step 6: CSVエクスポート ━━━")
            csv_path = self._export_to_csv(results)
            logger.info(f"✅ エクスポート完了: {csv_path}")
            logger.info("")

            # Step 7: DB保存
            logger.info("━━━ Step 7: スクリーニング結果をDBに保存 ━━━")
            saved_count = await self._save_results_to_db(results)
            logger.info(f"✅ DB保存完了: {saved_count}件")
            logger.info("")

            # 最終サマリー
            end_time = datetime.now()
            total_seconds = (end_time - start_time).total_seconds()

            logger.info("=" * 80)
            logger.info("全銘柄スクリーニング完了")
            logger.info("=" * 80)
            logger.info(f"終了時刻: {end_time.strftime('%Y-%m-%d %H:%M:%S')}")
            logger.info(f"総処理時間: {self._format_duration(total_seconds)}")
            logger.info("")
            logger.info("【処理時間の内訳】")
            for key, seconds in self.stats['processing_times'].items():
                logger.info(f"  {key:20s}: {self._format_duration(seconds)}")
            logger.info("")
            logger.info("【処理結果】")
            logger.info(f"  JPX銘柄総数: {self.stats['total_stocks']}銘柄")
            logger.info(f"  低位株母集団: {self.stats['filtered_stocks']}銘柄")
            logger.info(f"  分析成功: {self.stats['analyzed_stocks']}銘柄")

            # 成功率の計算
            if self.stats['filtered_stocks'] > 0:
                success_rate = (self.stats['analyzed_stocks'] / self.stats['filtered_stocks']) * 100
                logger.info(f"  分析成功率: {success_rate:.1f}%")

            # エラーレポート
            if self.stats['errors']:
                error_rate = len(self.stats['errors']) / self.stats['total_stocks'] * 100
                logger.info(f"  エラー数: {len(self.stats['errors'])}件 ({error_rate:.2f}%)")
                logger.info("")
                logger.info("【エラー詳細】")
                # エラータイプごとに集計
                error_types = {}
                for error in self.stats['errors']:
                    error_type = error.get('type', 'unknown')
                    error_types[error_type] = error_types.get(error_type, 0) + 1
                for error_type, count in error_types.items():
                    logger.info(f"  {error_type}: {count}件")
            else:
                logger.info(f"  エラー数: 0件 (0.00%)")
            logger.info("=" * 80)

        except Exception as e:
            logger.error(f"❌ スクリーニング実行中にエラーが発生しました: {e}", exc_info=True)
            raise

    async def _filter_with_progress(self, all_stocks: List) -> List:
        """進捗表示付きフィルタリング"""
        filtered = []
        processed = 0

        # バッチ処理
        batch_size = self.fetcher.BATCH_SIZE
        total = len(all_stocks)

        for i in range(0, total, batch_size):
            batch = all_stocks[i:i + batch_size]

            try:
                batch_filtered = await self.fetcher.filter_universe(batch)
                filtered.extend(batch_filtered)
                processed += len(batch)

                # 100銘柄ごとに進捗表示
                if processed % 100 == 0 or processed == total:
                    logger.info(f"  進捗: {processed:4d}/{total} 銘柄処理完了 | 低位株: {len(filtered):3d}銘柄")

            except Exception as e:
                logger.error(f"  バッチ処理エラー (銘柄 {i}-{i+len(batch)}): {e}")
                self.stats['errors'].append({
                    'type': 'filtering',
                    'batch': f"{i}-{i+len(batch)}",
                    'error': str(e)
                })

        return filtered

    def _print_summary(self, results: List[Dict[str, Any]]):
        """結果サマリー出力"""
        if not results:
            logger.warning("分析結果がありません")
            return

        # スコア分布を計算
        score_dist = {
            '🟢 強い買い (75+)': 0,
            '🔵 買い検討 (60-74)': 0,
            '⚪ 中立 (40-59)': 0,
            '🟡 注意 (25-39)': 0,
            '🔴 売り (<25)': 0,
        }

        for r in results:
            score = r['score']
            if score >= 75:
                score_dist['🟢 強い買い (75+)'] += 1
            elif score >= 60:
                score_dist['🔵 買い検討 (60-74)'] += 1
            elif score >= 40:
                score_dist['⚪ 中立 (40-59)'] += 1
            elif score >= 25:
                score_dist['🟡 注意 (25-39)'] += 1
            else:
                score_dist['🔴 売り (<25)'] += 1

        logger.info(f"母集団: {len(results)}銘柄")
        logger.info("")
        logger.info("【スコア分布】")
        for label, count in score_dist.items():
            pct = count / len(results) * 100
            logger.info(f"  {label}: {count:3d}銘柄 ({pct:5.1f}%)")

        logger.info("")
        logger.info("【株価分布】")
        price_ranges = {
            '50-200円': 0,
            '201-400円': 0,
            '401-600円': 0,
            '601-800円': 0,
            '801-1000円': 0,
        }
        for r in results:
            price = r.get('price', 0)
            if price <= 200:
                price_ranges['50-200円'] += 1
            elif price <= 400:
                price_ranges['201-400円'] += 1
            elif price <= 600:
                price_ranges['401-600円'] += 1
            elif price <= 800:
                price_ranges['601-800円'] += 1
            else:
                price_ranges['801-1000円'] += 1

        for label, count in price_ranges.items():
            pct = count / len(results) * 100
            logger.info(f"  {label:12s}: {count:3d}銘柄 ({pct:5.1f}%)")

        # Top 20
        logger.info("")
        logger.info("【スコアTop20】")
        top20 = sorted(results, key=lambda x: x['score'], reverse=True)[:20]

        logger.info(f"{'順位':4s} {'コード':8s} {'銘柄名':24s} {'株価':6s} {'出来高':10s} {'スコア':6s} {'シグナル'}")
        logger.info("-" * 100)

        for idx, r in enumerate(top20, 1):
            code = r['code'].replace('.T', '')
            name = r['name'][:24].ljust(24)
            price = f"{r.get('price', 0):.0f}円".rjust(6)
            volume = f"{r.get('volume', 0):,}".rjust(10)
            score = f"{r['score']:.1f}".rjust(6)
            signal = r['signal']

            logger.info(f"{idx:3d}. {code:8s} {name} {price} {volume} {score}  {signal}")

            # シグナル理由を表示
            if r.get('reasons'):
                reasons = ', '.join(r['reasons'][:3])  # 最大3つまで
                logger.info(f"      → {reasons}")

    def _export_to_csv(self, results: List[Dict[str, Any]]) -> str:
        """結果をCSVエクスポート"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        csv_path = self.results_dir / f"screening_{timestamp}.csv"

        if not results:
            logger.warning("エクスポートする結果がありません")
            return str(csv_path)

        # CSVヘッダー
        fieldnames = [
            'code', 'name', 'market', 'price', 'volume',
            'score', 'signal', 'reasons',
            'RSI', 'MACD', 'MACD_signal', 'MACD_hist',
            'SMA5', 'SMA25', 'SMA75',
            'volume_ratio', 'OBV_trend',
            'BB_upper', 'BB_middle', 'BB_lower'
        ]

        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()

            for r in results:
                # 指標を展開
                indicators = r.get('indicators', {})

                row = {
                    'code': r['code'],
                    'name': r['name'],
                    'market': r.get('market', ''),
                    'price': r.get('price', 0),
                    'volume': r.get('volume', 0),
                    'score': r['score'],
                    'signal': r['signal'],
                    'reasons': '; '.join(r.get('reasons', [])),
                    'RSI': indicators.get('RSI', ''),
                    'MACD': indicators.get('MACD', ''),
                    'MACD_signal': indicators.get('MACD_signal', ''),
                    'MACD_hist': indicators.get('MACD_hist', ''),
                    'SMA5': indicators.get('SMA5', ''),
                    'SMA25': indicators.get('SMA25', ''),
                    'SMA75': indicators.get('SMA75', ''),
                    'volume_ratio': indicators.get('volume_ratio', ''),
                    'OBV_trend': indicators.get('OBV_trend', ''),
                    'BB_upper': indicators.get('BB_upper', ''),
                    'BB_middle': indicators.get('BB_middle', ''),
                    'BB_lower': indicators.get('BB_lower', ''),
                }

                writer.writerow(row)

        return str(csv_path)

    async def _save_results_to_db(self, results: List[Dict[str, Any]]) -> int:
        """スクリーニング結果をDBに保存"""
        if not results:
            return 0

        import json
        saved_count = 0
        today = datetime.now().strftime('%Y-%m-%d')

        for result in results:
            try:
                # 指標とreasonsをJSON文字列に変換
                indicators_json = json.dumps(result.get('indicators', {}), ensure_ascii=False)
                reasons_json = json.dumps(result.get('reasons', []), ensure_ascii=False)

                await self.screener.repository.insert_screening_result(
                    ScreeningResult(
                        code=result['code'],
                        date=today,
                        score=result['score'],
                        signal=result['signal'],
                        reasons=reasons_json,
                        indicators=indicators_json
                    )
                )
                saved_count += 1
            except Exception as e:
                logger.warning(f"Failed to save result for {result.get('code')}: {e}")

        return saved_count

    def _format_duration(self, seconds: float) -> str:
        """秒数を読みやすい形式に変換"""
        if seconds < 60:
            return f"{seconds:.1f}秒"
        elif seconds < 3600:
            mins = int(seconds // 60)
            secs = int(seconds % 60)
            return f"{mins}分{secs}秒"
        else:
            hours = int(seconds // 3600)
            mins = int((seconds % 3600) // 60)
            return f"{hours}時間{mins}分"


async def main():
    """メイン関数"""
    runner = FullScreeningRunner()
    await runner.run()


if __name__ == "__main__":
    asyncio.run(main())
