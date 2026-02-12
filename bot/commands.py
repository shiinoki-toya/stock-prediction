"""Discord bot commands."""
import discord
from discord.ext import commands
from typing import Optional
from loguru import logger

from core.screener import StockScreener
from core.cache import cache
from bot.formatters import MessageFormatter


class StockCommands(commands.Cog):
    """Stock analysis commands for Discord bot."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.screener = StockScreener()
        self.formatter = MessageFormatter()

    async def _get_dashboard(self):
        """Get dashboard from cache or generate fresh."""
        dashboard = cache.get('dashboard')
        if not dashboard:
            dashboard = await self.screener.generate_daily_dashboard()
            cache.set('dashboard', dashboard)
        return dashboard

    @commands.command(name='analyze')
    async def analyze_stock(self, ctx: commands.Context, code: Optional[str] = None):
        """
        Analyze a specific stock.

        Usage: /analyze 7203.T
        """
        if not code:
            await ctx.send(self.formatter.format_error("銘柄コードを指定してください。例: `/analyze 7203.T`"))
            return

        try:
            # Send "processing" message
            processing_msg = await ctx.send(f"🔍 {code} を分析中...")

            # Analyze stock
            result = await self.screener.analyze_stock(code)

            # Delete processing message
            await processing_msg.delete()

            if result:
                # Format and send result
                formatted = self.formatter.format_analysis_result(result)
                await ctx.send(formatted)
                logger.info(f"Analysis sent for {code} (score: {result['score']:.2f})")
            else:
                await ctx.send(
                    self.formatter.format_error(
                        f"銘柄 {code} のデータが見つかりませんでした。\n"
                        "銘柄コードが正しいか確認してください（例: 7203.T）"
                    )
                )

        except Exception as e:
            logger.error(f"Error in analyze command: {e}")
            await ctx.send(self.formatter.format_error(f"分析中にエラーが発生しました: {str(e)}"))

    @commands.command(name='screen')
    async def screen_stocks(self, ctx: commands.Context):
        """
        Run stock screening.

        Usage: /screen
        """
        try:
            # Send "processing" message
            processing_msg = await ctx.send("🔍 スクリーニングを実行中... しばらくお待ちください。")

            # Run screening
            summary = await self.screener.run_full_screening(
                update_universe=False,  # Don't update universe on every command
                fetch_prices=False,      # Use cached data
                min_score=60.0,         # Show stocks with score >= 60
                max_results=20          # Limit to top 20
            )

            # Delete processing message
            await processing_msg.delete()

            # Format and send results
            messages = self.formatter.format_screening_results(summary)

            for message in messages:
                await ctx.send(message)

            logger.info(f"Screening completed: {summary['stats']['passed_count']} stocks passed")

        except Exception as e:
            logger.error(f"Error in screen command: {e}")
            await ctx.send(self.formatter.format_error(f"スクリーニング中にエラーが発生しました: {str(e)}"))

    @commands.command(name='ml')
    async def ml_screen(self, ctx: commands.Context):
        """
        Run ML-based stock screening.

        Usage: /ml
        """
        try:
            processing_msg = await ctx.send("🤖 ML予測を実行中... しばらくお待ちください。")

            summary = await self.screener.ml_screen_stocks(max_results=10)

            await processing_msg.delete()

            messages = self.formatter.format_ml_screening_results(summary)
            for message in messages:
                await ctx.send(message)
            await ctx.send("⚠️ *実験的機能。予測精度は検証中です（Phase 2.1検証でランダム以下の成績）。参考程度にご利用ください。*")

            logger.info(f"ML screening completed: {summary.get('stats', {}).get('passed_count', 0)} stocks")

        except Exception as e:
            logger.error(f"Error in ml command: {e}")
            await ctx.send(self.formatter.format_error(f"ML予測中にエラーが発生しました: {str(e)}"))

    @commands.command(name='universe')
    async def show_universe(self, ctx: commands.Context):
        """
        Show universe information.

        Usage: /universe
        """
        try:
            # Get stock count
            stocks = await self.screener.repository.get_all_stocks()
            count = len(stocks)

            # Format and send
            formatted = self.formatter.format_universe_info(count)
            await ctx.send(formatted)

            logger.info(f"Universe info sent: {count} stocks")

        except Exception as e:
            logger.error(f"Error in universe command: {e}")
            await ctx.send(self.formatter.format_error(f"エラーが発生しました: {str(e)}"))

    @commands.command(name='help')
    async def show_help(self, ctx: commands.Context):
        """
        Show help message.

        Usage: /help
        """
        try:
            formatted = self.formatter.format_help()
            await ctx.send(formatted)
            logger.info("Help message sent")

        except Exception as e:
            logger.error(f"Error in help command: {e}")
            await ctx.send(self.formatter.format_error(f"エラーが発生しました: {str(e)}"))


    @commands.command(name='theme')
    async def theme_command(self, ctx: commands.Context, *, theme_name: Optional[str] = None):
        """
        Show theme list or theme detail.

        Usage: /theme         → theme list
               /theme 半導体  → theme detail
        """
        try:
            if theme_name is None:
                # === Theme list mode ===
                processing_msg = await ctx.send("🏷️ テーマ一覧を取得中...")

                from data.theme_mapping import ThemeMapper, THEME_DEFINITIONS
                from monitoring.theme_trend import ThemeTrendAnalyzer
                import sqlite3

                # Build mapper
                conn = sqlite3.connect(self.screener.repository.db_path)
                cur = conn.cursor()
                cur.execute('''
                    SELECT f.code, f.industry, f.sector, s.name
                    FROM fundamentals f LEFT JOIN stocks s ON f.code = s.code
                    WHERE f.industry IS NOT NULL
                ''')
                stocks = [{'code': r[0], 'industry': r[1] or '', 'sector': r[2] or '',
                           'name': r[3] or ''} for r in cur.fetchall()]
                conn.close()

                mapper = ThemeMapper()
                mapper.build_mapping(stocks)

                analyzer = ThemeTrendAnalyzer(theme_mapper=mapper)
                trends = await analyzer.analyze_trends()

                await processing_msg.delete()

                msg = f"🏷️ **テーマ一覧** ({len(THEME_DEFINITIONS)}テーマ)\n\n"
                for t in trends.get('themes', []):
                    trend = t.get('trend', '—')
                    emoji = t.get('emoji', '')
                    name = t.get('name', '')
                    count = t.get('stock_count', 0)
                    news = t.get('news_count', 0)
                    bg = t.get('background', '')[:40]
                    msg += f"{trend} {emoji} **{name}** ({count}銘柄, ニュース{news}件)"
                    if bg:
                        msg += f"\n   → {bg}"
                    msg += "\n"

                msg += f"\n💡 `/theme テーマ名` で詳細表示"
                await ctx.send(msg[:2000])

            else:
                # === Theme detail mode ===
                matched = self._find_theme(theme_name)
                if not matched:
                    await ctx.send(f"❌ テーマ '{theme_name}' が見つかりません。`/theme` で一覧を確認してください。")
                    return

                processing_msg = await ctx.send(f"🔍 テーマ '{matched}' を分析中...")

                from data.theme_mapping import ThemeMapper, THEME_DEFINITIONS
                from monitoring.news_collector import NewsCollector
                import sqlite3

                # Build mapper
                conn = sqlite3.connect(self.screener.repository.db_path)
                cur = conn.cursor()
                cur.execute('''
                    SELECT f.code, f.industry, f.sector, s.name
                    FROM fundamentals f LEFT JOIN stocks s ON f.code = s.code
                    WHERE f.industry IS NOT NULL
                ''')
                stocks_info = [{'code': r[0], 'industry': r[1] or '', 'sector': r[2] or '',
                                'name': r[3] or ''} for r in cur.fetchall()]
                conn.close()

                mapper = ThemeMapper()
                mapper.build_mapping(stocks_info)

                theme_emoji = mapper.get_theme_emoji(matched)
                codes = list(mapper.get_stocks_for_theme(matched))

                # Get theme news
                collector = NewsCollector()
                theme_news = await collector.fetch_news(f"{matched} 株 関連", max_results=5)

                # Get dashboard for stock details
                dashboard = await self._get_dashboard()
                top_stocks = dashboard.get('fundamental_top', [])
                vol_alerts = dashboard.get('volume_alerts', [])

                # Find theme stocks in dashboard
                theme_stocks_in_top = [s for s in top_stocks
                                       if s.get('code_full', s.get('code', '')) in set(codes)]
                theme_vol_alerts = [s for s in vol_alerts
                                    if s.get('code_full', s.get('code', '')) in set(codes)]

                await processing_msg.delete()

                msg = f"{theme_emoji} **テーマ詳細: {matched}**\n"
                msg += f"関連銘柄: {len(codes)}銘柄\n"

                if theme_news:
                    msg += f"\n━━━ 📰 関連ニュース ━━━\n"
                    for i, n in enumerate(theme_news[:5], 1):
                        src = f" ({n['source']})" if n.get('source') else ""
                        msg += f"{i}. {n['title'][:55]}{src}\n"

                if theme_vol_alerts:
                    msg += f"\n━━━ ⚡ 出来高急増 ━━━\n"
                    for s in theme_vol_alerts[:5]:
                        msg += f"🔴 **{s['code']} {s['name']}** ¥{s['price']:.0f} 出来高{s['vol_ratio']:.1f}倍\n"

                if theme_stocks_in_top:
                    msg += f"\n━━━ 📋 ファンダTop該当 ━━━\n"
                    for s in theme_stocks_in_top[:5]:
                        msg += f"**{s['code']} {s['name']}** ¥{s['price']:.0f} Fスコア:{s['f_score']:.0f}\n"
                        msg += f"  RSI:{s['rsi']:.0f} BB:{s['bb_pos']:+.1f} Vol:{s['vol_ratio']:.1f}x {s['tech_summary']}\n"

                if not theme_vol_alerts and not theme_stocks_in_top:
                    codes_short = [c.replace('.T', '') for c in codes[:8]]
                    msg += f"\n━━━ 📋 関連銘柄 ━━━\n"
                    msg += f"{', '.join(codes_short)}\n"

                await ctx.send(msg[:2000])

        except Exception as e:
            logger.error(f"Error in theme command: {e}")
            await ctx.send(self.formatter.format_error(f"テーマ取得中にエラー: {str(e)[:80]}"))

    @commands.command(name='news')
    async def news_command(self, ctx: commands.Context, *, query: Optional[str] = None):
        """
        Show stock detail with news.

        Usage: /news 4881
               /news ファンペップ
        """
        if not query:
            await ctx.send("❌ 銘柄コードまたは名前を指定してください。例: `/news 4881`")
            return

        try:
            processing_msg = await ctx.send(f"🔍 '{query}' を検索中...")

            stock = await self._find_stock(query)
            if not stock:
                await processing_msg.delete()
                await ctx.send(f"❌ '{query}' に該当する銘柄が見つかりません。")
                return

            code = stock['code']
            name = stock['name']

            # Get fundamentals
            import sqlite3
            conn = sqlite3.connect(self.screener.repository.db_path)
            cur = conn.cursor()
            cur.execute('''
                SELECT trailing_pe, price_to_book, dividend_yield, roe, market_cap,
                       sector, industry
                FROM fundamentals WHERE code = ?
            ''', (code,))
            fund_row = cur.fetchone()
            conn.close()

            # Get technical from dashboard
            dashboard = await self._get_dashboard()

            # Find stock in dashboard data
            stock_data = None
            for s in dashboard.get('fundamental_top', []) + dashboard.get('volume_alerts', []):
                if s.get('code_full', s.get('code', '')) == code:
                    stock_data = s
                    break

            # Get news
            from monitoring.news_collector import NewsCollector
            collector = NewsCollector()
            news = await collector.fetch_stock_news(code, name, max_results=5)

            # Keyword analysis
            from analysis.news_analyzer import KeywordAnalyzer
            kw = KeywordAnalyzer()
            sentiment_str = ""
            if news:
                best = {'sentiment': 'neutral', 'summary': ''}
                for n in news:
                    r = kw.analyze(n['title'])
                    if r['confidence'] in ('high', 'medium') and r['sentiment'] != 'neutral':
                        best = r
                        break
                if best['summary']:
                    emoji_map = {'positive': '🟢', 'negative': '🔻', 'neutral': '⚪'}
                    sentiment_str = f"{emoji_map.get(best['sentiment'], '')} {best['summary']}"

            # Theme
            from data.theme_mapping import ThemeMapper
            mapper = ThemeMapper()
            # Quick check - load from DB
            conn2 = sqlite3.connect(self.screener.repository.db_path)
            cur2 = conn2.cursor()
            cur2.execute('''
                SELECT f.code, f.industry, f.sector, s.name
                FROM fundamentals f LEFT JOIN stocks s ON f.code = s.code
                WHERE f.code = ?
            ''', (code,))
            si = cur2.fetchone()
            conn2.close()
            if si:
                mapper.build_mapping([{'code': si[0], 'industry': si[1] or '',
                                       'sector': si[2] or '', 'name': si[3] or ''}])
            themes = mapper.get_themes_for_stock(code)

            await processing_msg.delete()

            # Format response
            code_short = code.replace('.T', '')
            msg = f"📰 **銘柄詳細: {code_short} {name}**\n"

            # Fundamentals
            msg += f"\n━━━ 📊 基本情報 ━━━\n"
            if stock_data:
                msg += f"株価: ¥{stock_data['price']:.0f}"
            if fund_row:
                per = f"{fund_row[0]:.1f}" if fund_row[0] else "-"
                pbr = f"{fund_row[1]:.1f}" if fund_row[1] else "-"
                dy = f"{fund_row[2]*100:.1f}%" if fund_row[2] else "-"
                roe = f"{fund_row[3]*100:.1f}%" if fund_row[3] else "-"
                mcap = f"{fund_row[4]/1e8:.0f}億" if fund_row[4] else "-"
                msg += f" | 時価総額: {mcap}\n"
                msg += f"PER:{per} PBR:{pbr} 配当:{dy} ROE:{roe}\n"
            else:
                msg += "\n"

            if stock_data:
                f_score = stock_data.get('f_score', stock_data.get('fundamental_score', 0))
                msg += f"Fスコア: {f_score:.0f}"
            if themes:
                msg += f" | テーマ: {', '.join(themes)}"
            msg += "\n"

            # Technical
            if stock_data:
                msg += f"\n━━━ 📈 テクニカル ━━━\n"
                msg += f"RSI:{stock_data['rsi']:.0f} BB:{stock_data['bb_pos']:+.1f} "
                msg += f"出来高:{stock_data['vol_ratio']:.1f}倍 {stock_data['tech_summary']}\n"

            # News
            if news:
                msg += f"\n━━━ 📰 最新ニュース ━━━\n"
                for i, n in enumerate(news[:5], 1):
                    src = f" ({n['source']})" if n.get('source') else ""
                    msg += f"{i}. {n['title'][:55]}{src}\n"

            # Sentiment
            if sentiment_str:
                msg += f"\n💡 {sentiment_str}\n"

            await ctx.send(msg[:2000])

        except Exception as e:
            logger.error(f"Error in news command: {e}")
            await ctx.send(self.formatter.format_error(f"検索中にエラー: {str(e)[:80]}"))

    @commands.command(name='alert')
    async def alert_command(self, ctx: commands.Context):
        """
        Show volume spike alerts.

        Usage: /alert
        """
        try:
            processing_msg = await ctx.send("⚡ 出来高アラートを取得中...")

            dashboard = await self._get_dashboard()
            alerts = dashboard.get('volume_alerts', [])
            composite = dashboard.get('composite_signals', [])
            news_analysis = dashboard.get('news_analysis', [])

            # Build news lookup
            news_lookup = {}
            for na in news_analysis:
                news_lookup[na.get('code', '')] = na

            await processing_msg.delete()

            if not alerts and not composite:
                await ctx.send("⚡ **出来高急増アラート** — 該当なし（全銘柄通常範囲）")
                return

            msg = f"⚡ **出来高急増アラート** ({dashboard['date']})\n\n"

            # 複合シグナルを先頭に表示（Phase 3.4 P2）。アラート対象種別のみ表示（P3）
            from config.settings import settings
            alert_targets = settings.get_alert_target_types()
            composite_filtered = [
                s for s in composite
                if any(t in alert_targets for t in s.get('signal_types', []))
            ]
            if composite_filtered:
                msg += "━━━ 🔀 複合シグナル ━━━\n"
                for s in composite_filtered[:6]:
                    types_str = self.formatter._format_signal_types_short(s.get('signal_types', []))
                    msg += f"🔀 **{s.get('code', '')} {s.get('name', '')}** ¥{s.get('price', 0):.0f} "
                    msg += f"({types_str})\n"
                    code_full = s.get('code_full', s.get('code', ''))
                    na = news_lookup.get(code_full, {})
                    summary = na.get('summary', '')
                    if summary and summary not in ('ニュースなし', '判定不能（キーワードなし）'):
                        emoji_map = {'positive': '🟢', 'negative': '🔻', 'neutral': '⚪'}
                        sent = emoji_map.get(na.get('sentiment', ''), '💡')
                        msg += f"   {sent} {summary}\n"
                msg += "\n"

            msg += "━━━ ⚡ 出来高急増 ━━━\n"
            for a in alerts[:10]:
                vol = a['vol_ratio']
                icon = "🔴" if vol >= 5.0 else "🟡"
                theme_tag = f" 【{'、'.join(a['themes'])}】" if a.get('themes') else ""
                msg += f"{icon} **{a['code']} {a['name']}** ¥{a['price']:.0f} "
                msg += f"出来高{vol:.1f}倍{theme_tag}\n"

                # Add news analysis
                code_full = a.get('code_full', a.get('code', ''))
                na = news_lookup.get(code_full, {})
                summary = na.get('summary', '')
                if summary and summary not in ('ニュースなし', '判定不能（キーワードなし）'):
                    emoji_map = {'positive': '🟢', 'negative': '🔻', 'neutral': '⚪'}
                    sent = emoji_map.get(na.get('sentiment', ''), '💡')
                    msg += f"   {sent} {summary}\n"

            msg += f"\n🔴: 5倍以上  🟡: 3〜5倍\n"
            msg += f"{len(alerts)}銘柄が出来高急増\n"
            msg += f"\n💡 `/news 銘柄コード` で詳細表示"

            await ctx.send(msg[:2000])

        except Exception as e:
            logger.error(f"Error in alert command: {e}")
            await ctx.send(self.formatter.format_error(f"アラート取得中にエラー: {str(e)[:80]}"))

    @commands.command(name='calendar')
    async def calendar_command(self, ctx: commands.Context):
        """
        Show weekly theme trends and news.

        Usage: /calendar
        """
        try:
            processing_msg = await ctx.send("📅 テーマトレンドを取得中...")

            dashboard = await self._get_dashboard()
            theme_data = dashboard.get('theme_data')

            await processing_msg.delete()

            from datetime import datetime, timedelta
            today = datetime.now()
            mon = today - timedelta(days=today.weekday())
            fri = mon + timedelta(days=4)
            week_str = f"{mon.strftime('%m/%d')}〜{fri.strftime('%m/%d')}"

            msg = f"📅 **今週のテーマトレンド** ({week_str})\n\n"

            if theme_data and theme_data.get('themes'):
                # Group by trend level
                hot = [t for t in theme_data['themes'] if t.get('news_count', 0) >= 2]
                warm = [t for t in theme_data['themes'] if t.get('news_count', 0) == 1]
                cold = [t for t in theme_data['themes'] if t.get('news_count', 0) == 0]

                if hot:
                    msg += "🔥 **注目テーマ:**\n"
                    for t in hot[:5]:
                        emoji = t.get('emoji', '')
                        name = t.get('name', '')
                        count = t.get('stock_count', 0)
                        msg += f"  {emoji} {name} ({count}銘柄)"
                        bg = t.get('background', '')
                        if bg:
                            msg += f" — {bg[:40]}"
                        msg += "\n"

                if warm:
                    msg += "\n📈 **やや注目:**\n"
                    for t in warm[:3]:
                        emoji = t.get('emoji', '')
                        msg += f"  {emoji} {t.get('name', '')} ({t.get('stock_count', 0)}銘柄)\n"

                if cold:
                    cold_names = ', '.join(t.get('name', '') for t in cold[:5])
                    msg += f"\n— 低調: {cold_names}\n"

                # Macro summary
                macro = theme_data.get('macro_summary', '')
                if macro:
                    msg += f"\n📌 マクロ: {macro[:100]}\n"
            else:
                msg += "テーマデータなし（ダッシュボード未生成）\n"

            msg += f"\n💡 `/theme テーマ名` で詳細表示"
            await ctx.send(msg[:2000])

        except Exception as e:
            logger.error(f"Error in calendar command: {e}")
            await ctx.send(self.formatter.format_error(f"カレンダー取得中にエラー: {str(e)[:80]}"))

    @commands.command(name='performance')
    async def performance_command(self, ctx: commands.Context, days: int = 7):
        """
        Show signal performance report.

        Usage: /performance       → 7 days
               /performance 30    → 30 days
        """
        try:
            processing_msg = await ctx.send("📊 パフォーマンスレポートを集計中...")

            from analysis.signal_evaluator import SignalEvaluator

            evaluator = SignalEvaluator()
            summary = evaluator.get_performance_summary(days=days)

            await processing_msg.delete()

            total = sum(s['count'] for s in summary['signals'].values())
            if total == 0:
                await ctx.send(
                    f"📊 直近{days}日間のシグナルデータがありません。\n"
                    f"ダッシュボード配信開始後、翌営業日から実績が蓄積されます。")
                return

            messages = self.formatter.format_weekly_report(summary)
            for msg in messages:
                await ctx.send(msg[:2000])

        except Exception as e:
            logger.error(f"Error in performance command: {e}")
            await ctx.send(self.formatter.format_error(f"パフォーマンス集計中にエラー: {str(e)[:80]}"))

    @staticmethod
    def _find_theme(query: str) -> Optional[str]:
        """Find theme by fuzzy matching."""
        from data.theme_mapping import THEME_DEFINITIONS
        # Exact match
        if query in THEME_DEFINITIONS:
            return query
        # Partial match
        for name in THEME_DEFINITIONS:
            if query in name or query.lower() in name.lower():
                return name
        # Keyword match
        for name, defn in THEME_DEFINITIONS.items():
            for kw in defn.get('keywords', []):
                if query.lower() in kw.lower() or kw.lower() in query.lower():
                    return name
        return None

    async def _find_stock(self, query: str) -> Optional[dict]:
        """Find stock by code or name."""
        import sqlite3
        conn = sqlite3.connect(self.screener.repository.db_path)
        cur = conn.cursor()

        # Code exact match
        cur.execute("SELECT code, name FROM stocks WHERE code = ?", (query,))
        row = cur.fetchone()
        if not row:
            cur.execute("SELECT code, name FROM stocks WHERE code = ?", (query + '.T',))
            row = cur.fetchone()
        if not row:
            # Name partial match
            cur.execute("SELECT code, name FROM stocks WHERE name LIKE ?", (f'%{query}%',))
            row = cur.fetchone()
        conn.close()
        return {'code': row[0], 'name': row[1]} if row else None


async def setup(bot: commands.Bot):
    """Setup function for loading this cog."""
    await bot.add_cog(StockCommands(bot))
