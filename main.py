#!/usr/bin/env python3
"""
Stock Prediction Bot - Main Entry Point
Phase 1 MVP Implementation
"""
import asyncio
import signal
import sys
from typing import Optional
from loguru import logger

from config.settings import settings
from bot.discord_bot import get_bot
from jobs.scheduler import get_scheduler
from core.screener import StockScreener


class StockBotApp:
    """Main application class for Stock Prediction Bot."""

    def __init__(self):
        self.bot = get_bot()
        self.scheduler = get_scheduler()
        self.screener = StockScreener()
        self.running = False
        self._shutdown_event: Optional[asyncio.Event] = None

    def setup_logging(self):
        """Configure logging with loguru."""
        # Remove default handler
        logger.remove()

        # Console handler
        logger.add(
            sys.stdout,
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
            level=settings.LOG_LEVEL,
            colorize=True,
        )

        # File handler with rotation
        logger.add(
            "/app/logs/stock-bot.log",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
            level=settings.LOG_LEVEL,
            rotation="10 MB",
            retention=3,
            compression="zip",
        )

        logger.info("=" * 60)
        logger.info("Stock Prediction Bot - Starting")
        logger.info("=" * 60)
        logger.info(f"Log Level: {settings.LOG_LEVEL}")
        logger.info(f"Database: {settings.DB_PATH}")
        logger.info(f"Timezone: {settings.TZ}")
        logger.info(f"Discord Token: {'Set' if settings.DISCORD_BOT_TOKEN else 'Not set'}")

    def setup_signal_handlers(self):
        """Setup signal handlers for graceful shutdown."""
        def signal_handler(signum, frame):
            """Handle shutdown signals."""
            logger.info(f"Received signal {signum}, initiating shutdown...")
            if self._shutdown_event:
                self._shutdown_event.set()

        signal.signal(signal.SIGTERM, signal_handler)
        signal.signal(signal.SIGINT, signal_handler)

    async def run_standalone_screening(self):
        """
        Run a single screening without Discord bot.
        Used when DISCORD_BOT_TOKEN is not set.
        """
        logger.info("=" * 60)
        logger.info("Running in standalone mode (no Discord bot)")
        logger.info("Executing one-time screening...")
        logger.info("=" * 60)

        try:
            # Run screening
            summary = await self.screener.run_full_screening(
                update_universe=True,   # Fetch fresh data
                fetch_prices=True,      # Fetch latest prices
                min_score=60.0,        # Show stocks with score >= 60
                max_results=20         # Limit to top 20
            )

            # Display results in console
            formatted = self.screener.format_screening_summary(summary)
            print("\n" + formatted + "\n")

            logger.info("Standalone screening completed")
            logger.info("=" * 60)

        except Exception as e:
            logger.error(f"Error in standalone screening: {e}", exc_info=True)
            raise

    async def start_services(self):
        """Start bot and scheduler services."""
        logger.info("Starting services...")

        if settings.DISCORD_BOT_TOKEN:
            # Start Discord bot and scheduler
            try:
                # Start bot (this will run until stopped)
                bot_task = asyncio.create_task(self.bot.start())

                # Wait a bit for bot to initialize
                await asyncio.sleep(2)

                # Start scheduler
                await self.scheduler.start()

                # Wait for shutdown signal
                await self._shutdown_event.wait()

                # Cancel bot task
                bot_task.cancel()
                try:
                    await bot_task
                except asyncio.CancelledError:
                    pass

            except Exception as e:
                logger.error(f"Error starting services: {e}", exc_info=True)
                raise

        else:
            # No Discord token - run standalone screening
            await self.run_standalone_screening()

    async def stop_services(self):
        """Stop bot and scheduler services."""
        logger.info("Stopping services...")

        try:
            # Stop scheduler
            await self.scheduler.stop()

            # Stop bot
            await self.bot.stop()

            logger.info("All services stopped")

        except Exception as e:
            logger.error(f"Error stopping services: {e}", exc_info=True)

    async def run(self):
        """Main run loop."""
        self.running = True
        self._shutdown_event = asyncio.Event()

        try:
            # Start services
            await self.start_services()

        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received")

        except Exception as e:
            logger.error(f"Error in main loop: {e}", exc_info=True)
            raise

        finally:
            # Cleanup
            await self.stop_services()
            self.running = False

            logger.info("=" * 60)
            logger.info("Stock Prediction Bot - Stopped")
            logger.info("=" * 60)


def main():
    """Main entry point."""
    app = StockBotApp()

    # Setup logging
    app.setup_logging()

    # Setup signal handlers
    app.setup_signal_handlers()

    # Run application
    try:
        asyncio.run(app.run())
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
