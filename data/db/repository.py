"""Database repository for CRUD operations."""
import aiosqlite
import json
from typing import List, Optional, Dict, Any
from datetime import datetime
from data.db.models import Stock, DailyPrice, ScreeningResult


class StockRepository:
    """Repository for stock data operations."""

    def __init__(self, db_path: str):
        self.db_path = db_path

    async def insert_stock(self, stock: Stock) -> None:
        """Insert or update a stock."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO stocks (code, name, market, sector, last_updated)
                VALUES (?, ?, ?, ?, ?)
                """,
                (stock.code, stock.name, stock.market, stock.sector, datetime.now()),
            )
            await db.commit()

    async def insert_stocks_batch(self, stocks: List[Stock]) -> None:
        """Insert or update multiple stocks."""
        async with aiosqlite.connect(self.db_path) as db:
            data = [
                (s.code, s.name, s.market, s.sector, datetime.now()) for s in stocks
            ]
            await db.executemany(
                """
                INSERT OR REPLACE INTO stocks (code, name, market, sector, last_updated)
                VALUES (?, ?, ?, ?, ?)
                """,
                data,
            )
            await db.commit()

    async def get_stock(self, code: str) -> Optional[Stock]:
        """Get a stock by code."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT code, name, market, sector FROM stocks WHERE code = ?", (code,)
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    return Stock(
                        code=row["code"],
                        name=row["name"],
                        market=row["market"],
                        sector=row["sector"],
                    )
                return None

    async def get_all_stocks(self) -> List[Stock]:
        """Get all stocks."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT code, name, market, sector FROM stocks"
            ) as cursor:
                rows = await cursor.fetchall()
                return [
                    Stock(
                        code=row["code"],
                        name=row["name"],
                        market=row["market"],
                        sector=row["sector"],
                    )
                    for row in rows
                ]

    async def insert_daily_price(self, price: DailyPrice) -> None:
        """Insert or update a daily price."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO daily_prices
                (code, date, open, high, low, close, volume, adj_close)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    price.code,
                    price.date,
                    price.open,
                    price.high,
                    price.low,
                    price.close,
                    price.volume,
                    price.adj_close,
                ),
            )
            await db.commit()

    async def insert_daily_prices_batch(self, prices: List[DailyPrice]) -> None:
        """Insert or update multiple daily prices."""
        async with aiosqlite.connect(self.db_path) as db:
            data = [
                (
                    p.code,
                    p.date,
                    p.open,
                    p.high,
                    p.low,
                    p.close,
                    p.volume,
                    p.adj_close,
                )
                for p in prices
            ]
            await db.executemany(
                """
                INSERT OR REPLACE INTO daily_prices
                (code, date, open, high, low, close, volume, adj_close)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                data,
            )
            await db.commit()

    async def get_daily_prices(
        self, code: str, start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> List[DailyPrice]:
        """Get daily prices for a stock."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            query = "SELECT * FROM daily_prices WHERE code = ?"
            params = [code]

            if start_date:
                query += " AND date >= ?"
                params.append(start_date)
            if end_date:
                query += " AND date <= ?"
                params.append(end_date)

            query += " ORDER BY date ASC"

            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                return [
                    DailyPrice(
                        code=row["code"],
                        date=row["date"],
                        open=row["open"],
                        high=row["high"],
                        low=row["low"],
                        close=row["close"],
                        volume=row["volume"],
                        adj_close=row["adj_close"],
                    )
                    for row in rows
                ]

    async def get_latest_date(self, code: str) -> Optional[str]:
        """Get the latest date for which we have price data for a stock."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT MAX(date) as latest_date FROM daily_prices WHERE code = ?",
                (code,)
            ) as cursor:
                row = await cursor.fetchone()
                if row and row[0]:
                    return row[0]
                return None

    async def insert_screening_result(self, result: ScreeningResult) -> None:
        """Insert a screening result."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO screening_results
                (code, date, score, signal, reasons, indicators)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    result.code,
                    result.date,
                    result.score,
                    result.signal,
                    result.reasons,
                    result.indicators,
                ),
            )
            await db.commit()

    async def get_screening_results(
        self, date: str, min_score: float = 0.0
    ) -> List[Dict[str, Any]]:
        """Get screening results for a specific date."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT sr.*, s.name
                FROM screening_results sr
                JOIN stocks s ON sr.code = s.code
                WHERE sr.date = ? AND sr.score >= ?
                ORDER BY sr.score DESC
                """,
                (date, min_score),
            ) as cursor:
                rows = await cursor.fetchall()
                return [
                    {
                        "code": row["code"],
                        "name": row["name"],
                        "date": row["date"],
                        "score": row["score"],
                        "signal": row["signal"],
                        "reasons": json.loads(row["reasons"]) if row["reasons"] else [],
                        "indicators": json.loads(row["indicators"]) if row["indicators"] else {},
                    }
                    for row in rows
                ]

    async def upsert_fundamental(self, data: Dict[str, Any]) -> None:
        """Insert or update a fundamental data record."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO fundamentals
                (code, date, trailing_pe, forward_pe, price_to_book, dividend_yield,
                 roe, roa, profit_margin, operating_margin, gross_margin,
                 debt_to_equity, current_ratio, free_cashflow, operating_cashflow,
                 revenue_growth, earnings_growth, market_cap, total_revenue,
                 total_debt, total_cash, book_value, payout_ratio, sector, industry,
                 updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    data['code'], data['date'],
                    data.get('trailing_pe'), data.get('forward_pe'),
                    data.get('price_to_book'), data.get('dividend_yield'),
                    data.get('roe'), data.get('roa'),
                    data.get('profit_margin'), data.get('operating_margin'),
                    data.get('gross_margin'), data.get('debt_to_equity'),
                    data.get('current_ratio'), data.get('free_cashflow'),
                    data.get('operating_cashflow'), data.get('revenue_growth'),
                    data.get('earnings_growth'), data.get('market_cap'),
                    data.get('total_revenue'), data.get('total_debt'),
                    data.get('total_cash'), data.get('book_value'),
                    data.get('payout_ratio'), data.get('sector'), data.get('industry'),
                ),
            )
            await db.commit()

    async def upsert_fundamentals_batch(self, records: List[Dict[str, Any]]) -> None:
        """Insert or update multiple fundamental data records."""
        async with aiosqlite.connect(self.db_path) as db:
            data = [
                (
                    r['code'], r['date'],
                    r.get('trailing_pe'), r.get('forward_pe'),
                    r.get('price_to_book'), r.get('dividend_yield'),
                    r.get('roe'), r.get('roa'),
                    r.get('profit_margin'), r.get('operating_margin'),
                    r.get('gross_margin'), r.get('debt_to_equity'),
                    r.get('current_ratio'), r.get('free_cashflow'),
                    r.get('operating_cashflow'), r.get('revenue_growth'),
                    r.get('earnings_growth'), r.get('market_cap'),
                    r.get('total_revenue'), r.get('total_debt'),
                    r.get('total_cash'), r.get('book_value'),
                    r.get('payout_ratio'), r.get('sector'), r.get('industry'),
                )
                for r in records
            ]
            await db.executemany(
                """
                INSERT OR REPLACE INTO fundamentals
                (code, date, trailing_pe, forward_pe, price_to_book, dividend_yield,
                 roe, roa, profit_margin, operating_margin, gross_margin,
                 debt_to_equity, current_ratio, free_cashflow, operating_cashflow,
                 revenue_growth, earnings_growth, market_cap, total_revenue,
                 total_debt, total_cash, book_value, payout_ratio, sector, industry,
                 updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                data,
            )
            await db.commit()

    async def get_fundamentals(self, code: Optional[str] = None,
                                date: Optional[str] = None) -> List[Dict[str, Any]]:
        """Get fundamental data. If no code/date, returns latest for all stocks."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if code and date:
                query = "SELECT * FROM fundamentals WHERE code = ? AND date = ?"
                params = [code, date]
            elif code:
                query = "SELECT * FROM fundamentals WHERE code = ? ORDER BY date DESC LIMIT 1"
                params = [code]
            elif date:
                query = "SELECT * FROM fundamentals WHERE date = ?"
                params = [date]
            else:
                # Latest record for each stock
                query = """
                    SELECT f.* FROM fundamentals f
                    INNER JOIN (
                        SELECT code, MAX(date) as max_date
                        FROM fundamentals GROUP BY code
                    ) latest ON f.code = latest.code AND f.date = latest.max_date
                """
                params = []

            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_fundamental_date(self, code: str) -> Optional[str]:
        """Get the latest fundamental data date for a stock."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT MAX(date) FROM fundamentals WHERE code = ?", (code,)
            ) as cursor:
                row = await cursor.fetchone()
                return row[0] if row and row[0] else None

    async def delete_old_prices(self, days: int = 200) -> None:
        """Delete price data older than specified days."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                DELETE FROM daily_prices
                WHERE date < date('now', '-' || ? || ' days')
                """,
                (days,),
            )
            await db.commit()
