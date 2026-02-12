"""Fundamental data filter for stock screening.

Applies multi-stage filtering based on financial health, valuation,
growth, and low-price stock specific criteria.
"""
from typing import List, Dict, Any, Optional, Tuple
from loguru import logger


class FundamentalFilter:
    """Multi-stage fundamental filter.

    Stages:
        1. Safety filter: Financial health (D/E ratio, FCF)
        2. Value filter: Valuation (PER, PBR)
        3. Growth filter: Growth & profitability (revenue growth, margins)
        4. Low-price specific: Market cap minimum
    """

    # Default thresholds (can be overridden via constructor)
    DEFAULT_THRESHOLDS = {
        # Safety
        'max_debt_to_equity': 400.0,
        'min_free_cashflow': 0,
        # Value
        'max_per': 30.0,
        'max_pbr': 3.0,
        # Growth
        'min_revenue_growth': -0.20,
        'min_profit_margin': -0.50,
        # Low-price specific
        'min_market_cap': 1_000_000_000,  # 10億円
    }

    def __init__(self, thresholds: Optional[Dict[str, float]] = None):
        self.thresholds = {**self.DEFAULT_THRESHOLDS}
        if thresholds:
            self.thresholds.update(thresholds)

    def apply(self, fundamentals: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Apply all filter stages sequentially.

        Args:
            fundamentals: List of fundamental data dicts (from DB).

        Returns:
            Tuple of (filtered list, stats dict with pass counts per stage).
        """
        total = len(fundamentals)
        stats = {'total': total}

        # Stage 1: Safety
        passed = self._safety_filter(fundamentals)
        stats['after_safety'] = len(passed)
        stats['safety_pass_rate'] = len(passed) / total * 100 if total else 0

        # Stage 2: Value
        passed = self._value_filter(passed)
        stats['after_value'] = len(passed)
        stats['value_pass_rate'] = len(passed) / total * 100 if total else 0

        # Stage 3: Growth
        passed = self._growth_filter(passed)
        stats['after_growth'] = len(passed)
        stats['growth_pass_rate'] = len(passed) / total * 100 if total else 0

        # Stage 4: Low-price specific
        passed = self._lowprice_specific_filter(passed)
        stats['after_lowprice'] = len(passed)
        stats['lowprice_pass_rate'] = len(passed) / total * 100 if total else 0

        stats['final'] = len(passed)
        stats['final_pass_rate'] = len(passed) / total * 100 if total else 0

        logger.info(f"フィルタ結果: {total} → {len(passed)} 銘柄 "
                    f"(安全性:{stats['after_safety']}, バリュー:{stats['after_value']}, "
                    f"成長:{stats['after_growth']}, 低位株:{stats['after_lowprice']})")

        return passed, stats

    def _safety_filter(self, data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Stage 1: Financial safety filter.

        - debt_to_equity <= 400 (skip if None - no data means we allow it)
        - free_cashflow > 0 (skip if None)
        """
        max_de = self.thresholds['max_debt_to_equity']
        min_fcf = self.thresholds['min_free_cashflow']
        result = []

        for d in data:
            de = d.get('debt_to_equity')
            fcf = d.get('free_cashflow')

            # If D/E is available and too high, reject
            if de is not None and de > max_de:
                continue

            # If FCF is available and negative, reject
            if fcf is not None and fcf < min_fcf:
                continue

            result.append(d)

        return result

    def _value_filter(self, data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Stage 2: Valuation filter.

        - trailing_pe <= 30 (skip negative PER, skip if None)
        - price_to_book <= 3.0 (skip if None)
        """
        max_per = self.thresholds['max_per']
        max_pbr = self.thresholds['max_pbr']
        result = []

        for d in data:
            pe = d.get('trailing_pe')
            pbr = d.get('price_to_book')

            # If PER is available, positive, and too high, reject
            if pe is not None and pe > 0 and pe > max_per:
                continue

            # If PBR is available and too high, reject
            if pbr is not None and pbr > max_pbr:
                continue

            result.append(d)

        return result

    def _growth_filter(self, data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Stage 3: Growth & profitability filter.

        - revenue_growth > -20% (skip if None)
        - profit_margin > -50% (skip if None)
        """
        min_rg = self.thresholds['min_revenue_growth']
        min_pm = self.thresholds['min_profit_margin']
        result = []

        for d in data:
            rg = d.get('revenue_growth')
            pm = d.get('profit_margin')

            # If revenue growth is available and too negative, reject
            if rg is not None and rg < min_rg:
                continue

            # If profit margin is available and too negative, reject
            if pm is not None and pm < min_pm:
                continue

            result.append(d)

        return result

    def _lowprice_specific_filter(self, data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Stage 4: Low-price stock specific filter.

        - market_cap > 10億円 (reject penny stocks with no market cap data)
        """
        min_mc = self.thresholds['min_market_cap']
        result = []

        for d in data:
            mc = d.get('market_cap')

            # Reject if no market cap data or too small
            if mc is None or mc < min_mc:
                continue

            result.append(d)

        return result

    @staticmethod
    def score_fundamental(data: Dict[str, Any]) -> float:
        """Calculate a fundamental score (0-100) for a single stock.

        Scoring components (total max = 100):
            - PER score (0-20): Lower PER = better value
            - PBR score (0-20): Lower PBR = better value
            - Dividend yield score (0-15): Higher = better
            - ROE score (0-20): Higher = more profitable
            - D/E score (0-15): Lower = safer
            - Revenue growth bonus (0-10): Positive growth = bonus
        """
        score = 0.0

        # PER score (0-20): 5以下=20, 10以下=16, 15以下=12, 20以下=8, 30以下=4
        pe = data.get('trailing_pe')
        if pe is not None and pe > 0:
            if pe <= 5:
                score += 20
            elif pe <= 10:
                score += 16
            elif pe <= 15:
                score += 12
            elif pe <= 20:
                score += 8
            elif pe <= 30:
                score += 4
            # else: 0

        # PBR score (0-20): 0.5以下=20, 1.0以下=16, 1.5以下=12, 2.0以下=8, 3.0以下=4
        pbr = data.get('price_to_book')
        if pbr is not None and pbr > 0:
            if pbr <= 0.5:
                score += 20
            elif pbr <= 1.0:
                score += 16
            elif pbr <= 1.5:
                score += 12
            elif pbr <= 2.0:
                score += 8
            elif pbr <= 3.0:
                score += 4

        # Dividend yield score (0-15): 4%+=15, 3%+=12, 2%+=9, 1%+=6, 0.5%+=3
        dy = data.get('dividend_yield')
        if dy is not None and dy > 0:
            if dy >= 0.04:
                score += 15
            elif dy >= 0.03:
                score += 12
            elif dy >= 0.02:
                score += 9
            elif dy >= 0.01:
                score += 6
            elif dy >= 0.005:
                score += 3

        # ROE score (0-20): 15%+=20, 10%+=16, 8%+=12, 5%+=8, 2%+=4
        roe = data.get('roe')
        if roe is not None:
            if roe >= 0.15:
                score += 20
            elif roe >= 0.10:
                score += 16
            elif roe >= 0.08:
                score += 12
            elif roe >= 0.05:
                score += 8
            elif roe >= 0.02:
                score += 4

        # D/E score (0-15): 0-50=15, 50-100=12, 100-200=8, 200-300=4, 300-400=2
        de = data.get('debt_to_equity')
        if de is not None:
            if de <= 50:
                score += 15
            elif de <= 100:
                score += 12
            elif de <= 200:
                score += 8
            elif de <= 300:
                score += 4
            elif de <= 400:
                score += 2

        # Revenue growth bonus (0-10): 20%+=10, 10%+=7, 5%+=4, 0%+=2
        rg = data.get('revenue_growth')
        if rg is not None:
            if rg >= 0.20:
                score += 10
            elif rg >= 0.10:
                score += 7
            elif rg >= 0.05:
                score += 4
            elif rg >= 0.0:
                score += 2

        return score
