#!/usr/bin/env python3
"""Create test data for backtesting."""
import asyncio
import sys
import json
from datetime import datetime, timedelta
import random

sys.path.insert(0, '/app')

from loguru import logger
from data.db.models import DatabaseSchema, Stock, DailyPrice
from data.db.repository import StockRepository
from config.settings import settings


async def create_test_data():
    """Create test stocks, prices, and screening results."""
    logger.info("Creating test data for backtesting...")

    # Initialize database
    await DatabaseSchema.create_tables(settings.DB_PATH)
    repo = StockRepository(settings.DB_PATH)

    # Create test stocks
    test_stocks = [
        Stock(code="1001.T", name="テスト株A", market="プライム"),
        Stock(code="1002.T", name="テスト株B", market="プライム"),
        Stock(code="1003.T", name="テスト株C", market="プライム"),
        Stock(code="1004.T", name="テスト株D", market="スタンダード"),
        Stock(code="1005.T", name="テスト株E", market="スタンダード"),
    ]

    logger.info(f"Inserting {len(test_stocks)} test stocks...")
    await repo.insert_stocks_batch(test_stocks)

    # Create test price data for 30 days
    start_date = datetime(2026, 1, 1)
    prices = []

    for stock in test_stocks:
        base_price = random.uniform(100, 500)
        price = base_price

        for i in range(30):
            date = start_date + timedelta(days=i)
            date_str = date.strftime('%Y-%m-%d')

            # Skip weekends
            if date.weekday() >= 5:
                continue

            # Simulate price movement
            change_pct = random.uniform(-3, 3)
            price = price * (1 + change_pct / 100)

            open_price = price * random.uniform(0.98, 1.02)
            high_price = price * random.uniform(1.0, 1.05)
            low_price = price * random.uniform(0.95, 1.0)
            close_price = price
            volume = random.randint(10000, 1000000)

            prices.append(DailyPrice(
                code=stock.code,
                date=date_str,
                open=open_price,
                high=high_price,
                low=low_price,
                close=close_price,
                volume=volume,
                adj_close=close_price,
            ))

    logger.info(f"Inserting {len(prices)} price records...")
    await repo.insert_daily_prices_batch(prices)

    # Create test screening results
    import aiosqlite
    screening_count = 0

    for i in range(1, 21):  # 20 trading days
        date = start_date + timedelta(days=i)
        if date.weekday() >= 5:
            continue

        date_str = date.strftime('%Y-%m-%d')

        # Randomly select 2-3 stocks with high scores
        selected_stocks = random.sample(test_stocks, k=random.randint(2, 3))

        for stock in selected_stocks:
            score = random.uniform(60, 95)
            signal = "🟢 強い買いシグナル" if score >= 75 else "🔵 買い検討"
            reasons = json.dumps(["ゴールデンクロス", "出来高増加"], ensure_ascii=False)
            indicators = json.dumps({
                "rsi": random.uniform(30, 70),
                "macd": random.uniform(-5, 5),
                "volume_ratio": random.uniform(1.0, 3.0),
            }, ensure_ascii=False)

            async with aiosqlite.connect(settings.DB_PATH) as db:
                await db.execute(
                    """
                    INSERT INTO screening_results
                    (code, date, score, signal, reasons, indicators)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (stock.code, date_str, score, signal, reasons, indicators)
                )
                await db.commit()
                screening_count += 1

    logger.info(f"Inserted {screening_count} screening results")
    logger.info("✅ Test data creation completed")


if __name__ == "__main__":
    asyncio.run(create_test_data())
