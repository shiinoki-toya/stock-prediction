"""Stock price data fetcher using yfinance."""
import asyncio
import time
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta
import pandas as pd
import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_fixed
from loguru import logger

from config.settings import settings
from data.db.models import Stock, DailyPrice, DatabaseSchema
from data.db.repository import StockRepository


class PriceFetcher:
    """Fetches stock price data from various sources."""

    JPX_URL = "https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xls"
    BATCH_SIZE = 10  # Reduced from 50 to avoid thread exhaustion
    BATCH_DELAY = 2.0  # Increased from 1.0 to reduce API load
    CACHE_DIR = "/app/data/cache"  # Cache directory
    CACHE_MAX_AGE_DAYS = 7  # Delete caches older than 7 days

    def __init__(self):
        self.repository = StockRepository(settings.DB_PATH)

    async def initialize_db(self):
        """Initialize database tables."""
        await DatabaseSchema.create_tables(settings.DB_PATH)
        logger.info("Database initialized")

    def _get_cache_path(self, date_str: str) -> 'Path':
        """Get cache file path for a given date."""
        from pathlib import Path
        cache_dir = Path(self.CACHE_DIR)
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir / f"jpx_stocks_{date_str}.csv"

    def _save_cache(self, stocks: List[Stock], cache_path: 'Path'):
        """Save stocks to cache file."""
        try:
            import csv
            with open(cache_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['code', 'name', 'market'])
                for stock in stocks:
                    writer.writerow([stock.code, stock.name, stock.market or ''])
            logger.info(f"JPX cache saved: {cache_path} ({len(stocks)} stocks)")
        except Exception as e:
            logger.warning(f"Failed to save cache: {e}")

    def _load_cache(self, cache_path: 'Path') -> List[Stock]:
        """Load stocks from cache file."""
        try:
            import csv
            stocks = []
            with open(cache_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    stocks.append(Stock(
                        code=row['code'],
                        name=row['name'],
                        market=row['market'] if row['market'] else None
                    ))
            logger.info(f"Loaded {len(stocks)} stocks from cache: {cache_path}")
            return stocks
        except Exception as e:
            logger.warning(f"Failed to load cache: {e}")
            return []

    def _cleanup_old_caches(self):
        """Delete cache files older than CACHE_MAX_AGE_DAYS."""
        try:
            from pathlib import Path
            from datetime import datetime, timedelta
            cache_dir = Path(self.CACHE_DIR)
            if not cache_dir.exists():
                return

            cutoff_date = datetime.now() - timedelta(days=self.CACHE_MAX_AGE_DAYS)
            deleted_count = 0

            for cache_file in cache_dir.glob("jpx_stocks_*.csv"):
                if cache_file.stat().st_mtime < cutoff_date.timestamp():
                    cache_file.unlink()
                    deleted_count += 1
                    logger.debug(f"Deleted old cache: {cache_file}")

            if deleted_count > 0:
                logger.info(f"Cleaned up {deleted_count} old cache file(s)")
        except Exception as e:
            logger.warning(f"Failed to cleanup old caches: {e}")

    def _load_latest_cache(self) -> List[Stock]:
        """Load the most recent cache file as fallback."""
        try:
            from pathlib import Path
            cache_dir = Path(self.CACHE_DIR)
            if not cache_dir.exists():
                return []

            cache_files = sorted(cache_dir.glob("jpx_stocks_*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
            if cache_files:
                logger.info(f"Using fallback cache: {cache_files[0]}")
                return self._load_cache(cache_files[0])
            return []
        except Exception as e:
            logger.warning(f"Failed to load latest cache: {e}")
            return []

    def fetch_stock_list(self) -> List[Stock]:
        """
        Fetch list of stocks from JPX with daily caching.

        Caching strategy:
        1. Check for today's cache - use if available
        2. Fetch from JPX if no cache
        3. Save to today's cache
        4. Cleanup old caches (>7 days)
        5. Fallback to latest cache if JPX fails
        """
        from datetime import datetime

        # 1. Check for today's cache
        today = datetime.now().strftime('%Y%m%d')
        cache_path = self._get_cache_path(today)

        if cache_path.exists():
            cached_stocks = self._load_cache(cache_path)
            if cached_stocks:
                return cached_stocks

        # 2. Fetch from JPX
        try:
            logger.info(f"Fetching stock list from JPX: {self.JPX_URL}")
            df = pd.read_excel(self.JPX_URL, engine='xlrd')

            # JPX file columns vary, try to identify code and name columns
            # Typical columns: 'コード', '銘柄名', '市場・商品区分', etc.
            stocks = []

            # Try common column names
            code_col = None
            name_col = None
            market_col = None

            for col in df.columns:
                col_str = str(col).lower()
                # Look for exact match first for stock code (avoid industry/scale codes)
                if code_col is None and (col == 'コード' or col == 'code' or col_str == 'code'):
                    code_col = col
                if name_col is None and ('銘柄名' in str(col) or 'name' in col_str or '名称' in str(col)):
                    name_col = col
                if market_col is None and ('市場' in str(col) or 'market' in col_str):
                    market_col = col

            if code_col is None or name_col is None:
                raise ValueError("Could not identify code or name columns in JPX data")

            for _, row in df.iterrows():
                try:
                    code = str(row[code_col]).strip()
                    name = str(row[name_col]).strip()
                    market = str(row[market_col]).strip() if market_col else None

                    # Skip invalid entries
                    if not code.isdigit() or len(code) != 4:
                        continue

                    # Filter by market (exclude ETF, REIT, etc.)
                    if market_col and market:
                        # Exclude ETFs, REITs, Infrastructure Funds, and other non-stocks
                        exclude_keywords = ['ETF', 'REIT', 'インフラファンド', '優先出資証券',
                                          '出資証券', '投資信託', '上場投信', '不動産投信']
                        if any(kw in market for kw in exclude_keywords):
                            continue

                        # Include only Prime, Standard, Growth markets
                        if not any(m in market for m in ['プライム', 'スタンダード', 'グロース', 'Prime', 'Standard', 'Growth']):
                            continue

                    stocks.append(Stock(
                        code=code + ".T",  # Add Tokyo exchange suffix
                        name=name,
                        market=market,
                    ))
                except Exception as e:
                    continue

            logger.info(f"Fetched {len(stocks)} stocks from JPX")

            # 3. Save to cache
            self._save_cache(stocks, cache_path)

            # 4. Cleanup old caches
            self._cleanup_old_caches()

            return stocks

        except Exception as e:
            logger.warning(f"Failed to fetch from JPX: {e}")

            # 5. Fallback to latest cache
            cached_stocks = self._load_latest_cache()
            if cached_stocks:
                return cached_stocks

            # Last resort: use hardcoded fallback list
            logger.warning("No cache available. Using hardcoded fallback list.")
            return self._get_fallback_stocks()

    def _get_fallback_stocks(self) -> List[Stock]:
        """Return a list of major Japanese stocks as fallback."""
        major_stocks = [
            ("7203.T", "トヨタ自動車"),
            ("6758.T", "ソニーグループ"),
            ("9984.T", "ソフトバンクグループ"),
            ("6861.T", "キーエンス"),
            ("9433.T", "KDDI"),
            ("8306.T", "三菱UFJフィナンシャル・グループ"),
            ("6501.T", "日立製作所"),
            ("7974.T", "任天堂"),
            ("4063.T", "信越化学工業"),
            ("8035.T", "東京エレクトロン"),
        ]
        stocks = [Stock(code=code, name=name, market="プライム") for code, name in major_stocks]
        logger.info(f"Using fallback list with {len(stocks)} major stocks")
        return stocks

    async def filter_universe(self, stocks: List[Stock]) -> List[Stock]:
        """
        Filter stocks based on price and volume criteria with daily caching.

        Criteria:
        - Price: between SCREENING_MIN_PRICE and SCREENING_MAX_PRICE
        - Volume: at least SCREENING_MIN_VOLUME (25-day average)

        Caching strategy:
        1. Check for today's universe cache
        2. If found, return cached filtered stocks
        3. Otherwise, perform filtering and save to cache
        """
        from datetime import datetime
        from pathlib import Path
        import csv

        # Check for today's cache
        today = datetime.now().strftime('%Y%m%d')
        cache_path = Path(self.CACHE_DIR) / f"universe_{today}.csv"

        if cache_path.exists():
            logger.info(f"Using cached universe: {cache_path}")
            cached_stocks = []
            try:
                with open(cache_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        # Find matching stock from input list
                        matching = [s for s in stocks if s.code == row['code']]
                        if matching:
                            cached_stocks.append(matching[0])
                logger.info(f"Loaded {len(cached_stocks)} stocks from universe cache")
                return cached_stocks
            except Exception as e:
                logger.warning(f"Failed to load universe cache: {e}, performing fresh filtering")

        logger.info(f"Filtering {len(stocks)} stocks by price and volume")
        filtered = []

        for i in range(0, len(stocks), self.BATCH_SIZE):
            batch = stocks[i:i + self.BATCH_SIZE]
            codes = [s.code for s in batch]

            try:
                # Fetch recent data (30 days) to calculate average volume
                data = yf.download(
                    codes,
                    period="1mo",
                    group_by='ticker',
                    auto_adjust=False,
                    progress=False,
                    threads=False  # Disable threading to avoid thread exhaustion
                )

                for stock in batch:
                    try:
                        # Handle MultiIndex columns from yfinance
                        if isinstance(data.columns, pd.MultiIndex):
                            if stock.code in [col[0] for col in data.columns]:
                                stock_data = data[stock.code]
                            else:
                                continue
                        else:
                            stock_data = data

                        if stock_data.empty:
                            continue

                        # Get latest price
                        latest_price = stock_data['Close'].iloc[-1]

                        # Calculate 25-day average volume
                        avg_volume = stock_data['Volume'].tail(25).mean()

                        # Apply filters
                        if (settings.SCREENING_MIN_PRICE <= latest_price <= settings.SCREENING_MAX_PRICE
                            and avg_volume >= settings.SCREENING_MIN_VOLUME):
                            filtered.append(stock)
                            logger.debug(f"Passed: {stock.code} - Price: {latest_price:.0f}, Volume: {avg_volume:.0f}")

                    except Exception as e:
                        logger.debug(f"Error filtering {stock.code}: {e}")
                        continue

                # Rate limiting
                if i + self.BATCH_SIZE < len(stocks):
                    time.sleep(self.BATCH_DELAY)

            except Exception as e:
                logger.error(f"Batch filtering error: {e}")
                continue

        logger.info(f"Filtered to {len(filtered)} stocks")

        # Save to cache
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            with open(cache_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['code', 'name', 'market'])
                for stock in filtered:
                    writer.writerow([stock.code, stock.name, stock.market or ''])
            logger.info(f"Universe cache saved: {cache_path} ({len(filtered)} stocks)")
        except Exception as e:
            logger.warning(f"Failed to save universe cache: {e}")

        return filtered

    @retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
    def fetch_ohlcv(self, codes: List[str], period: str = "100d") -> pd.DataFrame:
        """
        Fetch OHLCV data for given stock codes.

        Args:
            codes: List of stock codes (e.g., ['7203.T', '6758.T'])
            period: Period to fetch (e.g., '100d', '1mo', '1y')

        Returns:
            DataFrame with OHLCV data
        """
        logger.info(f"Fetching OHLCV data for {len(codes)} stocks, period={period}")

        try:
            data = yf.download(
                codes,
                period=period,
                group_by='ticker',
                auto_adjust=False,
                progress=False,
                threads=False  # Disable threading to avoid thread exhaustion
            )

            return data

        except Exception as e:
            logger.error(f"Error fetching OHLCV data: {e}")
            raise

    async def fetch_and_store_prices(self, stocks: List[Stock], period: str = "100d") -> int:
        """
        Fetch OHLCV data for stocks and store in database with incremental updates.

        Strategy:
        1. Check latest date in DB for each stock
        2. If no data or data is old, fetch full period
        3. If recent data exists, fetch only new days
        4. Skip if data is up-to-date (within 1 day)

        Returns:
            Number of price records stored
        """
        from datetime import datetime, timedelta

        total_stored = 0
        skipped_count = 0
        full_fetch_count = 0
        incremental_count = 0

        for i in range(0, len(stocks), self.BATCH_SIZE):
            batch = stocks[i:i + self.BATCH_SIZE]

            # Determine fetch strategy for each stock in batch
            stocks_to_fetch = []
            fetch_periods = {}

            for stock in batch:
                latest_date = await self.repository.get_latest_date(stock.code)

                if latest_date is None:
                    # No data: full fetch
                    stocks_to_fetch.append(stock)
                    fetch_periods[stock.code] = period
                    full_fetch_count += 1
                else:
                    # Calculate days since last update
                    latest_dt = datetime.strptime(latest_date, '%Y-%m-%d')
                    today = datetime.now()
                    days_diff = (today - latest_dt).days

                    if days_diff <= 1:
                        # Data is up-to-date, skip
                        skipped_count += 1
                        logger.debug(f"Skipping {stock.code}: data is up-to-date (last: {latest_date})")
                        continue
                    else:
                        # Incremental fetch: only fetch missing days + buffer
                        stocks_to_fetch.append(stock)
                        fetch_days = days_diff + 5  # Add 5 days buffer for safety
                        fetch_periods[stock.code] = f"{fetch_days}d"
                        incremental_count += 1
                        logger.debug(f"Incremental fetch for {stock.code}: {fetch_days} days (last: {latest_date})")

            if not stocks_to_fetch:
                logger.info(f"Batch {i//self.BATCH_SIZE + 1}: All stocks up-to-date, skipping")
                continue

            codes = [s.code for s in stocks_to_fetch]

            try:
                logger.info(f"Processing batch {i//self.BATCH_SIZE + 1}/{(len(stocks)-1)//self.BATCH_SIZE + 1} ({len(stocks_to_fetch)} stocks)")

                # Fetch data (use longest period needed in this batch)
                max_period = max(fetch_periods.values(), key=lambda p: int(p.replace('d', '')))
                data = self.fetch_ohlcv(codes, max_period)

                # Store in database
                prices = []

                for stock in batch:
                    try:
                        # yfinance returns MultiIndex columns even for single stock
                        # Check if data has MultiIndex columns
                        if isinstance(data.columns, pd.MultiIndex):
                            # For single stock, the ticker is in column level 0
                            if stock.code in [col[0] for col in data.columns]:
                                stock_data = data[stock.code]
                            else:
                                logger.warning(f"No data found for {stock.code}")
                                continue
                        else:
                            # Fallback: data is already for single stock
                            stock_data = data

                        if stock_data.empty:
                            continue

                        # Convert to DailyPrice objects
                        for date, row in stock_data.iterrows():
                            try:
                                close_val = row['Close']
                                volume_val = row['Volume']

                                if pd.notna(close_val) and pd.notna(volume_val):
                                    prices.append(DailyPrice(
                                        code=stock.code,
                                        date=date.strftime('%Y-%m-%d'),
                                        open=float(row['Open']),
                                        high=float(row['High']),
                                        low=float(row['Low']),
                                        close=float(close_val),
                                        volume=int(volume_val),
                                        adj_close=float(row['Adj Close']) if pd.notna(row.get('Adj Close')) else float(close_val)
                                    ))
                            except Exception as e:
                                logger.debug(f"Error processing row for {stock.code} on {date}: {e}")
                                continue

                    except Exception as e:
                        logger.error(f"Error processing {stock.code}: {e}")
                        continue

                # Batch insert
                if prices:
                    await self.repository.insert_daily_prices_batch(prices)
                    total_stored += len(prices)
                    logger.info(f"Stored {len(prices)} price records")

                # Rate limiting
                if i + self.BATCH_SIZE < len(stocks):
                    time.sleep(self.BATCH_DELAY)

            except Exception as e:
                logger.error(f"Batch processing error: {e}")
                continue

        logger.info(f"Total stored: {total_stored} price records")
        logger.info(f"Fetch statistics: {full_fetch_count} full, {incremental_count} incremental, {skipped_count} skipped")
        return total_stored

    async def update_stock_universe(self) -> int:
        """
        Update the stock universe (fetch and filter stocks).

        Returns:
            Number of stocks in the filtered universe
        """
        # Initialize DB
        await self.initialize_db()

        # Fetch stock list
        all_stocks = self.fetch_stock_list()

        # Filter by price and volume
        filtered_stocks = await self.filter_universe(all_stocks)

        # Store in database
        await self.repository.insert_stocks_batch(filtered_stocks)

        logger.info(f"Updated stock universe: {len(filtered_stocks)} stocks")
        return len(filtered_stocks)
