"""Job scheduler for automated stock screening."""
import asyncio
from datetime import datetime
from typing import Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR
from loguru import logger
import pytz

from config.settings import settings
from core.screener import StockScreener
from bot.discord_bot import get_bot


class StockScreeningScheduler:
    """Scheduler for automated stock screening tasks."""

    def __init__(self):
        self.scheduler: Optional[AsyncIOScheduler] = None
        self.screener = StockScreener()
        self.bot = get_bot()
        self.timezone = pytz.timezone(settings.TZ)

    def create_scheduler(self) -> AsyncIOScheduler:
        """Create and configure the scheduler."""
        scheduler = AsyncIOScheduler(timezone=self.timezone)

        # Add event listeners
        scheduler.add_listener(
            self._job_executed_listener,
            EVENT_JOB_EXECUTED
        )
        scheduler.add_listener(
            self._job_error_listener,
            EVENT_JOB_ERROR
        )

        return scheduler

    def _job_executed_listener(self, event):
        """Called when a job is executed successfully."""
        job_id = event.job_id
        logger.info(f"Job '{job_id}' executed successfully")

    def _job_error_listener(self, event):
        """Called when a job execution fails."""
        job_id = event.job_id
        exception = event.exception
        logger.error(f"Job '{job_id}' failed: {exception}")

    async def data_update_job(self):
        """
        Stage 1: Data update job (runs at 3:00 AM).

        Updates stock universe and OHLCV data without performing analysis.
        This allows the morning screening job to run quickly using cached data.
        """
        try:
            logger.info("=" * 60)
            logger.info("Starting data update job (Stage 1)")
            logger.info("=" * 60)

            from data.fetchers.price_fetcher import PriceFetcher
            from data.db.models import DatabaseSchema

            fetcher = PriceFetcher()

            # Initialize DB
            await DatabaseSchema.create_tables(settings.DB_PATH)

            # 1. Update JPX stock list (with caching)
            logger.info("Step 1: Updating JPX stock list...")
            all_stocks = fetcher.fetch_stock_list()
            logger.info(f"✅ JPX stocks: {len(all_stocks)}")

            # 2. Filter to low-price universe (with caching)
            logger.info("Step 2: Filtering low-price stocks...")
            filtered_stocks = await fetcher.filter_universe(all_stocks)
            logger.info(f"✅ Low-price stocks: {len(filtered_stocks)}")

            # 3. Store in database
            logger.info("Step 3: Storing stock universe in DB...")
            await self.screener.repository.insert_stocks_batch(filtered_stocks)
            logger.info("✅ Stock universe saved")

            # 4. Fetch and store OHLCV data (with differential updates)
            logger.info("Step 4: Fetching OHLCV data (differential update)...")
            price_count = await fetcher.fetch_and_store_prices(filtered_stocks, period="100d")
            logger.info(f"✅ OHLCV data stored: {price_count} records")

            logger.info("=" * 60)
            logger.info("Data update job completed (Stage 1)")
            logger.info("=" * 60)

        except Exception as e:
            logger.error(f"Error in data update job: {e}", exc_info=True)
            raise

    async def daily_screening_job(self):
        """
        Stage 2: Daily dashboard delivery (runs at 8:30 AM).

        Generates dashboard with fundamental rankings, technical alerts,
        volume spikes, and optional theme/news data. Sends to Discord.
        """
        try:
            logger.info("=" * 60)
            logger.info("Starting daily dashboard job (Stage 2)")
            logger.info("=" * 60)

            # Generate dashboard
            dashboard = await self.screener.generate_daily_dashboard()

            # Send results to Discord if bot is ready
            if self.bot.is_ready():
                logger.info("Sending dashboard to Discord...")
                from bot.formatters import MessageFormatter
                formatter = MessageFormatter()
                messages = formatter.format_daily_dashboard(dashboard)
                for msg in messages:
                    await self.bot.send_message(msg)
                logger.info("Dashboard sent to Discord")
            else:
                logger.warning("Discord bot not ready, dashboard not sent")

            # シグナルをDB記録 (Phase 3.3)
            try:
                from analysis.signal_logger import SignalLogger
                signal_logger = SignalLogger()
                sig_count = signal_logger.log_dashboard_signals(dashboard)
                logger.info(f"Signal logging: {sig_count} signals recorded")
            except Exception as e:
                logger.error(f"Signal logging error: {e}")

            logger.info("=" * 60)
            logger.info("Daily dashboard job completed (Stage 2)")
            logger.info("=" * 60)

        except Exception as e:
            logger.error(f"Error in daily dashboard job: {e}", exc_info=True)
            raise

    async def manual_screening_job(self):
        """Manual screening job (can be triggered on-demand)."""
        try:
            logger.info("Starting manual screening job")

            # Run screening with cached data
            summary = await self.screener.run_full_screening(
                update_universe=False,  # Use cached universe
                fetch_prices=False,     # Use cached prices
                min_score=60.0,
                max_results=20
            )

            # Send results to Discord if bot is ready
            if self.bot.is_ready():
                await self.bot.send_screening_results(summary)

            logger.info("Manual screening job completed")

        except Exception as e:
            logger.error(f"Error in manual screening job: {e}", exc_info=True)
            raise

    def add_data_update_job(self, hour: int = 3, minute: int = 0):
        """
        Add data update job to scheduler (Stage 1).

        Args:
            hour: Hour to run (default: 3 for 3:00 AM)
            minute: Minute to run (default: 0)
        """
        if not self.scheduler:
            logger.error("Scheduler not initialized")
            return

        # Create cron trigger for weekdays (Monday-Friday) at specified time
        trigger = CronTrigger(
            day_of_week='mon-fri',
            hour=hour,
            minute=minute,
            timezone=self.timezone
        )

        self.scheduler.add_job(
            self.data_update_job,
            trigger=trigger,
            id='data_update',
            name='Daily Data Update (Stage 1)',
            replace_existing=True
        )

        logger.info(f"Data update job scheduled: Weekdays at {hour:02d}:{minute:02d} {settings.TZ}")

    def add_daily_screening_job(self, hour: int = 8, minute: int = 30):
        """
        Add daily screening job to scheduler (Stage 2).

        Args:
            hour: Hour to run (default: 8)
            minute: Minute to run (default: 30)
        """
        if not self.scheduler:
            logger.error("Scheduler not initialized")
            return

        # Create cron trigger for weekdays (Monday-Friday) at specified time
        trigger = CronTrigger(
            day_of_week='mon-fri',
            hour=hour,
            minute=minute,
            timezone=self.timezone
        )

        self.scheduler.add_job(
            self.daily_screening_job,
            trigger=trigger,
            id='daily_screening',
            name='Daily Stock Screening (Stage 2)',
            replace_existing=True
        )

        logger.info(f"Daily screening job scheduled: Weekdays at {hour:02d}:{minute:02d} {settings.TZ}")

    async def evaluate_signals_job(self):
        """Stage 1.5: Evaluate past signals (runs at 3:30 AM after data update)."""
        try:
            from analysis.signal_evaluator import SignalEvaluator
            evaluator = SignalEvaluator()
            updated = evaluator.evaluate_pending_signals()
            logger.info(f"Signal evaluation: {updated} signals updated")
        except Exception as e:
            logger.error(f"Error in signal evaluation job: {e}", exc_info=True)

    def add_signal_evaluation_job(self, hour: int = 3, minute: int = 30):
        """Add signal evaluation job (runs after data update)."""
        if not self.scheduler:
            logger.error("Scheduler not initialized")
            return

        trigger = CronTrigger(
            day_of_week='mon-fri',
            hour=hour,
            minute=minute,
            timezone=self.timezone
        )

        self.scheduler.add_job(
            self.evaluate_signals_job,
            trigger=trigger,
            id='signal_evaluation',
            name='Signal Evaluation (Stage 1.5)',
            replace_existing=True
        )

        logger.info(f"Signal evaluation job scheduled: Weekdays at {hour:02d}:{minute:02d} {settings.TZ}")

    async def weekly_report_job(self):
        """Weekly performance report (runs Monday 8:00 AM)."""
        try:
            from analysis.signal_evaluator import SignalEvaluator
            from bot.formatters import MessageFormatter

            evaluator = SignalEvaluator()
            summary = evaluator.get_performance_summary(days=7)

            # シグナルが少ない場合はスキップ
            total = sum(s['count'] for s in summary['signals'].values())
            if total < 5:
                logger.info("Weekly report: insufficient signals (<5). Skipping.")
                return

            messages = MessageFormatter.format_weekly_report(summary)
            if self.bot.is_ready():
                for msg in messages:
                    await self.bot.send_message(msg)
                logger.info(f"Weekly report sent: {total} signals")
            else:
                logger.warning("Discord bot not ready, weekly report not sent")

        except Exception as e:
            logger.error(f"Error in weekly report job: {e}", exc_info=True)

    def add_weekly_report_job(self, hour: int = 8, minute: int = 0):
        """Add weekly performance report job (Monday 8:00 AM)."""
        if not self.scheduler:
            logger.error("Scheduler not initialized")
            return

        trigger = CronTrigger(
            day_of_week='mon',
            hour=hour,
            minute=minute,
            timezone=self.timezone
        )

        self.scheduler.add_job(
            self.weekly_report_job,
            trigger=trigger,
            id='weekly_report',
            name='Weekly Performance Report',
            replace_existing=True
        )

        logger.info(f"Weekly report job scheduled: Mondays at {hour:02d}:{minute:02d} {settings.TZ}")

    def add_test_job(self, seconds: int = 60):
        """
        Add a test job that runs after specified seconds.

        Args:
            seconds: Seconds to wait before running (default: 60)
        """
        if not self.scheduler:
            logger.error("Scheduler not initialized")
            return

        from apscheduler.triggers.date import DateTrigger
        from datetime import timedelta

        run_time = datetime.now(self.timezone) + timedelta(seconds=seconds)

        self.scheduler.add_job(
            self.manual_screening_job,
            trigger=DateTrigger(run_date=run_time),
            id='test_screening',
            name='Test Screening Job',
            replace_existing=True
        )

        logger.info(f"Test screening job scheduled: {run_time.strftime('%Y-%m-%d %H:%M:%S %Z')}")

    async def tdnet_check_job(self):
        """Stage 3: TDnet disclosure monitoring (runs every 30 min during market hours)."""
        try:
            from monitoring.disclosure_watcher import DisclosureWatcher
            from analysis.fundamental_filter import FundamentalFilter

            # Get watched codes from universe
            fundamentals_list = await self.screener.repository.get_fundamentals()
            ff = FundamentalFilter()
            passed, _ = ff.apply(fundamentals_list)
            watched_codes = {d['code'].replace('.T', '') for d in passed}

            watcher = DisclosureWatcher(self.bot, watched_codes)
            await watcher.check_and_notify()

        except Exception as e:
            logger.error(f"Error in TDnet check job: {e}", exc_info=True)

    def add_tdnet_check_job(self):
        """Add TDnet disclosure monitoring job (every 30 min, market hours)."""
        if not self.scheduler:
            logger.error("Scheduler not initialized")
            return

        trigger = CronTrigger(
            day_of_week='mon-fri',
            hour='9-17',
            minute='0,30',
            timezone=self.timezone
        )

        self.scheduler.add_job(
            self.tdnet_check_job,
            trigger=trigger,
            id='tdnet_check',
            name='TDnet Disclosure Check (Stage 3)',
            replace_existing=True
        )

        logger.info("TDnet check job scheduled: Weekdays 9:00-17:30, every 30 min")

    async def start(self):
        """Start the scheduler with all jobs."""
        logger.info("Starting job scheduler...")

        # Create scheduler
        self.scheduler = self.create_scheduler()

        # Add jobs
        self.add_data_update_job(hour=3, minute=0)        # Stage 1: Data update at 3:00 AM
        self.add_signal_evaluation_job(hour=3, minute=30)  # Stage 1.5: Signal evaluation at 3:30 AM
        self.add_daily_screening_job(hour=8, minute=30)    # Stage 2: Dashboard at 8:30 AM
        self.add_weekly_report_job(hour=8, minute=0)       # Weekly: Monday 8:00 AM
        self.add_tdnet_check_job()                         # Stage 3: TDnet every 30 min

        # Start scheduler
        self.scheduler.start()

        logger.info("Job scheduler started")
        self._print_scheduled_jobs()

    async def stop(self):
        """Stop the scheduler."""
        if self.scheduler:
            logger.info("Stopping job scheduler...")
            self.scheduler.shutdown(wait=True)
            logger.info("Job scheduler stopped")

    def _print_scheduled_jobs(self):
        """Print all scheduled jobs."""
        if not self.scheduler:
            return

        jobs = self.scheduler.get_jobs()
        if jobs:
            logger.info("Scheduled jobs:")
            for job in jobs:
                logger.info(f"  - {job.name} (ID: {job.id})")
                logger.info(f"    Next run: {job.next_run_time}")
        else:
            logger.info("No jobs scheduled")

    def get_next_run_time(self, job_id: str) -> Optional[datetime]:
        """
        Get the next run time for a specific job.

        Args:
            job_id: Job ID

        Returns:
            Next run time or None if job not found
        """
        if not self.scheduler:
            return None

        job = self.scheduler.get_job(job_id)
        if job:
            return job.next_run_time
        return None


# Global scheduler instance
_scheduler_instance: Optional[StockScreeningScheduler] = None


def get_scheduler() -> StockScreeningScheduler:
    """Get or create the global scheduler instance."""
    global _scheduler_instance
    if _scheduler_instance is None:
        _scheduler_instance = StockScreeningScheduler()
    return _scheduler_instance


async def start_scheduler():
    """Start the scheduler (convenience function)."""
    scheduler = get_scheduler()
    await scheduler.start()


async def stop_scheduler():
    """Stop the scheduler (convenience function)."""
    scheduler = get_scheduler()
    await scheduler.stop()
