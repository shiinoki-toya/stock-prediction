#!/usr/bin/env python3
"""Test low-price stock screening with limited stocks."""
import asyncio
import sys
sys.path.insert(0, '/app')

from loguru import logger
from data.fetchers.price_fetcher import PriceFetcher
from data.db.models import DatabaseSchema
from config.settings import settings

async def test_limited_screening():
    """Test screening with a limited number of stocks."""
    logger.info("=" * 60)
    logger.info("Testing Low-Price Stock Screening (Limited)")
    logger.info("=" * 60)

    fetcher = PriceFetcher()

    # Initialize database
    await DatabaseSchema.create_tables(settings.DB_PATH)

    # Fetch stock list
    logger.info("Step 1: Fetching stock list from JPX...")
    all_stocks = fetcher.fetch_stock_list()
    logger.info(f"  Total stocks from JPX: {len(all_stocks)}")

    # Test with first 50 stocks only
    test_stocks = all_stocks[:50]
    logger.info(f"\nStep 2: Testing with first {len(test_stocks)} stocks")

    # Filter by price and volume
    logger.info("Step 3: Filtering by price (50-1000 yen) and volume (100,000+ shares)...")
    filtered = await fetcher.filter_universe(test_stocks)
    logger.info(f"  Filtered stocks: {len(filtered)}")

    if filtered:
        logger.info("\nFiltered stocks:")
        for stock in filtered[:10]:
            logger.info(f"  - {stock.code}: {stock.name} ({stock.market})")

        # Store in database
        logger.info("\nStep 4: Storing in database...")
        await fetcher.repository.insert_stocks_batch(filtered)

        # Fetch prices for filtered stocks
        logger.info("\nStep 5: Fetching OHLCV data...")
        price_count = await fetcher.fetch_and_store_prices(filtered, period="100d")
        logger.info(f"  Stored {price_count} price records")

        logger.info("\n" + "=" * 60)
        logger.info("✅ Test completed successfully!")
        logger.info(f"✅ Found {len(filtered)} low-price stocks in test sample")
        logger.info("=" * 60)
    else:
        logger.warning("\n⚠️  No stocks passed the filter criteria in test sample")
        logger.info("This is normal if none of the first 50 stocks are in the 50-1000 yen range")

if __name__ == "__main__":
    asyncio.run(test_limited_screening())
