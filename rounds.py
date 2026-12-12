"""
Selection round orchestration.

A "round" is one /start-selection invocation. The bot sends a public
message in the channel with a "Start Survey" button. Each participant
clicks the button to receive a private (ephemeral) survey with a 1-5
Likert scale per game. Once every participant has rated all games,
the round finalizes: scores are summed, a weighted roulette picks a
winner, and the result is announced publicly in the original channel.
"""

import logging
import discord
from discord.ext import commands

from selection import SelectionEngine

log = logging.getLogger("game-roulette.round")



class SurveyStartView(discord.ui.View):
    """
    A view with a single "Start Survey" button.
    When clicked, sends an ephemeral (private) survey to the user.
    """

    def __init__(self, bot: commands.Bot, round_id: int,
                 games: list[dict], timeout: float = 3600.0,
                 round_ref: "SelectionRound | None" = None) -> None:
        super().__init__(timeout=timeout)
        self.bot = bot
        self.round_id = round_id
        self.games = games
        self.round_ref = round_ref

    def build(self) -> None:
        self.clear_items()
        button = discord.ui.Button(
            label="Start Survey",
            style=discord.ButtonStyle.primary,
            custom_id=f"start_survey_{self.round_id}",
        )
        button.callback = self._start_survey
        self.add_item(button)

    async def _start_survey(self, interaction: discord.Interaction) -> None:
        """Send an ephemeral survey to the user who clicked."""
        # Check if user already responded
        if self.bot.db.has_responded(self.round_id, interaction.user.id):
            await interaction.response.send_message(
                "✅ You've already completed the survey.",
                ephemeral=True,
            )
            return

        # Build the Likert survey
        survey_view = LikertView(
            self.bot, self.round_id, interaction.user.id, self.games
        )
        survey_view.build_rows()

        await interaction.response.send_message(
            content=survey_view.progress_content(),
            view=survey_view,
            ephemeral=True,
        )
        # Store the message object for later deletion
        msg = await interaction.original_response()
        if self.round_ref:
            self.round_ref._ephemeral_msgs[interaction.user.id] = msg


class LikertView(discord.ui.View):
    """
    A view with one row of 1-5 buttons per game.

    Each button press records that user's rating for that game.
    The ephemeral survey message is edited in-place to show progress.
    When the user has rated every game, the round is notified.
    """

    GAMES_PER_PAGE = 4

    def __init__(self, bot: commands.Bot, round_id: int, user_id: int,
                 games: list[dict], timeout: float = 3600.0) -> None:
        super().__init__(timeout=timeout)
        self.bot = bot
        self.round_id = round_id
        self.user_id = user_id
        self.games = games  # list of {"id": int, "name": str}
        self.rated: dict[int, int] = {}  # game_id -> score
        self.page = 0

    @property
    def page_count(self) -> int:
        return (len(self.games) + self.GAMES_PER_PAGE - 1) // self.GAMES_PER_PAGE

    def progress_content(self) -> str:
        remaining = len(self.games) - len(self.rated)
        if self.page_count > 1:
            return (
                f"Rate each game (1–5) — {remaining} left "
                f"(page {self.page + 1} of {self.page_count}):"
            )
        return f"Rate each game (1–5) — {remaining} left:"

    def build_rows(self) -> None:
        """(Re)build the button rows from the current game list."""
        self.clear_items()
        start = self.page * self.GAMES_PER_PAGE
        page_games = self.games[start : start + self.GAMES_PER_PAGE]
        for row, game in enumerate(page_games):
            for score in range(1, 6):
                style = (
                    discord.ButtonStyle.success
                    if self.rated.get(game["id"]) == score
                    else discord.ButtonStyle.secondary
                )
                name = game["name"]
                max_allowed = 80 - len(str(score)) - 2
                if len(name) > max_allowed:
                    name = name[:max_allowed - 1] + "…"
                button = discord.ui.Button(
                    label=f"{name}: {score}",
                    style=style,
                    custom_id=f"likert_{self.round_id}_{game['id']}_{score}",
                    row=row,
                )
                button.callback = self._make_callback(game["id"], score)
                self.add_item(button)

        if self.page_count > 1:
            previous = discord.ui.Button(
                label="Previous",
                style=discord.ButtonStyle.secondary,
                custom_id=f"likert_page_{self.round_id}_{self.user_id}_previous",
                disabled=self.page == 0,
                row=4,
            )
            previous.callback = self._make_page_callback(self.page - 1)
            self.add_item(previous)

            next_page = discord.ui.Button(
                label="Next",
                style=discord.ButtonStyle.secondary,
                custom_id=f"likert_page_{self.round_id}_{self.user_id}_next",
                disabled=self.page >= self.page_count - 1,
                row=4,
            )
            next_page.callback = self._make_page_callback(self.page + 1)
            self.add_item(next_page)

    def _make_page_callback(self, page: int):
        async def callback(interaction: discord.Interaction) -> None:
            if interaction.user.id != self.user_id:
                await interaction.response.send_message(
                    "❌ This survey is for someone else.", ephemeral=True
                )
                return

            self.rated = self.bot.db.get_user_ratings(self.round_id, self.user_id)
            self.page = page
            self.build_rows()
            await interaction.response.edit_message(
                content=self.progress_content(),
                view=self,
            )

        return callback

    def _make_callback(self, game_id: int, score: int):
        async def callback(interaction: discord.Interaction) -> None:
            # Only the intended participant can press
            if interaction.user.id != self.user_id:
                await interaction.response.send_message(
                    "❌ This survey is for someone else.", ephemeral=True
                )
                return

            # Reload ratings from DB (view state is lost on message edit)
            self.rated = self.bot.db.get_user_ratings(self.round_id, self.user_id)
            self.rated[game_id] = score
            self.bot.db.set_rating(self.round_id, self.user_id, game_id, score)

            remaining = len(self.games) - len(self.rated)
            if remaining > 0:
                self.build_rows()
                await interaction.response.edit_message(
                    content=self.progress_content(),
                    view=self,
                )
            else:
                self.bot.db.mark_responded(self.round_id, self.user_id)
                # Show "Submitted" with no buttons
                await interaction.response.edit_message(
                    content="✅ Submitted",
                    view=None,
                )
                await self._maybe_finalize()

        return callback

    async def _maybe_finalize(self) -> None:
        """If every participant has responded, finalize the round."""
        if self.bot.db.all_responded(self.round_id):
            await self.bot.rounds.finalize(self.round_id)




class SelectionRound:
    """Holds in-memory state for an active round and drives its lifecycle."""

    def __init__(self, bot: commands.Bot, round_id: int, guild_id: int,
                 channel_id: int, started_by: str,
                 participant_ids: list[int], game_ids: list[int]) -> None:
        self.bot = bot
        self.round_id = round_id
        self.guild_id = guild_id
        self.channel_id = channel_id
        self.started_by = started_by
        self.participant_ids = participant_ids
        self.game_ids = game_ids
        self._views: dict[int, LikertView] = {}  # user_id -> view
        self._survey_message_id: int | None = None  # the public survey message
        self._ephemeral_msgs: dict[int, discord.Message] = {}  # user_id -> ephemeral msg

    async def launch(self, interaction: discord.Interaction | None = None) -> None:
        """Send a public message with a "Start Survey" button.

        Each participant clicks the button to receive a private
        (ephemeral) survey. The bot tracks who has responded and
        finalizes when all specified participants respond.
        """
        games = []
        for gid in self.game_ids:
            row = self.bot.db.get_game_by_id(self.guild_id, gid)
            if row:
                games.append({"id": row["id"], "name": row["name"]})

        channel = self.bot.get_channel(self.channel_id)
        if channel is None:
            channel = await self.bot.fetch_channel(self.channel_id)

        # Register all participants
        for user_id in self.participant_ids:
            self.bot.db.add_participant(self.round_id, user_id)

        # Create the view with the "Start Survey" button
        view = SurveyStartView(self.bot, self.round_id, games, round_ref=self)
        view.build()

        content = (
            f"🎮 **Game Selection** — {len(self.game_ids)} games, "
            f"{len(self.participant_ids)} participant(s)\n"
            "Click below to rate privately."
        )

        try:
            if interaction is not None:
                msg = await interaction.followup.send(content=content, view=view)
            else:
                msg = await channel.send(content=content, view=view)
            self._survey_message_id = msg.id
            log.info("Round %d: sent survey to channel %d (msg %d)",
                     self.round_id, self.channel_id, msg.id)
        except discord.HTTPException as e:
            log.warning("Round %d: failed to send survey: %s", self.round_id, e)

    async def finalize(self) -> None:
        """Compute scores, pick a winner, and edit the original survey message."""
        totals = self.bot.db.get_round_score_totals(self.round_id)
        # Only games with score > 0 can win
        active = {g: s for g, s in totals.items() if s > 0}

        channel = self.bot.get_channel(self.channel_id)
        if channel is None:
            channel = await self.bot.fetch_channel(self.channel_id)

        if not active:
            if channel:
                await channel.send("⚠️ No one rated any game highly enough. Try again!")
            self.bot.db.cancel_round(self.round_id)
            return

        result = self.bot.engine.select(active)
        if not result:
            if channel:
                await channel.send("⚠️ Could not determine a winner.")
            self.bot.db.cancel_round(self.round_id)
            return

        # Record in history
        winner_row = self.bot.db.get_game(self.guild_id, result.winner)
        if winner_row:
            self.bot.db.record_selection(
                self.guild_id, winner_row["id"], result.winner, self.started_by
            )
        self.bot.db.complete_round(self.round_id, result.winner)

        tie_note = " (tie — roulette decided)" if result.was_tie else ""

        # Build top 3 list (winner + next closest 2), no scores shown
        ranked = sorted(active.items(), key=lambda x: x[1], reverse=True)
        top3 = [name for name, _ in ranked[:3]]
        top3_str = "  •  ".join(f"**{g}**" if g == result.winner else g for g in top3)
        content = f"🎉 **{result.winner}** wins!{tie_note}\n🏆 {top3_str}"

        # Edit the original survey message in-place
        if channel and self._survey_message_id:
            try:
                msg = await channel.fetch_message(self._survey_message_id)
                await msg.edit(content=content, view=None)
                log.info("Round %d: edited survey message %d", self.round_id, self._survey_message_id)
            except discord.HTTPException:
                if channel:
                    await channel.send(content)
        elif channel:
            await channel.send(content)

        # Delete ephemeral survey messages
        for uid, emsg in self._ephemeral_msgs.items():
            try:
                await emsg.delete()
                log.info("Round %d: deleted ephemeral msg for user %d", self.round_id, uid)
            except Exception:
                log.warning("Round %d: could not delete ephemeral msg for user %d", self.round_id, uid)

        log.info("Round %d complete: winner=%s", self.round_id, result.winner)


class RoundManager:
    """Tracks active rounds so the bot can look them up by id."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._rounds: dict[int, SelectionRound] = {}

    def create(self, guild_id: int, channel_id: int, started_by: str,
               participant_ids: list[int], game_ids: list[int]) -> SelectionRound:
        round_id = self.bot.db.create_round(guild_id, channel_id, started_by)
        round_obj = SelectionRound(
            self.bot, round_id, guild_id, channel_id, started_by,
            participant_ids, game_ids,
        )
        self._rounds[round_id] = round_obj
        return round_obj

    def get(self, round_id: int) -> SelectionRound | None:
        return self._rounds.get(round_id)

    async def finalize(self, round_id: int) -> None:
        round_obj = self._rounds.get(round_id)
        if round_obj:
            await round_obj.finalize()
            del self._rounds[round_id]
