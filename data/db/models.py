"""Database models for stock data."""
import aiosqlite
from datetime import datetime
from typing import Optional


class DatabaseSchema:
    """Database schema definitions."""

    @staticmethod
    async def create_tables(db_path: str):
        """Create all necessary tables if they don't exist."""
        async with aiosqlite.connect(db_path) as db:
            # Stocks table - master data
            await db.execute("""
                CREATE TABLE IF NOT EXISTS stocks (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    market TEXT,
                    sector TEXT,
                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Daily prices table - OHLCV data
            await db.execute("""
                CREATE TABLE IF NOT EXISTS daily_prices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL,
                    date TEXT NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume INTEGER,
                    adj_close REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(code, date),
                    FOREIGN KEY (code) REFERENCES stocks(code)
                )
            """)

            # Create index for faster queries
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_daily_prices_code_date
                ON daily_prices(code, date)
            """)

            # Screening results table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS screening_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL,
                    date TEXT NOT NULL,
                    score REAL NOT NULL,
                    signal TEXT,
                    reasons TEXT,
                    indicators TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (code) REFERENCES stocks(code)
                )
            """)

            # Create index for screening results
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_screening_results_date_score
                ON screening_results(date, score DESC)
            """)

            # Signal log table (Phase 3.3: シグナル記録・実績照合用)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS signal_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    signal_type TEXT NOT NULL,
                    code TEXT NOT NULL,
                    name TEXT,
                    price_at_signal REAL,
                    detail TEXT,
                    price_1d REAL,
                    price_3d REAL,
                    price_5d REAL,
                    return_1d REAL,
                    return_3d REAL,
                    return_5d REAL,
                    evaluated_at TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            await db.execute("CREATE INDEX IF NOT EXISTS idx_signal_log_date ON signal_log(date)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_signal_log_type ON signal_log(signal_type)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_signal_log_code ON signal_log(code)")

            # Fundamentals table - financial/valuation data
            await db.execute("""
                CREATE TABLE IF NOT EXISTS fundamentals (
                    code TEXT NOT NULL,
                    date TEXT NOT NULL,
                    trailing_pe REAL,
                    forward_pe REAL,
                    price_to_book REAL,
                    dividend_yield REAL,
                    roe REAL,
                    roa REAL,
                    profit_margin REAL,
                    operating_margin REAL,
                    gross_margin REAL,
                    debt_to_equity REAL,
                    current_ratio REAL,
                    free_cashflow REAL,
                    operating_cashflow REAL,
                    revenue_growth REAL,
                    earnings_growth REAL,
                    market_cap REAL,
                    total_revenue REAL,
                    total_debt REAL,
                    total_cash REAL,
                    book_value REAL,
                    payout_ratio REAL,
                    sector TEXT,
                    industry TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (code, date)
                )
            """)

            await db.commit()


class Stock:
    """Stock master data model."""

    def __init__(
        self,
        code: str,
        name: str,
        market: Optional[str] = None,
        sector: Optional[str] = None,
    ):
        self.code = code
        self.name = name
        self.market = market
        self.sector = sector


class DailyPrice:
    """Daily OHLCV price data model."""

    def __init__(
        self,
        code: str,
        date: str,
        open: float,
        high: float,
        low: float,
        close: float,
        volume: int,
        adj_close: Optional[float] = None,
    ):
        self.code = code
        self.date = date
        self.open = open
        self.high = high
        self.low = low
        self.close = close
        self.volume = volume
        self.adj_close = adj_close or close


class ScreeningResult:
    """Screening result model."""

    def __init__(
        self,
        code: str,
        date: str,
        score: float,
        signal: str,
        reasons: str,
        indicators: str,
    ):
        self.code = code
        self.date = date
        self.score = score
        self.signal = signal
        self.reasons = reasons
        self.indicators = indicators
