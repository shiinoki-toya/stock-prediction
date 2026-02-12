#!/usr/bin/env python3
"""Test low-price stock screening."""
import asyncio
import sys
sys.path.insert(0, '/app')

from loguru import logger
from core.screener import StockScreener

async def test_screening():
    """Test full screening pipeline."""
    logger.info("=" * 60)
    logger.info("Testing Low-Price Stock Screening")
    logger.info("=" * 60)

    screener = StockScreener()

    # Run full screening
    logger.info("Running low-price stock screening from JPX...")
    logger.info("Filtering: 50-1000 yen, 100,000+ shares volume")
    logger.info("Minimum score: 60.0")
    logger.info("")

    try:
        summary = await screener.run_full_screening(
            update_universe=True,  # Fetch fresh stock list from JPX
            fetch_prices=True,     # Fetch latest prices
            min_score=60.0,       # Show stocks with score >= 60
            max_results=10        # Limit to top 10
        )

        # Display results
        formatted = screener.format_screening_summary(summary)
        print("\n" + formatted + "\n")

        logger.info("=" * 60)
        logger.info("Test completed successfully!")
        logger.info("=" * 60)

    except Exception as e:
        logger.error(f"Test failed: {e}", exc_info=True)
        raise

if __name__ == "__main__":
    asyncio.run(test_screening())
