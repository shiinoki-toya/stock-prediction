"""Theme-to-stock mapping using sector/industry data.

Maps investment themes (AI, semiconductor, defense, etc.) to
stock codes based on industry classification from yfinance data.
"""
from typing import Dict, List, Set, Optional, Any
from loguru import logger


# Theme definitions: theme_name -> list of (industry_keyword, sector_keyword) tuples
# A stock matches if any keyword is found in its industry or sector name
THEME_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    '半導体': {
        'keywords': ['半導体', 'Semiconductor', 'Semiconductor Equipment'],
        'emoji': '🔧',
    },
    'AI・DX': {
        'keywords': ['AI', 'ソフトウェア', 'Software', 'Information Technology',
                     'クラウド', 'SaaS', 'DX', 'デジタル', 'Internet Content'],
        'emoji': '🤖',
    },
    '防衛': {
        'keywords': ['防衛', '防衞', 'Defense', 'Aerospace', '航空', '重工'],
        'emoji': '🛡️',
    },
    'EV・蓄電池': {
        'keywords': ['EV', '電池', 'Battery', '蓄電', '電気自動車',
                     'Electrical Equipment', 'Electronic Components'],
        'emoji': '🔋',
    },
    '再エネ': {
        'keywords': ['再生可能', 'Renewable', '太陽光', 'Solar', '風力', 'Wind',
                     'クリーンエネルギー'],
        'emoji': '🌱',
    },
    'バイオ・医薬': {
        'keywords': ['バイオ', 'Biotechnology', '医薬', '製薬', 'Pharmaceutical',
                     'Drug Manufacturers', 'Medical', 'Health'],
        'emoji': '💊',
    },
    'インバウンド': {
        'keywords': ['旅行', 'Travel', 'ホテル', 'Lodging', '観光', '百貨店',
                     '鉄道', 'Airports', 'Leisure', 'Restaurants',
                     'Department Stores'],
        'emoji': '✈️',
    },
    '建設・不動産': {
        'keywords': ['建設', 'Construction', '不動産', 'Real Estate', '住宅',
                     'Engineering & Construction', 'Building'],
        'emoji': '🏗️',
    },
    '暗号資産・Web3': {
        'keywords': ['暗号資産', '仮想通貨', 'ビットコイン', 'ブロックチェーン',
                     'Web3', 'NFT', 'DeFi', 'Capital Markets',
                     'Financial Data & Stock Exchanges'],
        'emoji': '🪙',
    },
    '円安メリット': {
        'keywords': ['円安', '輸出', 'Auto Manufacturers', 'Auto Parts',
                     'Farm & Heavy Construction Machinery',
                     'Specialty Industrial Machinery'],
        'emoji': '💴',
    },
    '金融': {
        'keywords': ['銀行', 'Banks', 'Insurance', 'Credit Services',
                     'Financial Conglomerates', 'Mortgage Finance',
                     'Asset Management'],
        'emoji': '🏦',
    },
}


class ThemeMapper:
    """Maps investment themes to stock codes."""

    def __init__(self):
        self.theme_defs = THEME_DEFINITIONS
        self._stock_themes: Dict[str, List[str]] = {}  # code -> [theme_names]
        self._theme_stocks: Dict[str, Set[str]] = {}   # theme -> {codes}

    def build_mapping(self, stocks_with_info: List[Dict[str, Any]]):
        """Build theme-stock mapping from stock info data.

        Args:
            stocks_with_info: List of dicts with keys: code, industry, sector
                             (from yfinance info or DB)
        """
        self._stock_themes = {}
        self._theme_stocks = {theme: set() for theme in self.theme_defs}

        for stock in stocks_with_info:
            code = stock.get('code', '')
            industry = stock.get('industry', '') or ''
            sector = stock.get('sector', '') or ''
            name = stock.get('name', '') or ''
            text = f"{industry} {sector} {name}"

            themes = []
            for theme_name, theme_info in self.theme_defs.items():
                for kw in theme_info['keywords']:
                    if kw.lower() in text.lower():
                        themes.append(theme_name)
                        self._theme_stocks[theme_name].add(code)
                        break

            if themes:
                self._stock_themes[code] = themes

        total_mapped = sum(1 for v in self._stock_themes.values() if v)
        logger.info(f"Theme mapping built: {total_mapped} stocks mapped to themes")

    def get_themes_for_stock(self, code: str) -> List[str]:
        """Get themes for a stock code."""
        return self._stock_themes.get(code, [])

    def get_stocks_for_theme(self, theme: str) -> Set[str]:
        """Get stock codes for a theme."""
        return self._theme_stocks.get(theme, set())

    def get_all_themes(self) -> List[str]:
        """Get all theme names."""
        return list(self.theme_defs.keys())

    def get_theme_summary(self) -> Dict[str, int]:
        """Get count of stocks per theme."""
        return {theme: len(codes) for theme, codes in self._theme_stocks.items()}

    def get_theme_emoji(self, theme: str) -> str:
        """Get emoji for a theme."""
        info = self.theme_defs.get(theme, {})
        return info.get('emoji', '📌')

    def enrich_stocks_with_themes(
        self, stocks: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Add theme tags to stock entries.

        Args:
            stocks: List of stock dicts (will be modified in-place)

        Returns:
            Same list with 'themes' key added
        """
        for stock in stocks:
            code = stock.get('code_full', stock.get('code', ''))
            stock['themes'] = self.get_themes_for_stock(code)
        return stocks
