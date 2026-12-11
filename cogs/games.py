"""
Game management commands: add, remove, rename, list, and clear games.
"""

import logging
import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("game-roulette.games")


class GamesCog(commands.Cog):
    """Slash commands for managing the game list."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # /games add
    # ------------------------------------------------------------------
    @app_commands.command(name="add-game", description="Add a game to the list")
    @app_commands.describe(game="Name of the game to add")
    async def add_game(
        self,
        interaction: discord.Interaction,
        game: str,
    ) -> None:
        guild_id = interaction.guild.id
        game_name = game.strip()

        if not game_name:
            await interaction.response.send_message(
                "❌ Game name cannot be empty.", ephemeral=True
            )
            return

        existing = self.bot.db.get_game(guild_id, game_name)
        if existing:
            await interaction.response.send_message(
                f"⚠️ **{game_name}** is already in the game list.", ephemeral=True
            )
            return

        self.bot.db.add_game(guild_id, game_name, added_by=str(interaction.user))
        count = len(self.bot.db.list_games(guild_id))

        embed = discord.Embed(
            title="🎮 Game Added",
            description=f"**{game_name}** has been added to the game list.",
            color=discord.Color.green(),
        )
        embed.set_footer(text=f"Total games: {count}")
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------
    # /games remove
    # ------------------------------------------------------------------
    @app_commands.command(name="remove-game", description="Remove a game from the list")
    @app_commands.describe(game="Name of the game to remove")
    async def remove_game(
        self,
        interaction: discord.Interaction,
        game: str,
    ) -> None:
        guild_id = interaction.guild.id
        game_name = game.strip()

        if not self.bot.db.remove_game(guild_id, game_name):
            await interaction.response.send_message(
                f"❌ **{game_name}** was not found in the game list.", ephemeral=True
            )
            return

        await interaction.response.send_message(
            f"🗑️ **{game_name}** has been removed from the game list."
        )

    # ------------------------------------------------------------------
    # /games rename
    # ------------------------------------------------------------------
    @app_commands.command(name="rename-game", description="Rename a game in the list")
    @app_commands.describe(old_name="Current game name", new_name="New game name")
    async def rename_game(
        self,
        interaction: discord.Interaction,
        old_name: str,
        new_name: str,
    ) -> None:
        guild_id = interaction.guild.id
        old = old_name.strip()
        new = new_name.strip()

        if not self.bot.db.rename_game(guild_id, old, new):
            await interaction.response.send_message(
                f"❌ Could not rename **{old}** to **{new}**. "
                "The game may not exist or the new name may already be taken.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            f"✏️ Renamed **{old}** → **{new}**"
        )

    # ------------------------------------------------------------------
    # /games list
    # ------------------------------------------------------------------
    @app_commands.command(name="list-games", description="Show all games in the list")
    async def list_games(self, interaction: discord.Interaction) -> None:
        guild_id = interaction.guild.id
        games = self.bot.db.list_games(guild_id)

        if not games:
            await interaction.response.send_message(
                "📭 No games in the list yet. Use `/add-game` to add one!",
                ephemeral=True,
            )
            return

        # Build a numbered list
        lines = []
        for i, g in enumerate(games, 1):
            lines.append(f"`{i:3d}.` **{g['name']}**")

        # Discord embed description limit is 4096 chars — chunk if needed
        description = "\n".join(lines)
        if len(description) > 4000:
            # Split into multiple embeds
            embeds = []
            for chunk_start in range(0, len(lines), 50):
                chunk = lines[chunk_start : chunk_start + 50]
                e = discord.Embed(
                    title="🎮 Game List",
                    description="\n".join(chunk),
                    color=discord.Color.blurple(),
                )
                e.set_footer(text=f"Page {chunk_start // 50 + 1}")
                embeds.append(e)
            await interaction.response.send_message(embeds=embeds)
            return

        embed = discord.Embed(
            title="🎮 Game List",
            description=description,
            color=discord.Color.blurple(),
        )
        embed.set_footer(text=f"Total: {len(games)} game(s)")
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------
    # /games clear
    # ------------------------------------------------------------------
    @app_commands.command(name="clear-games", description="Remove ALL games from the list (admin only)")
    async def clear_games(self, interaction: discord.Interaction) -> None:
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "❌ You need the **Manage Server** permission to clear the game list.",
                ephemeral=True,
            )
            return

        guild_id = interaction.guild.id
        games = self.bot.db.list_games(guild_id)
        if not games:
            await interaction.response.send_message(
                "📭 The game list is already empty.", ephemeral=True
            )
            return

        for g in games:
            self.bot.db.remove_game(guild_id, g["name"])

        await interaction.response.send_message(
            f"🧹 Cleared **{len(games)}** game(s) from the list."
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(GamesCog(bot))
