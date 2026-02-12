#!/usr/bin/env python3
"""Test column detection in fetch_stock_list."""
import sys
sys.path.insert(0, '/app')

import pandas as pd
from loguru import logger

JPX_URL = "https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xls"

logger.info("Testing column detection logic")

df = pd.read_excel(JPX_URL, engine='xlrd')

logger.info(f"Columns in JPX file: {list(df.columns)}")

# Simulate the column detection logic from fetch_stock_list()
code_col = None
name_col = None
market_col = None

for col in df.columns:
    col_str = str(col).lower()
    logger.info(f"Checking column: '{col}' (lowercase: '{col_str}')")

    # Look for exact match first for stock code (avoid industry/scale codes)
    if code_col is None and (col == 'コード' or col == 'code' or col_str == 'code'):
        code_col = col
        logger.info(f"  → Detected as CODE column")
    if name_col is None and ('銘柄名' in str(col) or 'name' in col_str or '名称' in str(col)):
        name_col = col
        logger.info(f"  → Detected as NAME column")
    if market_col is None and ('市場' in str(col) or 'market' in col_str):
        market_col = col
        logger.info(f"  → Detected as MARKET column")

logger.info(f"\nDetected columns:")
logger.info(f"  code_col: {code_col}")
logger.info(f"  name_col: {name_col}")
logger.info(f"  market_col: {market_col}")

if code_col is None or name_col is None:
    logger.error("Could not identify code or name columns!")
else:
    logger.info("✓ Successfully detected code and name columns")
