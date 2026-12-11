"""
Roulette / selection commands: spin the roulette to pick a game.
"""

import logging
import asyncio
import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("game-roulette.roulette")


class RouletteCog(commands.Cog):
    """Slash commands for spinning the roulette and viewing history."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # /spin
    # ------------------------------------------------------------------
    @app_commands.command(name="spin", description="Spin the roulette to pick a game!")
    async def spin(self, interaction: discord.Interaction) -> None:
        guild_id = interaction.guild.id
        counts = self.bot.db.get_vote_counts(guild_id)

        # Need at least one game with votes
        active = {g: v for g, v in counts.items() if v > 0}
        if not active:
            await interaction.response.send_message(
                "📭 No votes yet! Use `/vote <game>` to cast votes, then spin.",
                ephemeral=True,
            )
            return

        # Acknowledge immediately, then edit the message for the animation
        await interaction.response.send_message("🎰 Spinning the roulette...")

        # Get the game row for the winner (needed for history)
        result = self.bot.engine.select(counts)
        if not result:
            await interaction.edit_original_response(
                content="❌ Could not determine a winner."
            )
            return

        # Build the spin animation
        game_names = list(active.keys())
        frames = self.bot.engine.spin_animation_frames(game_names, frames=8)

        # Animate: update the message a few times
        for i, frame_game in enumerate(frames):
            progress = "🎰 " + " ".join(
                f"`{g}`" for g in frames[: i + 1]
            )
            if len(progress) > 1900:
                progress = progress[-1900:]
            try:
                await interaction.edit_original_response(content=progress)
            except discord.HTTPException:
                break
            await asyncio.sleep(0.3)

        # Record in history
        winner_game = self.bot.db.get_game(guild_id, result.winner)
        if winner_game:
            self.bot.db.record_selection(
                guild_id,
                winner_game["id"],
                result.winner,
                winner_user=str(interaction.user),
            )

        # Build the result embed
        embed = discord.Embed(
            title="🎉 Winner!",
            description=f"# **{result.winner}**",
            color=discord.Color.gold(),
        )

        if result.was_tie:
            embed.add_field(
                name="Tie!",
                value="All games had equal votes — pure roulette!",
                inline=False,
            )

        # Show vote breakdown
        sorted_votes = sorted(result.votes.items(), key=lambda x: -x[1])
        breakdown = "\n".join(
            f"🗳️ **{name}**: {count} vote(s) ({prob:.0%})"
            for name, count in sorted_votes
            if count > 0
            for prob in [result.probabilities.get(name, 0)]
        )
        embed.add_field(name="Vote Breakdown", value=breakdown, inline=False)
        embed.set_footer(
            text=f"Total votes: {result.total_votes} | "
            f"Spun by {interaction.user.display_name}"
        )

        await interaction.edit_original_response(
            content=f"🎰 **{result.winner}** wins!",
            embed=embed,
        )

    # ------------------------------------------------------------------
    # /history
    # ------------------------------------------------------------------
    @app_commands.command(name="history", description="Show recent game selections")
    async def history(self, interaction: discord.Interaction) -> None:
        guild_id = interaction.guild.id
        entries = self.bot.db.get_history(guild_id, limit=15)

        if not entries:
            await interaction.response.send_message(
                "📭 No selections yet. Use `/spin` to pick a game!",
                ephemeral=True,
            )
            return

        lines = []
        for i, e in enumerate(entries, 1):
            ts = e["created_at"] or "unknown"
            user = e["winner_user"] or "unknown"
            lines.append(f"`{i:2d}.` **{e['game_name']}** — {ts} (by {user})")

        embed = discord.Embed(
            title="📜 Selection History",
            description="\n".join(lines),
            color=discord.Color.blurple(),
        )
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RouletteCog(bot))
