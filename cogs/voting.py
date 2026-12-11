"""
Voting commands: vote for a game, view votes, reset votes.
"""

import logging
import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("game-roulette.voting")


class VotingCog(commands.Cog):
    """Slash commands for voting on games."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # /vote
    # ------------------------------------------------------------------
    @app_commands.command(name="vote", description="Vote for a game")
    @app_commands.describe(game="Game to vote for")
    async def vote(
        self,
        interaction: discord.Interaction,
        game: str,
    ) -> None:
        guild_id = interaction.guild.id
        game_name = game.strip()

        game_row = self.bot.db.get_game(guild_id, game_name)
        if not game_row:
            # Suggest close matches
            all_games = self.bot.db.list_games(guild_id)
            if all_games:
                names = ", ".join(f"`{g['name']}`" for g in all_games[:10])
                await interaction.response.send_message(
                    f"❌ **{game_name}** not found. Current games: {names}",
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    "❌ No games in the list. Use `/add-game` first.",
                    ephemeral=True,
                )
            return

        game_id = game_row["id"]
        user_id = interaction.user.id

        if self.bot.db.has_voted(guild_id, game_id, user_id):
            await interaction.response.send_message(
                f"⚠️ You already voted for **{game_name}**.", ephemeral=True
            )
            return

        self.bot.db.cast_vote(guild_id, game_id, user_id)
        counts = self.bot.db.get_vote_counts(guild_id)
        new_count = counts.get(game_name, 0)

        embed = discord.Embed(
            title="🗳️ Vote Recorded",
            description=f"You voted for **{game_name}**!",
            color=discord.Color.green(),
        )
        embed.add_field(name="Current votes", value=str(new_count), inline=True)
        embed.add_field(
            name="Total votes",
            value=str(sum(counts.values())),
            inline=True,
        )
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------
    # /unvote
    # ------------------------------------------------------------------
    @app_commands.command(name="unvote", description="Remove your vote from a game")
    @app_commands.describe(game="Game to remove your vote from")
    async def unvote(
        self,
        interaction: discord.Interaction,
        game: str,
    ) -> None:
        guild_id = interaction.guild.id
        game_name = game.strip()

        game_row = self.bot.db.get_game(guild_id, game_name)
        if not game_row:
            await interaction.response.send_message(
                f"❌ **{game_name}** not found.", ephemeral=True
            )
            return

        game_id = game_row["id"]
        user_id = interaction.user.id

        if not self.bot.db.remove_vote(guild_id, game_id, user_id):
            await interaction.response.send_message(
                f"⚠️ You hadn't voted for **{game_name}**.", ephemeral=True
            )
            return

        await interaction.response.send_message(
            f"🗳️ Your vote for **{game_name}** has been removed."
        )

    # ------------------------------------------------------------------
    # /votes
    # ------------------------------------------------------------------
    @app_commands.command(name="votes", description="Show all current votes")
    async def show_votes(self, interaction: discord.Interaction) -> None:
        guild_id = interaction.guild.id
        counts = self.bot.db.get_vote_counts(guild_id)

        if not counts:
            await interaction.response.send_message(
                "📭 No games in the list yet.", ephemeral=True
            )
            return

        if all(v == 0 for v in counts.values()):
            await interaction.response.send_message(
                "📭 No votes yet. Use `/vote <game>` to cast a vote!",
                ephemeral=True,
            )
            return

        # Sort by vote count descending, then name
        sorted_games = sorted(counts.items(), key=lambda x: (-x[1], x[0].lower()))

        lines = []
        max_count = max(counts.values())
        for name, count in sorted_games:
            bar_len = int(20 * count / max_count) if max_count > 0 else 0
            bar = "█" * bar_len + "░" * (20 - bar_len)
            lines.append(f"**{name}**\n`{bar}` {count}")

        total = sum(counts.values())
        embed = discord.Embed(
            title="🗳️ Current Votes",
            description="\n\n".join(lines),
            color=discord.Color.blurple(),
        )
        embed.set_footer(text=f"Total votes: {total}")
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------
    # /reset-votes
    # ------------------------------------------------------------------
    @app_commands.command(name="reset-votes", description="Reset all votes (admin only)")
    async def reset_votes(self, interaction: discord.Interaction) -> None:
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "❌ You need the **Manage Server** permission to reset votes.",
                ephemeral=True,
            )
            return

        guild_id = interaction.guild.id
        deleted = self.bot.db.reset_votes(guild_id)

        await interaction.response.send_message(
            f"🔄 Reset **{deleted}** vote(s)."
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(VotingCog(bot))
