"""Technical analysis module using pandas."""
import os

# Limit threading in numerical libraries to prevent thread exhaustion
# Must be set before importing numpy/pandas
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('MKL_NUM_THREADS', '1')

import pandas as pd
import numpy as np
from typing import Dict, Any, List, Optional, Tuple
from loguru import logger

from data.db.repository import StockRepository
from config.settings import settings


class TechnicalAnalyzer:
    """Technical analysis for stock screening."""

    def __init__(self):
        self.repository = StockRepository(settings.DB_PATH)

    @staticmethod
    def calculate_sma(series: pd.Series, period: int) -> pd.Series:
        """Calculate Simple Moving Average."""
        return series.rolling(window=period, min_periods=period).mean()

    @staticmethod
    def calculate_ema(series: pd.Series, period: int) -> pd.Series:
        """Calculate Exponential Moving Average."""
        return series.ewm(span=period, adjust=False, min_periods=period).mean()

    @staticmethod
    def calculate_rsi(series: pd.Series, period: int = 14) -> pd.Series:
        """Calculate Relative Strength Index."""
        delta = series.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period, min_periods=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period, min_periods=period).mean()

        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi

    @staticmethod
    def calculate_macd(
        series: pd.Series,
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9
    ) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """
        Calculate MACD (Moving Average Convergence Divergence).

        Returns:
            (macd_line, signal_line, histogram)
        """
        ema_fast = series.ewm(span=fast_period, adjust=False, min_periods=fast_period).mean()
        ema_slow = series.ewm(span=slow_period, adjust=False, min_periods=slow_period).mean()

        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal_period, adjust=False, min_periods=signal_period).mean()
        histogram = macd_line - signal_line

        return macd_line, signal_line, histogram

    @staticmethod
    def calculate_bollinger_bands(
        series: pd.Series,
        period: int = 20,
        std_dev: float = 2.0
    ) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """
        Calculate Bollinger Bands.

        Returns:
            (upper_band, middle_band, lower_band)
        """
        middle_band = series.rolling(window=period, min_periods=period).mean()
        std = series.rolling(window=period, min_periods=period).std()

        upper_band = middle_band + (std * std_dev)
        lower_band = middle_band - (std * std_dev)

        return upper_band, middle_band, lower_band

    @staticmethod
    def calculate_obv(close: pd.Series, volume: pd.Series) -> pd.Series:
        """Calculate On-Balance Volume."""
        obv = pd.Series(index=close.index, dtype=float)
        obv.iloc[0] = volume.iloc[0]

        for i in range(1, len(close)):
            if close.iloc[i] > close.iloc[i - 1]:
                obv.iloc[i] = obv.iloc[i - 1] + volume.iloc[i]
            elif close.iloc[i] < close.iloc[i - 1]:
                obv.iloc[i] = obv.iloc[i - 1] - volume.iloc[i]
            else:
                obv.iloc[i] = obv.iloc[i - 1]

        return obv

    async def get_price_data(self, code: str, days: int = 100) -> Optional[pd.DataFrame]:
        """Get price data from database."""
        prices = await self.repository.get_daily_prices(code)

        if not prices or len(prices) < 30:
            logger.warning(f"Insufficient data for {code}: {len(prices) if prices else 0} days")
            return None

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

        return df

    def calculate_indicators(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Calculate all technical indicators."""
        close = df['close']
        volume = df['volume']

        indicators = {}

        try:
            # Moving averages
            indicators['sma_5'] = self.calculate_sma(close, 5).iloc[-1]
            indicators['sma_25'] = self.calculate_sma(close, 25).iloc[-1]
            indicators['sma_75'] = self.calculate_sma(close, 75).iloc[-1]
            indicators['ema_12'] = self.calculate_ema(close, 12).iloc[-1]
            indicators['ema_26'] = self.calculate_ema(close, 26).iloc[-1]

            # MACD
            macd_line, signal_line, histogram = self.calculate_macd(close)
            indicators['macd'] = macd_line.iloc[-1]
            indicators['macd_signal'] = signal_line.iloc[-1]
            indicators['macd_histogram'] = histogram.iloc[-1]

            # RSI
            rsi = self.calculate_rsi(close)
            indicators['rsi'] = rsi.iloc[-1]
            indicators['rsi_prev'] = rsi.iloc[-2] if len(rsi) > 1 else rsi.iloc[-1]

            # Bollinger Bands
            bb_upper, bb_middle, bb_lower = self.calculate_bollinger_bands(close)
            indicators['bb_upper'] = bb_upper.iloc[-1]
            indicators['bb_middle'] = bb_middle.iloc[-1]
            indicators['bb_lower'] = bb_lower.iloc[-1]
            indicators['bb_width'] = (bb_upper.iloc[-1] - bb_lower.iloc[-1]) / bb_middle.iloc[-1]

            # Volume analysis
            avg_volume = volume.tail(25).mean()
            indicators['volume'] = volume.iloc[-1]
            indicators['avg_volume'] = avg_volume
            indicators['volume_ratio'] = volume.iloc[-1] / avg_volume if avg_volume > 0 else 0

            # OBV
            obv = self.calculate_obv(close, volume)
            indicators['obv'] = obv.iloc[-1]
            obv_sma = self.calculate_sma(obv, 10)
            indicators['obv_trend'] = 'up' if obv.iloc[-1] > obv_sma.iloc[-1] else 'down'

            # Current price
            indicators['current_price'] = close.iloc[-1]
            indicators['prev_close'] = close.iloc[-2] if len(close) > 1 else close.iloc[-1]

            # Store series for signal detection
            indicators['_sma_5_series'] = self.calculate_sma(close, 5)
            indicators['_sma_25_series'] = self.calculate_sma(close, 25)
            indicators['_macd_series'] = macd_line
            indicators['_signal_series'] = signal_line

        except Exception as e:
            logger.error(f"Error calculating indicators: {e}")
            return {}

        return indicators

    def detect_signals(self, indicators: Dict[str, Any]) -> Tuple[float, List[str], str]:
        """
        Detect buy/sell signals and calculate score.

        Returns:
            (score, reasons, signal_text)
        """
        # Phase 1.4 Improvement: Start with base score of 0 (removed base score)
        score = 0
        reasons = []

        try:
            # Buy signals (positive score) - INCREASED POINTS & RELAXED CONDITIONS

            # 1. Golden Cross (SMA5 crosses above SMA25): 25 points
            sma_5_series = indicators.get('_sma_5_series')
            sma_25_series = indicators.get('_sma_25_series')
            if sma_5_series is not None and sma_25_series is not None and len(sma_5_series) > 1:
                # Exact crossover
                if (sma_5_series.iloc[-2] <= sma_25_series.iloc[-2] and
                    sma_5_series.iloc[-1] > sma_25_series.iloc[-1]):
                    score += 25
                    reasons.append("ゴールデンクロス")
                # Near crossover (within 2% and trending up)
                elif (sma_5_series.iloc[-1] > sma_25_series.iloc[-1] and
                      sma_5_series.iloc[-1] <= sma_25_series.iloc[-1] * 1.02 and
                      sma_5_series.iloc[-1] > sma_5_series.iloc[-2]):
                    score += 15
                    reasons.append("ゴールデンクロス接近")

            # 1b. SMA5 above SMA25 (position signal): 8 points
            if sma_5_series is not None and sma_25_series is not None:
                if sma_5_series.iloc[-1] > sma_25_series.iloc[-1] * 1.02:  # At least 2% above
                    score += 8
                    reasons.append("短期上昇基調")

            # 2. MACD Cross (MACD crosses above Signal): 20 points
            macd_series = indicators.get('_macd_series')
            signal_series = indicators.get('_signal_series')
            if macd_series is not None and signal_series is not None and len(macd_series) > 1:
                # Exact crossover
                if (macd_series.iloc[-2] <= signal_series.iloc[-2] and
                    macd_series.iloc[-1] > signal_series.iloc[-1]):
                    score += 20
                    reasons.append("MACDクロス")
                # Near crossover (within 10% and trending up)
                elif (macd_series.iloc[-1] > signal_series.iloc[-1] and
                      abs(macd_series.iloc[-1] - signal_series.iloc[-1]) <= abs(signal_series.iloc[-1]) * 0.1 and
                      macd_series.iloc[-1] > macd_series.iloc[-2]):
                    score += 12
                    reasons.append("MACDクロス接近")

            # 2b. MACD above Signal (position signal): 6 points
            if macd_series is not None and signal_series is not None:
                if macd_series.iloc[-1] > signal_series.iloc[-1] * 1.1:  # At least 10% above
                    score += 6
                    reasons.append("MACD強気維持")

            # 3. RSI recovery from oversold: 20 points (relaxed threshold)
            rsi = indicators.get('rsi')
            rsi_prev = indicators.get('rsi_prev')
            if rsi is not None and rsi_prev is not None:
                # Strong recovery from deep oversold
                if rsi_prev < 35 and rsi >= 35:
                    score += 20
                    reasons.append("RSI反転（売られ過ぎから回復）")
                # Moderate recovery
                elif rsi_prev < 40 and rsi >= 40 and rsi > rsi_prev:
                    score += 12
                    reasons.append("RSI回復")

            # 3b. RSI in healthy range: 5 points
            if rsi is not None:
                if 45 <= rsi <= 60:
                    score += 5
                    reasons.append("RSI健全圏")

            # 4. Bollinger Squeeze breakout: 12 points (relaxed)
            bb_width = indicators.get('bb_width', 0)
            current_price = indicators.get('current_price')
            bb_upper = indicators.get('bb_upper')
            bb_lower = indicators.get('bb_lower')
            bb_middle = indicators.get('bb_middle')
            # Relaxed squeeze threshold from 0.05 to 0.08
            if bb_width < 0.08 and current_price and bb_upper:
                # Relaxed upper band proximity from 0.98 to 0.95
                if current_price > bb_upper * 0.95:
                    score += 12
                    reasons.append("ボリンジャースクイーズ後ブレイク")

            # 4b. Price above Bollinger middle: 5 points
            if current_price and bb_middle and current_price > bb_middle:
                score += 5
                reasons.append("ボリバン中央上抜け")

            # 5. Volume surge: 30/20/15 points (relaxed thresholds)
            volume_ratio = indicators.get('volume_ratio', 0)
            # Relaxed from 3.0/2.5/2.0 to 2.5/2.0/1.5
            if volume_ratio >= 2.5:
                score += 30
                reasons.append(f"出来高急増（{volume_ratio:.1f}倍）")
            elif volume_ratio >= 2.0:
                score += 20
                reasons.append(f"出来高上昇（{volume_ratio:.1f}倍）")
            elif volume_ratio >= 1.5:
                score += 15
                reasons.append(f"出来高増加（{volume_ratio:.1f}倍）")

            # 6. OBV uptrend: 15 points
            obv_trend = indicators.get('obv_trend')
            if obv_trend == 'up':
                score += 15
                reasons.append("OBV上昇トレンド")

            # 7. Price above SMA25: 8 points (with momentum check)
            current_price = indicators.get('current_price')
            prev_close = indicators.get('prev_close')
            sma_25 = indicators.get('sma_25')
            if current_price and sma_25 and current_price > sma_25:
                # Only count if also rising
                if prev_close and current_price > prev_close:
                    score += 8
                    reasons.append("SMA25上抜け（上昇中）")
                else:
                    score += 4
                    reasons.append("SMA25上位")

            # Sell signals (negative score) - REDUCED PENALTIES & STRICTER CONDITIONS

            # 1. Death Cross (SMA5 crosses below SMA25): -10 points
            if sma_5_series is not None and sma_25_series is not None and len(sma_5_series) > 1:
                if (sma_5_series.iloc[-2] >= sma_25_series.iloc[-2] and
                    sma_5_series.iloc[-1] < sma_25_series.iloc[-1]):
                    score -= 10
                    reasons.append("デッドクロス")

            # 2. MACD bearish cross: -8 points
            if macd_series is not None and signal_series is not None and len(macd_series) > 1:
                if (macd_series.iloc[-2] >= signal_series.iloc[-2] and
                    macd_series.iloc[-1] < signal_series.iloc[-1]):
                    score -= 8
                    reasons.append("MACDデッドクロス")

            # 3. RSI overbought (>70): -10 points
            if rsi is not None and rsi > 70:
                score -= 10
                reasons.append("RSI買われ過ぎ")

            # 4. Price below SMA25: -3 points (only if also falling)
            if current_price and sma_25 and current_price < sma_25:
                # Stricter: only count if also falling
                if prev_close and current_price < prev_close:
                    score -= 3
                    reasons.append("SMA25下抜け（下落中）")
                else:
                    score -= 1
                    reasons.append("SMA25下位")

            # Normalize score to 0-100 range
            # Phase 1.4 Improvement: Relaxed signal conditions
            # New raw score range (no base score):
            # Min: -31 (all negatives: -10 -8 -10 -3)
            # Max: +132 (all positives: 25+20+17+17+30+15+8)
            #   Golden Cross group: max 25
            #   MACD group: max 20
            #   RSI group: max 17 (moderate 12 + healthy 5)
            #   Bollinger group: max 17 (breakout 12 + middle 5)
            #   Volume: 30, OBV: 15, SMA25: 8
            # Total range: -31 to +132 = 163 points
            # Mapping to 0-100: (score + 31) / 1.63
            normalized_score = max(0, min(100, (score + 31) / 1.63))

            # Determine signal text
            if normalized_score >= 75:
                signal_text = "🟢 強い買いシグナル"
            elif normalized_score >= 60:
                signal_text = "🔵 買い検討"
            elif normalized_score <= 25:
                signal_text = "🔴 売りシグナル"
            elif normalized_score <= 40:
                signal_text = "🟡 注意"
            else:
                signal_text = "⚪ 中立"

        except Exception as e:
            logger.error(f"Error detecting signals: {e}")
            return 50.0, [], "⚪ 中立"

        return normalized_score, reasons, signal_text

    def analyze_dataframe(self, df: pd.DataFrame, code: str = '', name: str = '') -> Tuple[float, List[str], str]:
        """
        Analyze a DataFrame directly without DB/API access.
        For backtesting use.

        Args:
            df: OHLCV DataFrame (columns: date, open, high, low, close, volume)
            code: Stock code (optional, for logging)
            name: Stock name (optional)

        Returns:
            (score, reasons, signal_text)
        """
        try:
            if df is None or len(df) < 30:
                return 50.0, [], "⚪ 中立"

            # Calculate indicators
            indicators = self.calculate_indicators(df)
            if not indicators:
                return 50.0, [], "⚪ 中立"

            # Detect signals
            score, reasons, signal_text = self.detect_signals(indicators)
            return score, reasons, signal_text

        except Exception as e:
            logger.error(f"Error analyzing dataframe for {code}: {e}")
            return 50.0, [], "⚪ 中立"

    async def analyze(self, code: str) -> Optional[Dict[str, Any]]:
        """
        Perform full technical analysis for a stock.

        Returns:
            Analysis result with score, signals, and indicators
        """
        try:
            # Get price data
            df = await self.get_price_data(code)
            if df is None or len(df) < 30:
                return None

            # Calculate indicators
            indicators = self.calculate_indicators(df)
            if not indicators:
                return None

            # Detect signals
            score, reasons, signal_text = self.detect_signals(indicators)

            # Get stock info
            stock = await self.repository.get_stock(code)

            # Clean up internal series from indicators
            clean_indicators = {
                k: v for k, v in indicators.items()
                if not k.startswith('_')
            }

            result = {
                'code': code,
                'name': stock.name if stock else code,
                'score': round(score, 2),
                'signal': signal_text,
                'reasons': reasons,
                'indicators': clean_indicators,
                'current_price': indicators.get('current_price'),
                'price': indicators.get('current_price'),  # Alias for CSV export
                'volume': indicators.get('volume'),
            }

            logger.debug(f"Analysis for {code}: Score={score:.2f}, Signal={signal_text}")
            return result

        except Exception as e:
            logger.error(f"Error analyzing {code}: {e}")
            return None
