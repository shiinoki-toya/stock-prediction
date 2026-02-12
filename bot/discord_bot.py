"""Discord bot for stock screening."""
import asyncio
from typing import Optional
import discord
from discord.ext import commands
from loguru import logger

from config.settings import settings
from bot.commands import StockCommands


class StockBot:
    """Discord bot for stock screening and analysis."""

    def __init__(self):
        self.token = settings.DISCORD_BOT_TOKEN
        self.channel_id = settings.DISCORD_CHANNEL_ID
        self.bot: Optional[commands.Bot] = None
        self._ready = False

    def create_bot(self) -> commands.Bot:
        """Create and configure the Discord bot."""
        # Set up intents
        intents = discord.Intents.default()
        intents.message_content = True
        intents.messages = True

        # Create bot with command prefix
        bot = commands.Bot(
            command_prefix='/',
            intents=intents,
            help_command=None  # We'll use our own help command
        )

        # Register event handlers
        @bot.event
        async def on_ready():
            """Called when bot is ready."""
            logger.info(f"Bot logged in as {bot.user.name} (ID: {bot.user.id})")
            logger.info(f"Connected to {len(bot.guilds)} guild(s)")
            self._ready = True

        @bot.event
        async def on_command_error(ctx: commands.Context, error: Exception):
            """Handle command errors."""
            if isinstance(error, commands.CommandNotFound):
                await ctx.send("❌ コマンドが見つかりません。`/help` でコマンド一覧を確認してください。")
            elif isinstance(error, commands.MissingRequiredArgument):
                await ctx.send(f"❌ 引数が不足しています: {error.param.name}")
            else:
                logger.error(f"Command error: {error}")
                await ctx.send(f"❌ エラーが発生しました: {str(error)}")

        @bot.event
        async def on_message(message: discord.Message):
            """Handle incoming messages."""
            # Ignore messages from the bot itself
            if message.author == bot.user:
                return

            # Process commands
            await bot.process_commands(message)

        return bot

    async def start(self):
        """Start the Discord bot."""
        if not self.token:
            logger.warning("DISCORD_BOT_TOKEN is not set. Bot will not start.")
            return

        logger.info("Starting Discord bot...")

        try:
            # Create bot
            self.bot = self.create_bot()

            # Add commands cog
            await self.bot.add_cog(StockCommands(self.bot))

            # Start bot
            await self.bot.start(self.token)

        except discord.LoginFailure:
            logger.error("Failed to login. Invalid token.")
            raise
        except Exception as e:
            logger.error(f"Error starting bot: {e}")
            raise

    async def stop(self):
        """Stop the Discord bot."""
        if self.bot:
            logger.info("Stopping Discord bot...")
            await self.bot.close()
            self._ready = False

    def is_ready(self) -> bool:
        """Check if bot is ready."""
        return self._ready

    async def send_message(self, content: str, channel_id: Optional[int] = None):
        """
        Send a message to a specific channel.

        Args:
            content: Message content
            channel_id: Channel ID (uses default if not specified)
        """
        if not self.bot:
            logger.warning("Bot not initialized")
            return

        if not self._ready:
            logger.warning("Bot not ready")
            return

        target_channel_id = channel_id or self.channel_id
        if not target_channel_id:
            logger.warning("No channel ID specified")
            return

        try:
            channel = self.bot.get_channel(target_channel_id)
            if channel:
                await channel.send(content)
                logger.info(f"Message sent to channel {target_channel_id}")
            else:
                logger.error(f"Channel {target_channel_id} not found")

        except Exception as e:
            logger.error(f"Error sending message: {e}")

    async def send_screening_results(self, summary: dict):
        """
        Send screening results to the default channel.

        Args:
            summary: Screening summary dictionary
        """
        if not self.bot or not self._ready:
            logger.warning("Bot not ready, cannot send screening results")
            return

        if not self.channel_id:
            logger.warning("No default channel configured")
            return

        try:
            from bot.formatters import MessageFormatter
            formatter = MessageFormatter()

            # Format results into messages
            messages = formatter.format_screening_results(summary)

            # Send each message
            channel = self.bot.get_channel(self.channel_id)
            if channel:
                for message in messages:
                    await channel.send(message)
                logger.info(f"Screening results sent to channel {self.channel_id}")
            else:
                logger.error(f"Channel {self.channel_id} not found")

        except Exception as e:
            logger.error(f"Error sending screening results: {e}")

    async def send_ml_screening_results(self, summary: dict):
        """Send ML screening results to the default channel."""
        if not self.bot or not self._ready:
            logger.warning("Bot not ready, cannot send ML results")
            return

        if not self.channel_id:
            logger.warning("No default channel configured")
            return

        try:
            from bot.formatters import MessageFormatter
            formatter = MessageFormatter()
            messages = formatter.format_ml_screening_results(summary)

            channel = self.bot.get_channel(self.channel_id)
            if channel:
                for message in messages:
                    await channel.send(message)
                logger.info(f"ML screening results sent to channel {self.channel_id}")
            else:
                logger.error(f"Channel {self.channel_id} not found")

        except Exception as e:
            logger.error(f"Error sending ML screening results: {e}")


# Global bot instance
_bot_instance: Optional[StockBot] = None


def get_bot() -> StockBot:
    """Get or create the global bot instance."""
    global _bot_instance
    if _bot_instance is None:
        _bot_instance = StockBot()
    return _bot_instance


async def start_bot():
    """Start the bot (convenience function)."""
    bot = get_bot()
    await bot.start()


async def stop_bot():
    """Stop the bot (convenience function)."""
    bot = get_bot()
    await bot.stop()
