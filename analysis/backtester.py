"""Backtesting engine for strategy validation."""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from loguru import logger
import numpy as np
import pandas as pd
import random

from data.db.repository import StockRepository
from analysis.technical import TechnicalAnalyzer
from config.settings import settings


@dataclass
class TradeRecord:
    """Record of a single trade."""
    code: str
    name: str
    entry_date: str
    entry_price: float
    entry_score: float
    entry_signal: str
    exit_date: str
    exit_price: float
    holding_days: int
    return_pct: float
    profit_loss: float
    exit_reason: str

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'code': self.code,
            'name': self.name,
            'entry_date': self.entry_date,
            'entry_price': self.entry_price,
            'entry_score': self.entry_score,
            'entry_signal': self.entry_signal,
            'exit_date': self.exit_date,
            'exit_price': self.exit_price,
            'holding_days': self.holding_days,
            'return_pct': self.return_pct,
            'profit_loss': self.profit_loss,
            'exit_reason': self.exit_reason,
        }


@dataclass
class BacktestResult:
    """Results of a backtest run."""
    start_date: str
    end_date: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_return: float
    average_return: float
    max_drawdown: float
    sharpe_ratio: float
    profit_factor: float
    trades: List[TradeRecord] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'start_date': self.start_date,
            'end_date': self.end_date,
            'total_trades': self.total_trades,
            'winning_trades': self.winning_trades,
            'losing_trades': self.losing_trades,
            'win_rate': self.win_rate,
            'total_return': self.total_return,
            'average_return': self.average_return,
            'max_drawdown': self.max_drawdown,
            'sharpe_ratio': self.sharpe_ratio,
            'profit_factor': self.profit_factor,
            'trades': [t.to_dict() for t in self.trades],
        }


class Backtester:
    """Backtesting engine for validating trading strategies."""

    def __init__(
        self,
        min_score: float = 60.0,
        holding_days: int = 5,
        stop_loss_pct: float = -10.0,
        take_profit_pct: float = 15.0,
        initial_capital: float = 1000000.0,
        position_size: float = 100000.0,
        contrarian_mode: bool = False,
    ):
        """
        Initialize backtester.

        Args:
            min_score: Minimum score to enter a trade (default: 60.0)
            holding_days: Maximum holding period in days (default: 5)
            stop_loss_pct: Stop loss percentage (default: -10.0%)
            take_profit_pct: Take profit percentage (default: 15.0%)
            initial_capital: Initial capital in JPY (default: 1,000,000)
            position_size: Position size per trade in JPY (default: 100,000)
            contrarian_mode: Use contrarian strategy (select LOW scores instead of HIGH) (default: False)
        """
        self.repository = StockRepository(settings.DB_PATH)
        self.analyzer = TechnicalAnalyzer()
        self.min_score = min_score
        self.holding_days = holding_days
        self.stop_loss_pct = stop_loss_pct
        self.take_profit_pct = take_profit_pct
        self.initial_capital = initial_capital
        self.position_size = position_size
        self.contrarian_mode = contrarian_mode

    async def get_screening_results_by_date(
        self,
        date: str,
        min_score: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """
        Get screening results for a specific date.

        Args:
            date: Date in YYYY-MM-DD format
            min_score: Minimum score filter (uses self.min_score if None)

        Returns:
            List of screening results
        """
        score_threshold = min_score if min_score is not None else self.min_score
        results = await self.repository.get_screening_results(date, score_threshold)
        return results

    async def get_price_at_date(
        self,
        code: str,
        target_date: str
    ) -> Optional[float]:
        """
        Get the closing price for a stock on a specific date.

        Args:
            code: Stock code
            target_date: Target date in YYYY-MM-DD format

        Returns:
            Closing price or None if not available
        """
        # Get price data around the target date
        prices = await self.repository.get_daily_prices(code, target_date, target_date)

        if prices:
            return prices[0].close
        return None

    async def simulate_trade(
        self,
        code: str,
        name: str,
        entry_date: str,
        entry_price: float,
        entry_score: float,
        entry_signal: str,
    ) -> Optional[TradeRecord]:
        """
        Simulate a single trade with stop loss and take profit.

        Args:
            code: Stock code
            name: Stock name
            entry_date: Entry date
            entry_price: Entry price
            entry_score: Entry score
            entry_signal: Entry signal

        Returns:
            TradeRecord or None if trade cannot be executed
        """
        # Calculate exit date (holding_days later)
        entry_dt = datetime.strptime(entry_date, '%Y-%m-%d')
        max_exit_dt = entry_dt + timedelta(days=self.holding_days)
        max_exit_date = max_exit_dt.strftime('%Y-%m-%d')

        # Get price data for holding period
        prices = await self.repository.get_daily_prices(
            code,
            entry_date,
            max_exit_date
        )

        if len(prices) < 2:
            # Not enough data to simulate trade
            logger.debug(f"Skipping trade {code}: insufficient price data")
            return None

        # Check each day for stop loss or take profit
        exit_date = None
        exit_price = None
        exit_reason = None

        for i, price_record in enumerate(prices[1:], 1):  # Skip entry day
            current_price = price_record.close
            return_pct = ((current_price - entry_price) / entry_price) * 100

            # Check stop loss
            if return_pct <= self.stop_loss_pct:
                exit_date = price_record.date
                exit_price = current_price
                exit_reason = f"損切り ({return_pct:.2f}%)"
                break

            # Check take profit
            if return_pct >= self.take_profit_pct:
                exit_date = price_record.date
                exit_price = current_price
                exit_reason = f"利確 ({return_pct:.2f}%)"
                break

            # Check holding period
            if i >= self.holding_days:
                exit_date = price_record.date
                exit_price = current_price
                exit_reason = f"期限満了 ({self.holding_days}日)"
                break

        # If no exit condition met, use last available price
        if exit_date is None:
            exit_date = prices[-1].date
            exit_price = prices[-1].close
            return_pct = ((exit_price - entry_price) / entry_price) * 100
            exit_reason = "データ終了"

        # Calculate holding days
        entry_dt = datetime.strptime(entry_date, '%Y-%m-%d')
        exit_dt = datetime.strptime(exit_date, '%Y-%m-%d')
        holding_days = (exit_dt - entry_dt).days

        # Calculate profit/loss
        return_pct = ((exit_price - entry_price) / entry_price) * 100
        shares = self.position_size / entry_price
        profit_loss = (exit_price - entry_price) * shares

        return TradeRecord(
            code=code,
            name=name,
            entry_date=entry_date,
            entry_price=entry_price,
            entry_score=entry_score,
            entry_signal=entry_signal,
            exit_date=exit_date,
            exit_price=exit_price,
            holding_days=holding_days,
            return_pct=return_pct,
            profit_loss=profit_loss,
            exit_reason=exit_reason,
        )

    def calculate_metrics(self, trades: List[TradeRecord]) -> Dict[str, float]:
        """
        Calculate performance metrics from trade records.

        Args:
            trades: List of trade records

        Returns:
            Dictionary of metrics
        """
        if not trades:
            return {
                'total_trades': 0,
                'winning_trades': 0,
                'losing_trades': 0,
                'win_rate': 0.0,
                'total_return': 0.0,
                'average_return': 0.0,
                'max_drawdown': 0.0,
                'sharpe_ratio': 0.0,
                'profit_factor': 0.0,
            }

        # Basic counts
        total_trades = len(trades)
        winning_trades = len([t for t in trades if t.profit_loss > 0])
        losing_trades = len([t for t in trades if t.profit_loss <= 0])

        # Win rate
        win_rate = (winning_trades / total_trades) * 100 if total_trades > 0 else 0.0

        # Returns
        returns = [t.return_pct for t in trades]
        total_return = sum(returns)
        average_return = np.mean(returns) if returns else 0.0

        # Max drawdown
        cumulative_returns = np.cumsum(returns)
        running_max = np.maximum.accumulate(cumulative_returns)
        drawdowns = running_max - cumulative_returns
        max_drawdown = np.max(drawdowns) if len(drawdowns) > 0 else 0.0

        # Sharpe ratio (assuming risk-free rate = 0)
        sharpe_ratio = (np.mean(returns) / np.std(returns)) if len(returns) > 1 and np.std(returns) > 0 else 0.0

        # Profit factor
        gross_profit = sum([t.profit_loss for t in trades if t.profit_loss > 0])
        gross_loss = abs(sum([t.profit_loss for t in trades if t.profit_loss < 0]))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0.0

        return {
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': win_rate,
            'total_return': total_return,
            'average_return': average_return,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe_ratio,
            'profit_factor': profit_factor,
        }

    async def run(
        self,
        start_date: str,
        end_date: str,
        max_positions: int = 5,
        random_select: bool = False,
        random_seed: int = 42,
    ) -> BacktestResult:
        """
        Run backtest for a date range.

        This method prevents lookback bias by calculating scores on each day
        using only data available up to that point.

        Args:
            start_date: Start date in YYYY-MM-DD format
            end_date: End date in YYYY-MM-DD format
            max_positions: Maximum number of concurrent positions (default: 5)
            random_select: Use random selection instead of score-based (default: False)
            random_seed: Random seed for reproducibility (default: 42)

        Returns:
            BacktestResult with performance metrics and trade records
        """
        if random_select:
            random.seed(random_seed)

        # Determine strategy mode
        if random_select:
            mode = "RANDOM"
        elif self.contrarian_mode:
            mode = "CONTRARIAN (LOW SCORE)"
        else:
            mode = "SCORE-BASED (HIGH SCORE)"

        logger.info("=" * 60)
        logger.info(f"Starting backtest ({mode})")
        logger.info("=" * 60)
        logger.info(f"Period: {start_date} to {end_date}")
        logger.info(f"Parameters:")
        logger.info(f"  Min score: {self.min_score}")
        logger.info(f"  Holding days: {self.holding_days}")
        logger.info(f"  Stop loss: {self.stop_loss_pct}%")
        logger.info(f"  Take profit: {self.take_profit_pct}%")
        logger.info(f"  Position size: ¥{self.position_size:,.0f}")
        logger.info(f"  Max positions: {max_positions}")
        if self.contrarian_mode:
            logger.info(f"  Strategy: Contrarian (select LOW scores)")
        if random_select:
            logger.info(f"  Random seed: {random_seed}")
        logger.info("")

        # Get all stocks (exclude test data 1001.T-1005.T)
        import aiosqlite
        async with aiosqlite.connect(settings.DB_PATH) as db:
            async with db.execute(
                "SELECT code, name FROM stocks WHERE code NOT LIKE '100_.T' ORDER BY code"
            ) as cursor:
                stock_rows = await cursor.fetchall()
                stocks = [(row[0], row[1]) for row in stock_rows]

        if not stocks:
            logger.error("No stocks found in database")
            return self._empty_result(start_date, end_date)

        logger.info(f"Universe: {len(stocks)} stocks")

        # Get all trading dates in the period
        async with aiosqlite.connect(settings.DB_PATH) as db:
            async with db.execute(
                """
                SELECT DISTINCT date FROM daily_prices
                WHERE date >= ? AND date <= ?
                ORDER BY date ASC
                """,
                (start_date, end_date)
            ) as cursor:
                date_rows = await cursor.fetchall()
                trading_dates = [row[0] for row in date_rows]

        if not trading_dates:
            logger.error("No trading dates found in period")
            return self._empty_result(start_date, end_date)

        logger.info(f"Trading dates: {len(trading_dates)} days")
        logger.info("")

        all_trades = []
        active_positions = []  # List of (code, entry_date)

        # Main backtest loop
        for i, current_date in enumerate(trading_dates):
            logger.debug(f"[{i+1}/{len(trading_dates)}] Processing {current_date}")

            # Calculate scores for all stocks on this date
            candidates = []
            for code, name in stocks:
                # Skip if already in position
                if any(pos[0] == code for pos in active_positions):
                    continue

                # Get price data up to current date
                prices = await self.repository.get_daily_prices(code, end_date=current_date)

                if not prices or len(prices) < 75:
                    continue

                # Convert to DataFrame
                df = pd.DataFrame([
                    {
                        'date': p.date,
                        'open': p.open,
                        'high': p.high,
                        'low': p.low,
                        'close': p.close,
                        'volume': p.volume,
                    }
                    for p in prices
                ])
                df['date'] = pd.to_datetime(df['date'])
                df = df.sort_values('date').reset_index(drop=True)

                # Calculate score
                score, reasons, signal = self.analyzer.analyze_dataframe(df, code, name)

                if score >= self.min_score:
                    candidates.append({
                        'code': code,
                        'name': name,
                        'score': score,
                        'reasons': reasons,
                        'signal': signal,
                        'price': df['close'].iloc[-1],
                    })

            # Select stocks to enter
            available_slots = max_positions - len(active_positions)
            if available_slots > 0 and candidates:
                if random_select:
                    # Random selection
                    selected = random.sample(candidates, min(available_slots, len(candidates)))
                else:
                    # Score-based selection
                    if self.contrarian_mode:
                        # Contrarian: select LOW scores (oversold stocks)
                        selected = sorted(candidates, key=lambda x: x['score'], reverse=False)[:available_slots]
                    else:
                        # Normal: select HIGH scores (momentum stocks)
                        selected = sorted(candidates, key=lambda x: x['score'], reverse=True)[:available_slots]

                for candidate in selected:
                    code = candidate['code']
                    name = candidate['name']
                    score = candidate['score']
                    signal = candidate['signal']
                    entry_price = candidate['price']

                    # Simulate trade
                    trade = await self.simulate_trade(
                        code=code,
                        name=name,
                        entry_date=current_date,
                        entry_price=entry_price,
                        entry_score=score,
                        entry_signal=signal,
                    )

                    if trade:
                        all_trades.append(trade)
                        active_positions.append((code, current_date))
                        logger.info(f"Trade {len(all_trades)}: {code} entry on {current_date} @ ¥{entry_price:.0f} (score: {score:.1f})")

            # Clean up positions that have exited
            active_positions = [
                (code, entry) for code, entry in active_positions
                if (datetime.strptime(current_date, '%Y-%m-%d') - datetime.strptime(entry, '%Y-%m-%d')).days <= self.holding_days
            ]

        # Calculate metrics
        metrics = self.calculate_metrics(all_trades)

        logger.info("")
        logger.info("=" * 60)
        logger.info("Backtest completed")
        logger.info("=" * 60)
        logger.info(f"Total trades: {metrics['total_trades']}")
        logger.info(f"Winning trades: {metrics['winning_trades']}")
        logger.info(f"Losing trades: {metrics['losing_trades']}")
        logger.info(f"Win rate: {metrics['win_rate']:.2f}%")
        logger.info(f"Total return: {metrics['total_return']:.2f}%")
        logger.info(f"Average return: {metrics['average_return']:.2f}%")
        logger.info(f"Max drawdown: {metrics['max_drawdown']:.2f}%")
        logger.info(f"Sharpe ratio: {metrics['sharpe_ratio']:.2f}")
        logger.info(f"Profit factor: {metrics['profit_factor']:.2f}")
        logger.info("=" * 60)

        return BacktestResult(
            start_date=start_date,
            end_date=end_date,
            total_trades=metrics['total_trades'],
            winning_trades=metrics['winning_trades'],
            losing_trades=metrics['losing_trades'],
            win_rate=metrics['win_rate'],
            total_return=metrics['total_return'],
            average_return=metrics['average_return'],
            max_drawdown=metrics['max_drawdown'],
            sharpe_ratio=metrics['sharpe_ratio'],
            profit_factor=metrics['profit_factor'],
            trades=all_trades,
        )

    def _empty_result(self, start_date: str, end_date: str) -> BacktestResult:
        """Return empty backtest result."""
        return BacktestResult(
            start_date=start_date,
            end_date=end_date,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate=0.0,
            total_return=0.0,
            average_return=0.0,
            max_drawdown=0.0,
            sharpe_ratio=0.0,
            profit_factor=0.0,
        )
