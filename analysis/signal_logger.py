"""Signal logger - records signals to DB for performance tracking."""
import sqlite3
import json
import logging
from datetime import datetime, date

from config.settings import settings

logger = logging.getLogger(__name__)

DB_PATH = '/app/data/db/stock.db'


class SignalLogger:
    """シグナルのDB記録"""

    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def log_signal(self, signal_date, signal_type, code, name,
                   price, detail_dict=None):
        """シグナルを1件記録"""
        conn = self._connect()
        cur = conn.cursor()
        detail_json = json.dumps(detail_dict, ensure_ascii=False) if detail_dict else None

        # 同日・同タイプ・同銘柄の重複チェック
        cur.execute('''
            SELECT id FROM signal_log
            WHERE date = ? AND signal_type = ? AND code = ?
        ''', (signal_date, signal_type, code))
        if cur.fetchone():
            conn.close()
            return  # 重複スキップ

        cur.execute('''
            INSERT INTO signal_log (date, signal_type, code, name,
                                     price_at_signal, detail)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (signal_date, signal_type, code, name, price, detail_json))
        conn.commit()
        conn.close()

    def log_dashboard_signals(self, dashboard):
        """
        ダッシュボード結果から全シグナルを一括記録。
        daily_screening_job() から呼ばれる。

        Args:
            dashboard: generate_daily_dashboard() の戻り値
        """
        today = dashboard.get('date', date.today().isoformat())
        count = 0

        # ニュース分析結果のルックアップテーブルを構築
        # dashboard['news_analysis'] はトップレベルに格納されている
        news_lookup = {}
        for na in dashboard.get('news_analysis', []):
            # code_full (e.g. '4881.T') or code (e.g. '4881')
            key = na.get('code_full', na.get('code', ''))
            news_lookup[key] = na

        # 1. 出来高急増アラート（閾値は config.settings で設定可能）
        for a in dashboard.get('volume_alerts', []):
            sig_type = 'volume_alert_high' if a.get('vol_ratio', 0) >= settings.SCREENING_VOLUME_ALERT_RATIO_HIGH else 'volume_alert'
            detail = {
                'volume_ratio': a.get('vol_ratio'),
                'themes': a.get('themes', []),
            }

            # ニュース分析結果をルックアップ
            code_full = a.get('code_full', a.get('code', ''))
            na = news_lookup.get(code_full, {})
            if na:
                detail['sentiment'] = na.get('sentiment', 'neutral')
                detail['source'] = na.get('source', 'keyword')
                detail['summary'] = na.get('summary', '')

                # ニュース判定シグナルも別途記録
                if na.get('sentiment') == 'positive':
                    self.log_signal(today, 'news_positive', a['code'], a['name'],
                                    a.get('price'), {
                                        'sentiment': 'positive',
                                        'summary': na.get('summary', ''),
                                        'source': na.get('source', 'keyword'),
                                    })
                    count += 1
                elif na.get('sentiment') == 'negative':
                    self.log_signal(today, 'news_negative', a['code'], a['name'],
                                    a.get('price'), {
                                        'sentiment': 'negative',
                                        'summary': na.get('summary', ''),
                                        'source': na.get('source', 'keyword'),
                                    })
                    count += 1

            self.log_signal(today, sig_type, a['code'], a['name'],
                            a.get('price'), detail)
            count += 1

        # 2. ファンダメンタルTop 15
        for i, s in enumerate(dashboard.get('fundamental_top', [])[:15], 1):
            detail = {
                'f_score': s.get('f_score'),
                'per': s.get('per'),
                'pbr': s.get('pbr'),
                'dy': s.get('dy'),
                'roe': s.get('roe'),
                'rank': i,
                'themes': s.get('themes', []),
            }
            self.log_signal(today, 'fundamental_top', s['code'], s['name'],
                            s.get('price'), detail)
            count += 1

        # 3. テクニカルアラート
        ta = dashboard.get('technical_alerts', {})

        for s in ta.get('oversold', []):
            self.log_signal(today, 'rsi_oversold', s['code'], s.get('name', ''),
                            s.get('price'), {'rsi': s.get('rsi')})
            count += 1

        for s in ta.get('overbought', []):
            self.log_signal(today, 'rsi_overbought', s['code'], s.get('name', ''),
                            s.get('price'), {'rsi': s.get('rsi')})
            count += 1

        for s in ta.get('bb_lower', []):
            self.log_signal(today, 'bb_lower', s['code'], s.get('name', ''),
                            s.get('price'), {'bb_pos': s.get('bb_pos')})
            count += 1

        for s in ta.get('bb_squeeze', []):
            self.log_signal(today, 'bb_squeeze', s['code'], s.get('name', ''),
                            s.get('price'), {'bb_width': s.get('bb_width')})
            count += 1

        logger.info(f"シグナル記録完了: {today} / {count}件")
        return count

    def log_tdnet_signal(self, disclosure, classification):
        """
        TDnet適時開示のシグナルを記録。
        disclosure_watcher.check_and_notify() から呼ばれる。
        """
        today = date.today().isoformat()
        detail = {
            'title': disclosure.get('title', ''),
            'category': classification.get('category', 'その他'),
            'keywords': classification.get('keywords', []),
            'url': disclosure.get('url', ''),
        }

        if classification.get('sentiment') is True:
            self.log_signal(today, 'tdnet_positive', disclosure['code'],
                            disclosure.get('company', ''),
                            None, detail)
        elif classification.get('sentiment') is False:
            self.log_signal(today, 'tdnet_negative', disclosure['code'],
                            disclosure.get('company', ''),
                            None, detail)
