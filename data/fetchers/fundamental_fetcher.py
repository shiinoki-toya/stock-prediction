"""Fundamental data fetcher using yfinance."""
import asyncio
import time
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta

import yfinance as yf
from loguru import logger

from config.settings import settings
from data.db.models import DatabaseSchema
from data.db.repository import StockRepository


class FundamentalFetcher:
    """Fetches and stores fundamental data from yfinance."""

    # yfinance key -> our DB column mapping
    INDICATORS = {
        # Valuation
        'trailing_pe': 'trailingPE',
        'forward_pe': 'forwardPE',
        'price_to_book': 'priceToBook',
        'dividend_yield': 'dividendYield',

        # Profitability
        'roe': 'returnOnEquity',
        'roa': 'returnOnAssets',
        'profit_margin': 'profitMargins',
        'operating_margin': 'operatingMargins',
        'gross_margin': 'grossMargins',

        # Financial safety
        'debt_to_equity': 'debtToEquity',
        'current_ratio': 'currentRatio',
        'free_cashflow': 'freeCashflow',
        'operating_cashflow': 'operatingCashflow',

        # Growth
        'revenue_growth': 'revenueGrowth',
        'earnings_growth': 'earningsGrowth',

        # Size & structure
        'market_cap': 'marketCap',
        'total_revenue': 'totalRevenue',
        'total_debt': 'totalDebt',
        'total_cash': 'totalCash',
        'book_value': 'bookValue',
        'payout_ratio': 'payoutRatio',

        # Classification
        'sector': 'sector',
        'industry': 'industry',
    }

    BATCH_SIZE = 10
    CACHE_DAYS = 7  # Refetch fundamentals after 7 days

    def __init__(self):
        self.repository = StockRepository(settings.DB_PATH)

    def _fetch_single(self, code: str) -> Optional[Dict[str, Any]]:
        """Fetch fundamental data for a single stock."""
        try:
            info = yf.Ticker(code).info
            if not info or len(info) <= 5:
                logger.warning(f"{code}: No data from yfinance")
                return None

            result = {
                'code': code,
                'date': datetime.now().strftime('%Y-%m-%d'),
            }
            for our_key, yf_key in self.INDICATORS.items():
                result[our_key] = info.get(yf_key)

            # Normalize values from yfinance
            self._normalize_fundamentals(result)

            return result
        except Exception as e:
            logger.warning(f"{code}: Failed to fetch fundamentals: {e}")
            return None

    @staticmethod
    def _normalize_fundamentals(data: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize yfinance values to consistent format.

        yfinance returns dividendYield as percentage (e.g. 7.35 = 7.35%)
        but ROE/ROA/margins as decimal (e.g. 0.15 = 15%).
        We normalize dividend_yield to decimal for consistency.
        Also clamp/nullify obvious outliers.
        """
        # dividend_yield: yfinance returns % value (e.g. 7.35 = 7.35%, 0.3 = 0.3%)
        # Always divide by 100 to convert to decimal for consistency with ROE/ROA
        dy = data.get('dividend_yield')
        if dy is not None:
            data['dividend_yield'] = dy / 100.0
            if data['dividend_yield'] > 0.30:
                # >30% dividend yield is almost certainly wrong
                data['dividend_yield'] = None

        # trailing_pe: nullify extreme values
        pe = data.get('trailing_pe')
        if pe is not None and (pe < 0 or pe > 500):
            data['trailing_pe'] = None

        # price_to_book: nullify extreme values
        pbr = data.get('price_to_book')
        if pbr is not None and (pbr < 0 or pbr > 50):
            data['price_to_book'] = None

        # ROE/ROA: should be decimal. Very extreme values → null
        for key in ('roe', 'roa'):
            val = data.get(key)
            if val is not None and (val > 5.0 or val < -5.0):
                data[key] = None

        return data

    async def fetch_and_store(self, codes: List[str]) -> List[Dict[str, Any]]:
        """
        Fetch fundamentals for all codes and store to DB.
        Skips stocks that have been fetched within CACHE_DAYS.

        Returns:
            List of fetched fundamental data dicts.
        """
        await DatabaseSchema.create_tables(settings.DB_PATH)

        results = []
        skipped = 0
        errors = 0
        today = datetime.now().strftime('%Y-%m-%d')
        cutoff = (datetime.now() - timedelta(days=self.CACHE_DAYS)).strftime('%Y-%m-%d')

        for i, code in enumerate(codes):
            # Check cache
            last_date = await self.repository.get_fundamental_date(code)
            if last_date and last_date >= cutoff:
                skipped += 1
                continue

            # Fetch
            data = self._fetch_single(code)
            if data:
                await self.repository.upsert_fundamental(data)
                results.append(data)
            else:
                errors += 1

            # Rate limiting
            if (i + 1) % self.BATCH_SIZE == 0:
                logger.info(f"  ファンダメンタル取得進捗: {i+1}/{len(codes)} "
                            f"(取得: {len(results)}, スキップ: {skipped}, エラー: {errors})")
                await asyncio.sleep(1.0)
            else:
                await asyncio.sleep(0.3)

        logger.info(f"ファンダメンタル取得完了: 取得={len(results)}, "
                    f"スキップ={skipped}, エラー={errors}")
        return results

    async def load_from_db(self, date: Optional[str] = None) -> List[Dict[str, Any]]:
        """Load all fundamental data from DB (latest per stock)."""
        return await self.repository.get_fundamentals(date=date)

    async def fetch_all(self) -> List[Dict[str, Any]]:
        """Fetch fundamentals for all stocks in DB and return results."""
        import aiosqlite
        async with aiosqlite.connect(settings.DB_PATH) as db:
            async with db.execute(
                "SELECT DISTINCT code FROM stocks WHERE code NOT LIKE '100_.T' ORDER BY code"
            ) as cursor:
                codes = [row[0] for row in await cursor.fetchall()]

        logger.info(f"全{len(codes)}銘柄のファンダメンタルデータ取得開始")
        await self.fetch_and_store(codes)
        return await self.load_from_db()
