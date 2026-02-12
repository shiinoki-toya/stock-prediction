"""Theme trend analysis.

Combines theme mapping with Google News to identify trending themes
and their impact on low-price stocks.
"""
import asyncio
from typing import Dict, List, Any, Optional
from datetime import datetime
from loguru import logger

from data.theme_mapping import ThemeMapper
from monitoring.news_collector import NewsCollector


class ThemeTrendAnalyzer:
    """Analyze theme trends using news and stock data."""

    def __init__(self, theme_mapper: Optional[ThemeMapper] = None):
        self.mapper = theme_mapper or ThemeMapper()
        self.collector = NewsCollector()

    async def analyze_trends(self) -> Dict[str, Any]:
        """Analyze current theme trends.

        Returns:
            Dict with keys:
                themes: List of trending theme dicts
                macro_summary: Brief market summary string
                policy_calendar: List of upcoming policy events (empty for now)
                generated_at: timestamp
        """
        result = {
            'themes': [],
            'macro_summary': '',
            'policy_calendar': [],
            'generated_at': datetime.now().isoformat(),
        }

        try:
            # Fetch market news for macro summary
            market_news = await self.collector.fetch_market_news(max_per_query=2)
            if market_news:
                titles = [n['title'][:40] for n in market_news[:3]]
                result['macro_summary'] = ' / '.join(titles)

            # Fetch theme-specific news
            theme_names = self.mapper.get_all_themes()
            theme_news = await self.collector.fetch_theme_news(
                theme_names, max_per_theme=2
            )

            # Score themes by news volume and recency
            for theme_name in theme_names:
                news = theme_news.get(theme_name, [])
                stock_count = len(self.mapper.get_stocks_for_theme(theme_name))
                emoji = self.mapper.get_theme_emoji(theme_name)

                # Simple trend indicator based on news count
                if len(news) >= 2:
                    trend = '🔥'
                elif len(news) >= 1:
                    trend = '📈'
                else:
                    trend = '—'

                theme_entry = {
                    'name': theme_name,
                    'emoji': emoji,
                    'trend': trend,
                    'news_count': len(news),
                    'stock_count': stock_count,
                    'related_codes': list(self.mapper.get_stocks_for_theme(theme_name))[:4],
                    'background': news[0]['title'][:60] if news else '',
                    'news': news,
                }
                result['themes'].append(theme_entry)

            # Sort by news count (most trending first)
            result['themes'].sort(key=lambda x: x['news_count'], reverse=True)

            logger.info(f"Theme analysis complete: {len(result['themes'])} themes analyzed")

        except Exception as e:
            logger.error(f"Theme trend analysis error: {e}")

        return result

    def format_theme_trends(self, data: Dict[str, Any]) -> str:
        """Format theme trends for Discord.

        Args:
            data: Result from analyze_trends()

        Returns:
            Formatted string
        """
        out = ""

        if data.get('themes'):
            active_themes = [t for t in data['themes'] if t['news_count'] > 0]
            if active_themes:
                for t in active_themes[:4]:
                    out += f"{t['trend']} **{t['emoji']} {t['name']}** "
                    out += f"(関連{t['stock_count']}銘柄)\n"
                    if t.get('background'):
                        out += f"   → {t['background']}\n"
                    if t.get('related_codes'):
                        codes_short = [c.replace('.T', '') for c in t['related_codes']]
                        out += f"   → 関連低位株: {', '.join(codes_short)}\n"
            else:
                out += "▪ 特に目立つテーマなし\n"

        if data.get('macro_summary'):
            out += f"\n📌 マクロ: {data['macro_summary'][:100]}\n"

        return out
