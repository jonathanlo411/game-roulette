"""
Selection round command: /start-selection

Kicks off a Likert-scale voting round. The bot sends a public message
with a "Start Survey" button. Each participant clicks to receive a
private (ephemeral) survey in-channel. Once everyone responds, the
original message is edited to announce the winner.
"""

import logging
import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("game-roulette.selection")


class SelectionCog(commands.Cog):
    """Slash command to start a game selection round."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="start-selection",
        description="Start a game selection round. Participants get a private survey.",
    )
    @app_commands.describe(
        participants="User IDs or @mentions to include (comma-separated). If omitted, everyone in the channel is invited.",
        games="Comma-separated game names to include. If omitted, all games in the list are used.",
    )
    async def start_selection(
        self,
        interaction: discord.Interaction,
        participants: str | None = None,
        games: str | None = None,
    ) -> None:
        log.info("start_selection called by %s in channel %s", interaction.user, interaction.channel)
        # Defer immediately to avoid the 3-second interaction timeout
        await interaction.response.defer()
        guild_id = interaction.guild.id

        # --- Determine the game list ---
        if games:
            game_names = [g.strip() for g in games.split(",") if g.strip()]
            game_ids = []
            missing = []
            for name in game_names:
                row = self.bot.db.get_game(guild_id, name)
                if row:
                    game_ids.append(row["id"])
                else:
                    missing.append(name)
            if missing:
                await interaction.followup.send(
                    f"❌ Game(s) not found: {', '.join(missing)}", ephemeral=True
                )
                return
        else:
            all_games = self.bot.db.list_games(guild_id)
            if not all_games:
                await interaction.followup.send(
                    "📭 No games in the list. Use `/add-game` first.", ephemeral=True
                )
                return
            game_ids = [g["id"] for g in all_games]

        if len(game_ids) < 1:
            await interaction.followup.send(
                "❌ Need at least one game.", ephemeral=True
            )
            return

        # --- Determine participants ---
        if participants:
            participant_ids = []
            for pid in participants.split(","):
                pid = pid.strip()
                # Handle <@user_id> or <@!user_id> mention format
                if pid.startswith("<@") and pid.endswith(">"):
                    pid = pid.lstrip("<@!").rstrip(">")
                if pid.isdigit():
                    participant_ids.append(int(pid))
            # Ensure the starter is included
            if interaction.user.id not in participant_ids:
                participant_ids.append(interaction.user.id)
            log.info("Participants (explicit): %s", participant_ids)
        else:
            # Default: all non-bot members in the channel
            # channel.members works without the privileged members intent
            channel = interaction.channel
            if channel is None:
                await interaction.followup.send(
                    "❌ This command only works in a channel.", ephemeral=True
                )
                return
            if isinstance(channel, discord.abc.GuildChannel):
                all_members = list(channel.members)
                log.info("Channel %s has %d members: %s", channel.id, len(all_members), [m.name for m in all_members])
                participant_ids = [
                    m.id for m in all_members
                    if not m.bot
                ]
            else:
                participant_ids = []
            # Ensure the starter is included
            if interaction.user.id not in participant_ids:
                participant_ids.append(interaction.user.id)
            log.info("Participants: %s", participant_ids)

        if len(participant_ids) < 1:
            await interaction.followup.send(
                "❌ No participants found.", ephemeral=True
            )
            return

        # --- Create and launch the round ---
        round_obj = self.bot.rounds.create(
            guild_id=guild_id,
            channel_id=interaction.channel.id,
            started_by=interaction.user.display_name,
            participant_ids=participant_ids,
            game_ids=game_ids,
        )

        # Launch the round (sends the single survey message with button)
        await round_obj.launch(interaction)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SelectionCog(bot))
