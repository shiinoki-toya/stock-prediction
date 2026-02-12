"""Signal evaluator - measures actual performance of past signals."""
import sqlite3
import json
import logging
from datetime import datetime, timedelta, date
from collections import defaultdict

logger = logging.getLogger(__name__)

DB_PATH = '/app/data/db/stock.db'


class SignalEvaluator:
    """過去シグナルの実績照合"""

    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path

    def evaluate_pending_signals(self):
        """
        未評価のシグナルに対して実績を照合。
        1日後/3日後/5日後の終値を取得してリターンを計算。

        毎朝 3:30 AM（データ更新後）に実行。
        """
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # 未評価で発行から1日以上経過したシグナルを取得
        today = date.today()
        cur.execute('''
            SELECT id, date, code, price_at_signal
            FROM signal_log
            WHERE evaluated_at IS NULL
              AND date <= ?
        ''', ((today - timedelta(days=1)).isoformat(),))

        pending = cur.fetchall()
        updated = 0

        for sig_id, sig_date, code, price_at in pending:
            if price_at is None or price_at <= 0:
                continue

            # daily_prices は '.T' 付きコード
            code_full = code if code.endswith('.T') else code + '.T'

            # 該当日以降の終値を取得
            cur.execute('''
                SELECT date, close FROM daily_prices
                WHERE code = ? AND date > ?
                ORDER BY date ASC
                LIMIT 10
            ''', (code_full, sig_date))
            rows = cur.fetchall()

            if not rows:
                continue

            # N営業日後の終値を取得
            price_1d = rows[0][1] if len(rows) >= 1 else None
            price_3d = rows[2][1] if len(rows) >= 3 else None
            price_5d = rows[4][1] if len(rows) >= 5 else None

            # リターン計算
            return_1d = ((price_1d / price_at) - 1) * 100 if price_1d else None
            return_3d = ((price_3d / price_at) - 1) * 100 if price_3d else None
            return_5d = ((price_5d / price_at) - 1) * 100 if price_5d else None

            # 5日後まで揃ったらevaluated_atを設定
            evaluated = today.isoformat() if price_5d else None

            cur.execute('''
                UPDATE signal_log
                SET price_1d = COALESCE(?, price_1d),
                    price_3d = COALESCE(?, price_3d),
                    price_5d = COALESCE(?, price_5d),
                    return_1d = COALESCE(?, return_1d),
                    return_3d = COALESCE(?, return_3d),
                    return_5d = COALESCE(?, return_5d),
                    evaluated_at = COALESCE(?, evaluated_at)
                WHERE id = ?
            ''', (price_1d, price_3d, price_5d,
                  return_1d, return_3d, return_5d,
                  evaluated, sig_id))
            updated += 1

        conn.commit()
        conn.close()
        logger.info(f"シグナル実績照合完了: {updated}/{len(pending)}件更新")
        return updated

    def get_performance_summary(self, days=7):
        """
        直近N日間のシグナルパフォーマンスを集計。

        Returns:
            dict with keys: period, signals, best_signal
        """
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        cutoff = (date.today() - timedelta(days=days)).isoformat()

        cur.execute('''
            SELECT signal_type, code, name, price_at_signal,
                   return_1d, return_3d, return_5d, detail
            FROM signal_log
            WHERE date >= ?
              AND return_1d IS NOT NULL
        ''', (cutoff,))

        rows = cur.fetchall()
        conn.close()

        # signal_type ごとに集計
        stats = defaultdict(lambda: {
            'count': 0, 'returns_1d': [], 'returns_5d': [],
            'best': None, 'worst': None
        })

        for sig_type, code, name, price, r1d, r3d, r5d, detail_json in rows:
            s = stats[sig_type]
            s['count'] += 1

            if r1d is not None:
                s['returns_1d'].append(r1d)
            if r5d is not None:
                s['returns_5d'].append(r5d)
                if s['best'] is None or r5d > s['best']['return']:
                    s['best'] = {'code': code, 'name': name, 'return': r5d}
                if s['worst'] is None or r5d < s['worst']['return']:
                    s['worst'] = {'code': code, 'name': name, 'return': r5d}

        # 集計
        result = {'period': f'{cutoff} 〜 {date.today().isoformat()}', 'signals': {}}

        best_signal = None
        best_win_rate = -1

        for sig_type, s in stats.items():
            r1d = s['returns_1d']
            r5d = s['returns_5d']

            entry = {
                'count': s['count'],
                'avg_return_1d': sum(r1d) / len(r1d) if r1d else None,
                'avg_return_5d': sum(r5d) / len(r5d) if r5d else None,
                'win_rate_5d': len([r for r in r5d if r > 0]) / len(r5d) if r5d else None,
                'best': s['best'],
                'worst': s['worst'],
            }
            result['signals'][sig_type] = entry

            if entry['win_rate_5d'] is not None and entry['count'] >= 3:
                if entry['win_rate_5d'] > best_win_rate:
                    best_win_rate = entry['win_rate_5d']
                    best_signal = sig_type

        result['best_signal'] = best_signal
        return result
