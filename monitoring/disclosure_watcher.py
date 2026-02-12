"""Disclosure watcher - periodic TDnet monitoring job.

Runs as an APScheduler job to check for new disclosures
and send alerts to Discord.
"""
import asyncio
from datetime import datetime
from typing import Optional, Set, List, Dict, Any
from loguru import logger

from monitoring.tdnet_monitor import TDnetMonitor

# Keyword-based sentiment classification for disclosures
_POSITIVE_KEYWORDS = [
    '上方修正', '増配', '自己株式取得', '株式分割', '提携', '業務提携',
    '資本提携', '新製品', '新サービス', '受注', '特別利益',
    '復配', '記念配当', '増額',
]
_NEGATIVE_KEYWORDS = [
    '下方修正', '減配', '無配', '特別損失', '債務超過', '上場廃止',
    '不適正意見', '民事再生', '破産', '減額', '減損',
    '行政処分', '課徴金', '訴訟',
]


def _classify_disclosure(disclosure):
    """Classify a disclosure's sentiment by title keywords.

    Returns:
        dict with keys: sentiment (True/False/None), category, keywords
    """
    title = disclosure.get('title', '')
    found_pos = [kw for kw in _POSITIVE_KEYWORDS if kw in title]
    found_neg = [kw for kw in _NEGATIVE_KEYWORDS if kw in title]

    if found_pos and not found_neg:
        sentiment = True
    elif found_neg and not found_pos:
        sentiment = False
    else:
        sentiment = None

    # Detect category
    category = 'その他'
    for kw in ('決算', '業績予想', '配当', '自己株式', '株式分割',
               'MBO', 'TOB', '合併', '提携'):
        if kw in title:
            category = kw
            break

    return {
        'sentiment': sentiment,
        'category': category,
        'keywords': found_pos + found_neg,
    }


class DisclosureWatcher:
    """Watches TDnet for new disclosures and sends Discord alerts."""

    def __init__(self, bot, watched_codes: Optional[Set[str]] = None):
        """Initialize.

        Args:
            bot: Discord bot instance (must have send_message method)
            watched_codes: Set of 4-digit stock codes to watch
        """
        self.bot = bot
        self.monitor = TDnetMonitor(watched_codes)

    def update_watched_codes(self, codes: Set[str]):
        """Update the set of watched codes."""
        self.monitor.watched_codes = codes

    async def check_and_notify(self):
        """Check TDnet and send Discord notifications for new disclosures."""
        try:
            new_disclosures = await self.monitor.check_new()

            if not new_disclosures:
                return

            # Format and send
            messages = self.format_disclosures(new_disclosures)
            for msg in messages:
                if self.bot.is_ready():
                    await self.bot.send_message(msg)

            # シグナルをDB記録 (Phase 3.3)
            try:
                from analysis.signal_logger import SignalLogger
                signal_logger = SignalLogger()
                for d in new_disclosures:
                    classification = _classify_disclosure(d)
                    signal_logger.log_tdnet_signal(d, classification)
            except Exception as e:
                logger.error(f"TDnet signal logging error: {e}")

            logger.info(f"Sent {len(new_disclosures)} disclosure alerts")

        except Exception as e:
            logger.error(f"DisclosureWatcher error: {e}")

    @staticmethod
    def format_disclosures(disclosures: List[Dict[str, Any]]) -> List[str]:
        """Format disclosures into Discord messages.

        Args:
            disclosures: List of disclosure dicts

        Returns:
            List of formatted messages (each <= 2000 chars)
        """
        if not disclosures:
            return []

        messages = []
        msg = "📢 **TDnet 適時開示アラート**\n"
        msg += f"更新: {datetime.now().strftime('%H:%M')}\n\n"

        for d in disclosures:
            emoji = d.get('category_emoji', '📄')
            line = f"{emoji} **{d['code']} {d['company']}** ({d['time']})\n"
            line += f"   {d['title']}\n"
            if d.get('url'):
                line += f"   {d['url']}\n"
            line += "\n"

            if len(msg) + len(line) > 1900:
                messages.append(msg)
                msg = "📢 **TDnet 適時開示アラート（続き）**\n\n"

            msg += line

        messages.append(msg[:2000])
        return messages
