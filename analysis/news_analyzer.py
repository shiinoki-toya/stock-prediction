"""News analyzer with keyword-based sentiment + optional Gemini API.

Two-layer architecture:
- Layer 1: Keyword matching (always available, no API needed)
- Layer 2: Gemini API analysis (optional, for high-volume stocks)
"""
import asyncio
import json
import os
import re
from typing import Dict, Any, List, Optional
from loguru import logger


class KeywordAnalyzer:
    """Keyword-based news sentiment analysis (no API required)."""

    POSITIVE_KEYWORDS = [
        '上方修正', '増配', '復配', '自己株式取得', '自社株買い',
        '株式分割', '業務提携', '資本提携', '新製品', '特別利益',
        '黒字転換', '黒字化', '過去最高', '好調', '増収増益',
        '急伸', '急騰', 'ストップ高', '大幅高', '買い先行',
        '上昇', '上場来高値', '年初来高値', '受注', '採用',
        '承認', '治験開始', '特許', '補助金', '助成金',
    ]

    NEGATIVE_KEYWORDS = [
        '下方修正', '減配', '無配', '債務超過', '特別損失',
        '上場廃止', '監理銘柄', '赤字転換', '赤字拡大', '減損',
        '民事再生', '急落', 'ストップ安', '大幅安',
        '売り先行', '行政処分', '不正', '粉飾', '訴訟',
        '破産', '倒産', 'リストラ', '減収減益', '業績悪化',
    ]

    def analyze(self, title: str, source: str = '') -> Dict[str, Any]:
        """Analyze sentiment from news title using keyword matching."""
        text = title + ' ' + source
        found_pos = [k for k in self.POSITIVE_KEYWORDS if k in text]
        found_neg = [k for k in self.NEGATIVE_KEYWORDS if k in text]

        if found_pos and not found_neg:
            sentiment = 'positive'
            confidence = 'high' if len(found_pos) >= 2 else 'medium'
            summary = f"好材料（{', '.join(found_pos[:3])}）"
        elif found_neg and not found_pos:
            sentiment = 'negative'
            confidence = 'high' if len(found_neg) >= 2 else 'medium'
            summary = f"悪材料（{', '.join(found_neg[:3])}）"
        elif found_pos and found_neg:
            sentiment = 'neutral'
            confidence = 'low'
            summary = f"好悪混在（{', '.join(found_pos[:2])} vs {', '.join(found_neg[:2])}）"
        else:
            sentiment = 'neutral'
            confidence = 'low'
            summary = "判定不能（キーワードなし）"

        return {
            'sentiment': sentiment,
            'confidence': confidence,
            'keywords': found_pos + found_neg,
            'summary': summary,
        }


class GeminiAnalyzer:
    """Gemini API-based news analysis (optional enhancement)."""

    def __init__(self, api_key: str):
        from google import genai
        self._client = genai.Client(api_key=api_key)
        self.model_name = 'gemini-2.5-flash-preview-05-20'
        self.daily_count = 0
        self.daily_limit = 15

    async def analyze(
        self,
        code: str,
        name: str,
        price: float,
        volume_ratio: float,
        news_titles: List[str],
    ) -> Optional[Dict[str, Any]]:
        """Analyze stock news using Gemini API."""
        if self.daily_count >= self.daily_limit:
            logger.info("Gemini API daily limit reached, falling back to keyword")
            return None

        titles_text = '\n'.join(f"- {t}" for t in news_titles[:5])
        prompt = (
            f"以下は日本の低位株 {code} {name}（株価{price:.0f}円、"
            f"出来高が通常の{volume_ratio:.1f}倍に急増）に関連する最新ニュースです。\n\n"
            f"{titles_text}\n\n"
            f"以下のJSON形式のみで回答してください（前置き不要）:\n"
            f'{{"sentiment":"positive/negative/neutral",'
            f'"summary":"出来高急増の原因を1文で"}}'
        )

        try:
            response = await asyncio.to_thread(
                self._client.models.generate_content,
                model=self.model_name,
                contents=prompt,
            )
            self.daily_count += 1

            text = response.text
            json_match = re.search(r'\{.*\}', text, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            return {'sentiment': 'neutral', 'summary': text[:80]}
        except Exception as e:
            logger.warning(f"Gemini API error ({code}): {e}")
            return None

    async def analyze_theme(
        self,
        theme_name: str,
        news_titles: List[str],
    ) -> Optional[Dict[str, Any]]:
        """Analyze theme using Gemini API."""
        if self.daily_count >= self.daily_limit:
            return None

        titles_text = '\n'.join(f"- {t}" for t in news_titles[:5])
        prompt = (
            f"以下は日本株市場の「{theme_name}」テーマに関する最新ニュースです。\n\n"
            f"{titles_text}\n\n"
            f"低位株（50-1000円）への影響を分析してください。\n"
            f"JSON形式のみで回答:\n"
            f'{{"background":"背景1-2文","impact":"低位株への影響1文","risk":"リスク1文"}}'
        )

        try:
            response = await asyncio.to_thread(
                self._client.models.generate_content,
                model=self.model_name,
                contents=prompt,
            )
            self.daily_count += 1
            text = response.text
            json_match = re.search(r'\{.*\}', text, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            return None
        except Exception as e:
            logger.warning(f"Gemini theme error ({theme_name}): {e}")
            return None


class NewsAnalyzer:
    """Unified news analyzer: keyword (always) + Gemini API (optional).

    Interface-compatible with Phase 3 NewsAnalyzer for screener.py integration.
    """

    def __init__(self):
        self.keyword = KeywordAnalyzer()
        self.gemini: Optional[GeminiAnalyzer] = None

        gemini_key = os.environ.get('GEMINI_API_KEY', '')
        if gemini_key:
            try:
                self.gemini = GeminiAnalyzer(gemini_key)
                logger.info("Gemini API enabled (daily limit: 15 requests)")
            except Exception as e:
                logger.warning(f"Gemini API init failed: {e}. Keyword-only mode.")

    @property
    def available(self) -> bool:
        """Always available (keyword analysis works without API)."""
        return True

    async def analyze_stock(
        self,
        code: str,
        name: str,
        price: float,
        volume_ratio: float,
        news_list: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Analyze a stock with news data.

        Args:
            code: Stock code
            name: Company name
            price: Current price
            volume_ratio: Volume ratio vs average
            news_list: News items from NewsCollector [{'title','source','link'}, ...]

        Returns:
            Dict with: code, name, sentiment, summary, source, news_titles
        """
        news_titles = [n.get('title', '') for n in news_list] if news_list else []

        # Layer 1: Keyword analysis on all news titles
        best_keyword = {'sentiment': 'neutral', 'confidence': 'low',
                        'summary': 'ニュースなし', 'keywords': []}
        if news_titles:
            for title in news_titles:
                kr = self.keyword.analyze(title)
                if kr['confidence'] == 'high':
                    best_keyword = kr
                    break
                if kr['sentiment'] != 'neutral' and best_keyword['sentiment'] == 'neutral':
                    best_keyword = kr

        # Layer 2: Gemini API for high-volume stocks
        gemini_result = None
        if self.gemini and volume_ratio >= 5.0 and news_titles:
            gemini_result = await self.gemini.analyze(
                code, name, price, volume_ratio, news_titles)

        if gemini_result:
            return {
                'code': code,
                'name': name,
                'sentiment': gemini_result.get('sentiment', best_keyword['sentiment']),
                'summary': gemini_result.get('summary', best_keyword['summary']),
                'source': 'gemini',
                'news_titles': news_titles[:3],
            }
        else:
            return {
                'code': code,
                'name': name,
                'sentiment': best_keyword['sentiment'],
                'summary': best_keyword['summary'],
                'source': 'keyword',
                'news_titles': news_titles[:3],
            }

    async def analyze_batch(
        self,
        stocks: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Analyze multiple stocks. Interface-compatible with Phase 3.

        Args:
            stocks: List of dicts with keys: code_full/code, name, price, vol_ratio

        Returns:
            List of analysis results with: code, name, sentiment, summary
        """
        from monitoring.news_collector import NewsCollector
        collector = NewsCollector()

        results = []
        for s in stocks[:10]:
            code = s.get('code_full', s.get('code', ''))
            name = s.get('name', '')
            price = s.get('price', 0)
            vol_ratio = s.get('vol_ratio', 1.0)

            # Fetch news for this stock
            news = await collector.fetch_stock_news(code, name, max_results=3)

            # Analyze
            result = await self.analyze_stock(code, name, price, vol_ratio, news)
            results.append(result)
            await asyncio.sleep(0.3)

        return results
