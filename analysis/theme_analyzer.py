"""Theme analyzer with keyword-based trends + optional Gemini API.

Provides weekly theme analysis. Works without any API key,
enhanced with Gemini API when available.
"""
import asyncio
import os
from typing import Dict, Any, List, Optional
from loguru import logger


class ThemeAnalyzer:
    """Theme analysis (keyword-based + Gemini API optional)."""

    def __init__(self):
        self.gemini = None
        gemini_key = os.environ.get('GEMINI_API_KEY', '')
        if gemini_key:
            try:
                from analysis.news_analyzer import GeminiAnalyzer
                self.gemini = GeminiAnalyzer(gemini_key)
                logger.info("Theme analysis: Gemini API enabled")
            except Exception:
                pass

    async def weekly_analysis(
        self,
        theme_trends: List[Dict[str, Any]],
        universe_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Weekly theme analysis.

        Args:
            theme_trends: List of dicts with keys:
                theme/name, news_count, trend, top_headline/background
            universe_summary: Optional summary dict

        Returns:
            Dict with keys: themes, policy_calendar, macro_summary
        """
        result = {
            'themes': [],
            'policy_calendar': [],
            'macro_summary': '',
        }

        top_themes = sorted(
            theme_trends,
            key=lambda x: x.get('news_count', 0),
            reverse=True,
        )[:3]

        for t in top_themes:
            theme_entry = {
                'name': t.get('theme', t.get('name', '')),
                'trend': t.get('trend', ''),
                'background': t.get('top_headline', t.get('background', '')),
                'impact_on_lowprice': '',
                'related_codes': t.get('related_codes', []),
                'risk': '',
            }

            # Gemini API deep analysis (top 3 themes only)
            if self.gemini and t.get('top_headline'):
                headlines = [t['top_headline']]
                analysis = await self.gemini.analyze_theme(
                    theme_entry['name'], headlines)
                if analysis:
                    theme_entry['background'] = analysis.get(
                        'background', theme_entry['background'])
                    theme_entry['impact_on_lowprice'] = analysis.get('impact', '')
                    theme_entry['risk'] = analysis.get('risk', '')

            result['themes'].append(theme_entry)

        return result
