"""Expand OHLCV data to 1 year for all stocks in the universe.

既存のfetch_and_store_prices (period="100d") を period="1y" に変更して
1年分のデータを取得・保存する。既存レコードはINSERT OR REPLACEで重複回避。
"""
import asyncio
import sys
import time
import pandas as pd
import yfinance as yf
from loguru import logger

sys.path.insert(0, '/app')

from config.settings import settings
from data.db.models import Stock, DailyPrice, DatabaseSchema
from data.db.repository import StockRepository


BATCH_SIZE = 10
BATCH_DELAY = 2.0  # seconds between batches
PERIOD = "1y"


async def main():
    logger.info("=" * 70)
    logger.info("OHLCV データ拡大スクリプト (100d → 1y)")
    logger.info("=" * 70)

    repo = StockRepository(settings.DB_PATH)
    await DatabaseSchema.create_tables(settings.DB_PATH)

    # Get all stocks from master table
    stocks = await repo.get_all_stocks()
    logger.info(f"対象銘柄数: {len(stocks)}")

    total_stored = 0
    error_codes = []
    n_batches = (len(stocks) + BATCH_SIZE - 1) // BATCH_SIZE

    for batch_idx in range(0, len(stocks), BATCH_SIZE):
        batch = stocks[batch_idx:batch_idx + BATCH_SIZE]
        batch_num = batch_idx // BATCH_SIZE + 1
        codes = [s.code for s in batch]

        logger.info(f"Batch {batch_num}/{n_batches}: {', '.join(codes)}")

        try:
            data = yf.download(
                codes,
                period=PERIOD,
                group_by='ticker',
                auto_adjust=False,
                progress=False,
                threads=False,
            )

            prices = []
            for stock in batch:
                try:
                    if isinstance(data.columns, pd.MultiIndex):
                        if stock.code in [col[0] for col in data.columns]:
                            stock_data = data[stock.code]
                        else:
                            logger.warning(f"  {stock.code}: データなし")
                            continue
                    else:
                        # Single stock in batch
                        stock_data = data

                    if stock_data.empty:
                        continue

                    count = 0
                    for date_idx, row in stock_data.iterrows():
                        try:
                            close_val = row['Close']
                            volume_val = row['Volume']
                            if pd.notna(close_val) and pd.notna(volume_val) and volume_val > 0:
                                prices.append(DailyPrice(
                                    code=stock.code,
                                    date=date_idx.strftime('%Y-%m-%d'),
                                    open=float(row['Open']),
                                    high=float(row['High']),
                                    low=float(row['Low']),
                                    close=float(close_val),
                                    volume=int(volume_val),
                                    adj_close=float(row['Adj Close']) if pd.notna(row.get('Adj Close')) else float(close_val),
                                ))
                                count += 1
                        except Exception:
                            continue

                    logger.debug(f"  {stock.code}: {count} days")

                except Exception as e:
                    logger.warning(f"  {stock.code}: Error - {e}")
                    error_codes.append(stock.code)

            if prices:
                await repo.insert_daily_prices_batch(prices)
                total_stored += len(prices)
                logger.info(f"  → {len(prices)} records stored")

        except Exception as e:
            logger.error(f"Batch error: {e}")
            for s in batch:
                error_codes.append(s.code)

        # Rate limit
        if batch_idx + BATCH_SIZE < len(stocks):
            time.sleep(BATCH_DELAY)

    # Final stats
    logger.info("=" * 70)
    logger.info("完了")
    logger.info("=" * 70)
    logger.info(f"保存レコード数: {total_stored}")
    logger.info(f"エラー銘柄数: {len(error_codes)}")
    if error_codes:
        logger.info(f"エラー銘柄: {error_codes[:20]}")

    # Verify
    import aiosqlite
    async with aiosqlite.connect(settings.DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM daily_prices")
        total = (await cur.fetchone())[0]
        cur = await db.execute("SELECT MIN(date), MAX(date) FROM daily_prices")
        min_d, max_d = await cur.fetchone()
        cur = await db.execute("SELECT COUNT(DISTINCT code) FROM daily_prices")
        n_stocks = (await cur.fetchone())[0]
        cur = await db.execute("SELECT AVG(cnt) FROM (SELECT COUNT(*) as cnt FROM daily_prices GROUP BY code)")
        avg_days = (await cur.fetchone())[0]

    print()
    print("=" * 70)
    print("データベース検証")
    print("=" * 70)
    print(f"総レコード数: {total}")
    print(f"日付範囲: {min_d} ~ {max_d}")
    print(f"銘柄数: {n_stocks}")
    print(f"平均日数/銘柄: {avg_days:.1f}")
    print(f"目標: ~245営業日/銘柄")
    print("=" * 70)


if __name__ == '__main__':
    asyncio.run(main())
