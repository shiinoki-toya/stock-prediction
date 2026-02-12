"""Google News RSS collector for Japanese stock market news.

Collects news via Google News RSS feed for:
- General market news (日本株, 株式市場)
- Sector/theme news (半導体, AI, etc.)
- Individual stock news (for volume spike stocks)
"""
import asyncio
import re
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from urllib.parse import quote
from loguru import logger

try:
    import feedparser
    HAS_FEEDPARSER = True
except ImportError:
    HAS_FEEDPARSER = False

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False


GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}&hl=ja&gl=JP&ceid=JP:ja"

# Default search queries for market overview
DEFAULT_QUERIES = [
    '日本株 市場',
    '低位株 注目',
    '東証 決算',
]


class NewsCollector:
    """Collect news from Google News RSS."""

    def __init__(self):
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._cache_ttl = 1800  # 30 min

    async def fetch_news(
        self,
        query: str,
        max_results: int = 5,
    ) -> List[Dict[str, Any]]:
        """Fetch news from Google News RSS for a query.

        Args:
            query: Search query string
            max_results: Maximum number of results

        Returns:
            List of news dicts with keys: title, link, source, published, query
        """
        if not HAS_FEEDPARSER:
            logger.warning("feedparser not installed")
            return []

        # Check cache
        cache_key = query
        if cache_key in self._cache:
            cached = self._cache[cache_key]
            if (datetime.now() - cached['fetched_at']).total_seconds() < self._cache_ttl:
                return cached['items'][:max_results]

        url = GOOGLE_NEWS_RSS.format(query=quote(query))
        items = []

        try:
            # feedparser can fetch URLs directly, but we use httpx for async
            if HAS_HTTPX:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.get(url)
                    feed = feedparser.parse(resp.text)
            else:
                feed = await asyncio.to_thread(feedparser.parse, url)

            for entry in feed.entries[:max_results]:
                # Extract source from title (Google News format: "Title - Source")
                title = entry.get('title', '')
                source = ''
                if ' - ' in title:
                    parts = title.rsplit(' - ', 1)
                    title = parts[0]
                    source = parts[1] if len(parts) > 1 else ''

                published = entry.get('published', '')

                items.append({
                    'title': title,
                    'link': entry.get('link', ''),
                    'source': source,
                    'published': published,
                    'query': query,
                })

            # Update cache
            self._cache[cache_key] = {
                'items': items,
                'fetched_at': datetime.now(),
            }

            logger.debug(f"Google News: {len(items)} results for '{query}'")

        except Exception as e:
            logger.warning(f"Google News fetch error for '{query}': {e}")

        return items

    async def fetch_market_news(self, max_per_query: int = 3) -> List[Dict[str, Any]]:
        """Fetch general market news using default queries.

        Args:
            max_per_query: Max results per query

        Returns:
            Aggregated list of news items
        """
        all_news = []
        for query in DEFAULT_QUERIES:
            news = await self.fetch_news(query, max_results=max_per_query)
            all_news.extend(news)
            await asyncio.sleep(0.5)  # Rate limiting

        # Deduplicate by title
        seen_titles = set()
        unique = []
        for n in all_news:
            if n['title'] not in seen_titles:
                seen_titles.add(n['title'])
                unique.append(n)

        logger.info(f"Market news collected: {len(unique)} articles")
        return unique

    async def fetch_stock_news(
        self,
        code: str,
        name: str,
        max_results: int = 3,
    ) -> List[Dict[str, Any]]:
        """Fetch news for a specific stock.

        Args:
            code: Stock code (e.g. "4881" or "4881.T")
            name: Company name
            max_results: Max results

        Returns:
            List of news items
        """
        code_short = code.replace('.T', '')
        query = f"{name} {code_short} 株"
        return await self.fetch_news(query, max_results=max_results)

    async def fetch_theme_news(
        self,
        themes: List[str],
        max_per_theme: int = 3,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Fetch news for multiple themes.

        Args:
            themes: List of theme keywords (e.g. ["半導体", "AI", "防衛"])
            max_per_theme: Max results per theme

        Returns:
            Dict of theme -> news list
        """
        result = {}
        for theme in themes:
            query = f"{theme} 株 関連"
            news = await self.fetch_news(query, max_results=max_per_theme)
            result[theme] = news
            await asyncio.sleep(0.5)

        return result

    @staticmethod
    def format_news_summary(news_items: List[Dict[str, Any]], max_items: int = 5) -> str:
        """Format news items into a Discord-friendly summary.

        Args:
            news_items: List of news dicts
            max_items: Max items to include

        Returns:
            Formatted string
        """
        if not news_items:
            return "▪ ニュースなし\n"

        out = ""
        for n in news_items[:max_items]:
            source = f" ({n['source']})" if n.get('source') else ""
            out += f"▪ {n['title'][:60]}{source}\n"
        return out
