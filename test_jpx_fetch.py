#!/usr/bin/env python3
"""Test JPX stock list retrieval."""
import asyncio
import sys
sys.path.insert(0, '/app')

from data.fetchers.price_fetcher import PriceFetcher
from loguru import logger

async def test_jpx_fetch():
    """Test fetching stock list from JPX."""
    logger.info("=" * 60)
    logger.info("Testing JPX Stock List Retrieval")
    logger.info("=" * 60)

    fetcher = PriceFetcher()

    # Fetch stock list
    stocks = fetcher.fetch_stock_list()

    logger.info(f"Total stocks fetched: {len(stocks)}")

    # Analyze the results
    markets = {}
    for stock in stocks:
        market = stock.market or "Unknown"
        markets[market] = markets.get(market, 0) + 1

    logger.info("\nMarket distribution:")
    for market, count in sorted(markets.items(), key=lambda x: x[1], reverse=True):
        logger.info(f"  {market}: {count} stocks")

    # Show first 10 stocks
    logger.info("\nFirst 10 stocks:")
    for i, stock in enumerate(stocks[:10], 1):
        logger.info(f"  {i}. {stock.code} - {stock.name} ({stock.market})")

    # Now filter by price and volume
    logger.info("\n" + "=" * 60)
    logger.info("Filtering by price (50-1000 yen) and volume (100,000+ shares)")
    logger.info("=" * 60)

    filtered = await fetcher.filter_universe(stocks[:100])  # Test with first 100 stocks

    logger.info(f"\nFiltered stocks: {len(filtered)}")
    for stock in filtered:
        logger.info(f"  {stock.code} - {stock.name}")

    logger.info("\n" + "=" * 60)
    logger.info("Test completed!")
    logger.info("=" * 60)

if __name__ == "__main__":
    asyncio.run(test_jpx_fetch())
