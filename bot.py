"""
Game Roulette Discord Bot
=========================
A Discord bot that helps groups decide which game to play.
Users can add games, vote on them, and spin a weighted roulette
to pick a winner.

Usage:
    1. Set DISCORD_TOKEN environment variable (or create .env file)
    2. python bot.py
"""

import os
import asyncio
import logging
from pathlib import Path

# Load .env file if present
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

import discord
from discord import app_commands
from discord.ext import commands

from database import Database
from selection import SelectionEngine
from rounds import RoundManager
from cogs.games import GamesCog
from cogs.voting import VotingCog
from cogs.roulette import RouletteCog
from cogs.selection import SelectionCog

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(name)-20s  %(levelname)-8s  %(message)s",
)
log = logging.getLogger("game-roulette")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
TOKEN = os.environ.get("DISCORD_TOKEN", "")
DB_PATH = os.environ.get("DB_PATH", str(Path(__file__).parent / "games.db"))


class GameRouletteBot(commands.Bot):
    """Main bot class that wires up the database, selection engine, and cogs."""

    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = False  # we only use slash commands
        intents.members = True  # PRIVILEGED: must be enabled in Developer Portal
        super().__init__(command_prefix="!", intents=intents)

        self.db = Database(DB_PATH)
        self.engine = SelectionEngine()
        self.rounds = RoundManager(self)

    async def setup_hook(self) -> None:
        """Called once before the bot connects. Registers cogs and syncs commands."""
        await self.add_cog(GamesCog(self))
        await self.add_cog(VotingCog(self))
        await self.add_cog(RouletteCog(self))
        await self.add_cog(SelectionCog(self))

        # Add a simple test command
        @self.tree.command(name="ping", description="Test if the bot is working")
        async def ping(interaction: discord.Interaction):
            await interaction.response.send_message("🏓 Pong!", ephemeral=True)

        # Sync slash commands to Discord
        try:
            synced = await self.tree.sync()
            log.info("Synced %d slash command(s)", len(synced))
        except Exception:
            log.exception("Failed to sync slash commands")

    async def on_ready(self) -> None:
        log.info("Logged in as %s (ID: %s)", self.user, self.user.id)
        log.info("Serving %d guild(s)", len(self.guilds))


def main() -> None:
    if not TOKEN:
        print(
            "ERROR: DISCORD_TOKEN is not set.\n"
            "  1. Go to https://discord.com/developers/applications\n"
            "  2. Create an application, then create a Bot under it.\n"
            "  3. Copy the token and set it:\n"
            "       Windows:  set DISCORD_TOKEN=your-token-here\n"
            "       Linux/Mac: export DISCORD_TOKEN=your-token-here\n"
            "  4. Invite the bot to your server with the 'bot' and 'applications.commands' scopes.\n"
            "  5. Run: python bot.py"
        )
        raise SystemExit(1)

    bot = GameRouletteBot()
    bot.run(TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
