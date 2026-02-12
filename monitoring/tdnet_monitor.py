"""TDnet (Timely Disclosure Network) monitor.

Fetches and parses recent disclosures from the TDnet RSS/HTML feed.
Filters for stocks in the screener universe (<1000 yen).
"""
import asyncio
import re
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Set
from loguru import logger

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


TDNET_LIST_URL = "https://www.release.tdnet.info/inbs/I_list_001_{date}.html"

# Disclosure categories that may impact stock price
IMPORTANT_CATEGORIES = {
    '決算': '📊',
    '業績予想': '📈',
    '配当': '💰',
    '自己株式': '🔄',
    '株式分割': '📐',
    'MBO': '🏢',
    'TOB': '🏢',
    '合併': '🤝',
    '提携': '🤝',
    '新株予約権': '📜',
    '第三者割当': '📜',
    '上場廃止': '⚠️',
    '債務超過': '⚠️',
    '特別損失': '⚠️',
    '不適正意見': '⚠️',
    '民事再生': '⚠️',
}


class TDnetMonitor:
    """Monitor TDnet for timely disclosures relevant to low-price stocks."""

    def __init__(self, watched_codes: Optional[Set[str]] = None):
        """Initialize.

        Args:
            watched_codes: Set of stock codes (e.g. {"4881", "7203"}) to filter.
                          If None, returns all disclosures.
        """
        self.watched_codes = watched_codes or set()
        self._seen_ids: Set[str] = set()

    async def fetch_disclosures(self, date: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch disclosures from TDnet for a given date.

        Args:
            date: Date string in YYYYMMDD format. Defaults to today.

        Returns:
            List of disclosure dicts with keys:
                time, code, company, title, url, category_emoji
        """
        if not HAS_HTTPX or not HAS_BS4:
            logger.warning("httpx or bs4 not installed, skipping TDnet fetch")
            return []

        if date is None:
            date = datetime.now().strftime('%Y%m%d')

        url = TDNET_LIST_URL.format(date=date)
        disclosures = []

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(url)
                if resp.status_code != 200:
                    logger.warning(f"TDnet returned status {resp.status_code} for {date}")
                    return []

                soup = BeautifulSoup(resp.text, 'lxml')

                # TDnet table rows
                rows = soup.select('tr')
                for row in rows:
                    cells = row.select('td')
                    if len(cells) < 4:
                        continue

                    try:
                        time_text = cells[0].get_text(strip=True)
                        code_text = cells[1].get_text(strip=True)
                        company = cells[2].get_text(strip=True)

                        # Title with link
                        link_tag = cells[3].find('a')
                        if not link_tag:
                            continue
                        title = link_tag.get_text(strip=True)
                        href = link_tag.get('href', '')
                        if href and not href.startswith('http'):
                            href = f"https://www.release.tdnet.info/inbs/{href}"

                        # Extract 4-digit code
                        code_match = re.match(r'(\d{4})', code_text)
                        if not code_match:
                            continue
                        code = code_match.group(1)

                        # Generate unique ID
                        disc_id = f"{date}_{code}_{time_text}_{hash(title) % 10000}"

                        # Category detection
                        category_emoji = ''
                        for keyword, emoji in IMPORTANT_CATEGORIES.items():
                            if keyword in title:
                                category_emoji = emoji
                                break

                        disclosures.append({
                            'id': disc_id,
                            'time': time_text,
                            'code': code,
                            'company': company,
                            'title': title,
                            'url': href,
                            'category_emoji': category_emoji,
                            'date': date,
                        })

                    except Exception as e:
                        logger.debug(f"Error parsing TDnet row: {e}")
                        continue

            logger.info(f"TDnet: fetched {len(disclosures)} disclosures for {date}")

        except Exception as e:
            logger.error(f"TDnet fetch error: {e}")

        return disclosures

    def filter_for_universe(self, disclosures: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filter disclosures to only include watched stocks.

        Args:
            disclosures: List of disclosure dicts from fetch_disclosures

        Returns:
            Filtered list of disclosures
        """
        if not self.watched_codes:
            return disclosures

        return [d for d in disclosures if d['code'] in self.watched_codes]

    def get_new_disclosures(self, disclosures: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filter out previously seen disclosures.

        Args:
            disclosures: List of disclosure dicts

        Returns:
            Only new (unseen) disclosures
        """
        new = []
        for d in disclosures:
            if d['id'] not in self._seen_ids:
                self._seen_ids.add(d['id'])
                new.append(d)
        return new

    async def check_new(self, date: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch, filter, and return only new disclosures.

        Convenience method combining fetch + filter + dedup.

        Args:
            date: Date in YYYYMMDD format, defaults to today.

        Returns:
            List of new disclosures for watched stocks.
        """
        all_disc = await self.fetch_disclosures(date)
        filtered = self.filter_for_universe(all_disc)
        new = self.get_new_disclosures(filtered)

        if new:
            logger.info(f"TDnet: {len(new)} new disclosures for watched stocks")

        return new
