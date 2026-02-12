#!/usr/bin/env python3
"""Debug JPX stock list retrieval."""
import pandas as pd
from loguru import logger

JPX_URL = "https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xls"

logger.info("=" * 60)
logger.info("Debugging JPX Stock List Retrieval")
logger.info("=" * 60)

# Read the file
df = pd.read_excel(JPX_URL, engine='xlrd')

logger.info(f"Total rows in JPX file: {len(df)}")
logger.info(f"Columns: {list(df.columns)}")
logger.info(f"\nFirst 5 rows:")
print(df.head())

# Check column values
logger.info(f"\nUnique values in '市場・商品区分' column:")
if '市場・商品区分' in df.columns:
    print(df['市場・商品区分'].unique()[:20])  # Show first 20 unique values
else:
    logger.warning("'市場・商品区分' column not found!")

# Test filtering logic
logger.info("\n" + "=" * 60)
logger.info("Testing filtering logic")
logger.info("=" * 60)

code_col = 'コード'
name_col = '銘柄名'
market_col = '市場・商品区分'

valid_stocks = 0
filtered_out = 0

for idx, row in df.head(100).iterrows():  # Test first 100 rows
    try:
        code = str(row[code_col]).strip()
        name = str(row[name_col]).strip()
        market = str(row[market_col]).strip() if market_col else None

        # Check if code is valid
        if not code.isdigit() or len(code) != 4:
            filtered_out += 1
            logger.debug(f"Filtered (invalid code): {code}")
            continue

        # Check market filtering
        if market_col and market:
            # Exclude ETFs, REITs, Infrastructure Funds, and other non-stocks
            exclude_keywords = ['ETF', 'REIT', 'インフラファンド', '優先出資証券',
                              '出資証券', '投資信託', '上場投信', '不動産投信']
            if any(kw in market for kw in exclude_keywords):
                filtered_out += 1
                logger.debug(f"Filtered (excluded keyword): {code} - {name} ({market})")
                continue

            # Include only Prime, Standard, Growth markets
            if not any(m in market for m in ['プライム', 'スタンダード', 'グロース', 'Prime', 'Standard', 'Growth']):
                filtered_out += 1
                logger.debug(f"Filtered (not main market): {code} - {name} ({market})")
                continue

        valid_stocks += 1
        if valid_stocks <= 10:
            logger.info(f"✓ Valid: {code} - {name} ({market})")

    except Exception as e:
        logger.error(f"Error processing row {idx}: {e}")
        continue

logger.info(f"\nResults from first 100 rows:")
logger.info(f"  Valid stocks: {valid_stocks}")
logger.info(f"  Filtered out: {filtered_out}")
