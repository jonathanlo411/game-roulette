"""
Unit tests for the Game Roulette bot.

Run with:  python -m pytest tests/ -v
"""

import os
import sys
import tempfile
import pytest

# Ensure project root is on the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import Database
from selection import SelectionEngine, SelectionResult
from rounds import LikertView


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def db():
    """Provide a fresh in-memory-ish database for each test."""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    d = Database(tmp.name)
    yield d
    d.close()
    os.unlink(tmp.name)


@pytest.fixture
def engine():
    return SelectionEngine()


# ===========================================================================
# Database tests
# ===========================================================================
class TestDatabase:
    def test_add_game(self, db):
        gid = db.add_game(1, "Minecraft", "user1")
        assert gid is not None
        row = db.get_game(1, "Minecraft")
        assert row is not None
        assert row["name"] == "Minecraft"
        assert row["added_by"] == "user1"

    def test_add_duplicate_game(self, db):
        db.add_game(1, "Minecraft")
        gid = db.add_game(1, "Minecraft")
        assert gid is None  # duplicate

    def test_remove_game(self, db):
        db.add_game(1, "Minecraft")
        assert db.remove_game(1, "Minecraft") is True
        assert db.get_game(1, "Minecraft") is None

    def test_remove_nonexistent_game(self, db):
        assert db.remove_game(1, "Nonexistent") is False

    def test_list_games_sorted(self, db):
        db.add_game(1, "Zelda")
        db.add_game(1, "Alpha")
        db.add_game(1, "Mid")
        games = db.list_games(1)
        names = [g["name"] for g in games]
        assert names == sorted(names, key=str.lower)

    def test_list_games_empty(self, db):
        assert db.list_games(1) == []

    def test_rename_game(self, db):
        db.add_game(1, "Old Name")
        assert db.rename_game(1, "Old Name", "New Name") is True
        assert db.get_game(1, "Old Name") is None
        assert db.get_game(1, "New Name") is not None

    def test_rename_to_existing(self, db):
        db.add_game(1, "Game A")
        db.add_game(1, "Game B")
        assert db.rename_game(1, "Game A", "Game B") is False

    def test_guild_isolation(self, db):
        db.add_game(1, "Guild1 Game")
        db.add_game(2, "Guild2 Game")
        assert len(db.list_games(1)) == 1
        assert len(db.list_games(2)) == 1
        assert db.list_games(1)[0]["name"] == "Guild1 Game"

    # ------------------------------------------------------------------
    # Votes
    # ------------------------------------------------------------------
    def test_cast_vote(self, db):
        gid = db.add_game(1, "Minecraft")
        assert db.cast_vote(1, gid, 100) is True
        assert db.has_voted(1, gid, 100) is True

    def test_duplicate_vote(self, db):
        gid = db.add_game(1, "Minecraft")
        db.cast_vote(1, gid, 100)
        assert db.cast_vote(1, gid, 100) is False  # already voted

    def test_remove_vote(self, db):
        gid = db.add_game(1, "Minecraft")
        db.cast_vote(1, gid, 100)
        assert db.remove_vote(1, gid, 100) is True
        assert db.has_voted(1, gid, 100) is False

    def test_remove_vote_not_voted(self, db):
        gid = db.add_game(1, "Minecraft")
        assert db.remove_vote(1, gid, 999) is False

    def test_vote_counts(self, db):
        g1 = db.add_game(1, "Minecraft")
        g2 = db.add_game(1, "Zelda")
        db.cast_vote(1, g1, 100)
        db.cast_vote(1, g1, 200)
        db.cast_vote(1, g2, 300)
        counts = db.get_vote_counts(1)
        assert counts["Minecraft"] == 2
        assert counts["Zelda"] == 1

    def test_vote_counts_includes_zero(self, db):
        db.add_game(1, "No Votes")
        counts = db.get_vote_counts(1)
        assert counts["No Votes"] == 0

    def test_reset_votes(self, db):
        g1 = db.add_game(1, "Minecraft")
        db.cast_vote(1, g1, 100)
        db.cast_vote(1, g1, 200)
        deleted = db.reset_votes(1)
        assert deleted == 2
        counts = db.get_vote_counts(1)
        assert counts["Minecraft"] == 0

    def test_votes_cascade_on_game_delete(self, db):
        gid = db.add_game(1, "Minecraft")
        db.cast_vote(1, gid, 100)
        db.remove_game(1, "Minecraft")
        # Votes should be gone (CASCADE)
        all_votes = db.get_all_votes(1)
        assert len(all_votes) == 0

    # ------------------------------------------------------------------
    # History
    # ------------------------------------------------------------------
    def test_record_and_get_history(self, db):
        gid = db.add_game(1, "Minecraft")
        db.record_selection(1, gid, "Minecraft", "user1")
        db.record_selection(1, gid, "Minecraft", "user2")
        history = db.get_history(1)
        assert len(history) == 2
        assert history[0]["game_name"] == "Minecraft"

    def test_history_limit(self, db):
        gid = db.add_game(1, "Minecraft")
        for i in range(30):
            db.record_selection(1, gid, "Minecraft", f"user{i}")
        history = db.get_history(1, limit=10)
        assert len(history) == 10

    def test_history_empty(self, db):
        assert db.get_history(1) == []


# ===========================================================================
# Selection engine tests
# ===========================================================================
class TestSelectionEngine:
    def test_basic_selection(self, engine):
        votes = {"Minecraft": 5, "Zelda": 3, "Tetris": 2}
        result = engine.select(votes)
        assert result is not None
        assert result.winner in votes
        assert result.total_votes == 10

    def test_empty_votes(self, engine):
        assert engine.select({}) is None

    def test_all_zero_votes(self, engine):
        assert engine.select({"A": 0, "B": 0}) is None

    def test_single_game(self, engine):
        result = engine.select({"Only Game": 5})
        assert result is not None
        assert result.winner == "Only Game"
        assert result.was_tie is True  # single game = tie

    def test_tie_detection(self, engine):
        votes = {"A": 3, "B": 3, "C": 3}
        result = engine.select(votes)
        assert result is not None
        assert result.was_tie is True

    def test_no_tie(self, engine):
        votes = {"A": 5, "B": 3, "C": 1}
        result = engine.select(votes)
        assert result is not None
        assert result.was_tie is False

    def test_probabilities_sum_to_one(self, engine):
        votes = {"A": 5, "B": 3, "C": 2}
        result = engine.select(votes)
        assert result is not None
        total_prob = sum(result.probabilities.values())
        assert abs(total_prob - 1.0) < 1e-9

    def test_zero_vote_games_excluded_from_probabilities(self, engine):
        votes = {"A": 5, "B": 0, "C": 3}
        result = engine.select(votes)
        assert result is not None
        assert "B" not in result.probabilities
        assert result.winner != "B"

    def test_weighted_distribution(self, engine):
        """Over many runs, the winner should roughly follow the weights."""
        votes = {"A": 90, "B": 10}
        counts = {"A": 0, "B": 0}
        n = 10000
        for _ in range(n):
            result = engine.select(votes)
            counts[result.winner] += 1
        # A should win ~90% of the time (allow generous margin)
        assert counts["A"] / n > 0.80
        assert counts["B"] / n < 0.25

    def test_result_contains_all_votes(self, engine):
        votes = {"A": 5, "B": 3}
        result = engine.select(votes)
        assert result.votes == votes

    def test_spin_animation_frames(self, engine):
        games = ["A", "B", "C"]
        frames = engine.spin_animation_frames(games, frames=5)
        assert len(frames) == 4  # frames - 1 (last is the real winner)
        for f in frames:
            assert f in games

    def test_spin_animation_single_game(self, engine):
        frames = engine.spin_animation_frames(["Only"], frames=5)
        assert all(f == "Only" for f in frames)

    def test_spin_animation_empty(self, engine):
        assert engine.spin_animation_frames([]) == []


# ===========================================================================
# Integration: DB + Engine together
# ===========================================================================
class TestIntegration:
    def test_full_workflow(self, db, engine):
        """Simulate: add games, vote, spin, check history."""
        # Add games
        g1 = db.add_game(1, "Minecraft")
        g2 = db.add_game(1, "Zelda")
        g3 = db.add_game(1, "Tetris")

        # Vote
        db.cast_vote(1, g1, 100)
        db.cast_vote(1, g1, 200)
        db.cast_vote(1, g2, 300)
        db.cast_vote(1, g3, 400)

        # Get counts
        counts = db.get_vote_counts(1)
        assert counts == {"Minecraft": 2, "Zelda": 1, "Tetris": 1}

        # Spin
        result = engine.select(counts)
        assert result is not None
        assert result.winner in ("Minecraft", "Zelda", "Tetris")
        assert result.total_votes == 4

        # Record
        winner_row = db.get_game(1, result.winner)
        db.record_selection(1, winner_row["id"], result.winner, "tester")

        # Check history
        history = db.get_history(1)
        assert len(history) == 1
        assert history[0]["game_name"] == result.winner

    def test_reset_and_revote(self, db, engine):
        g1 = db.add_game(1, "Minecraft")
        db.cast_vote(1, g1, 100)
        db.reset_votes(1)

        counts = db.get_vote_counts(1)
        assert counts["Minecraft"] == 0

        # Re-vote
        db.cast_vote(1, g1, 100)
        counts = db.get_vote_counts(1)
        assert counts["Minecraft"] == 1

    def test_multiple_guilds_independent(self, db, engine):
        # Guild 1
        g1 = db.add_game(1, "Minecraft")
        db.cast_vote(1, g1, 100)

        # Guild 2
        g2 = db.add_game(2, "Zelda")
        db.cast_vote(2, g2, 200)

        # Independent counts
        c1 = db.get_vote_counts(1)
        c2 = db.get_vote_counts(2)
        assert c1 == {"Minecraft": 1}
        assert c2 == {"Zelda": 1}

        # Independent selections
        r1 = engine.select(c1)
        r2 = engine.select(c2)
        assert r1.winner == "Minecraft"
        assert r2.winner == "Zelda"


# ===========================================================================
# Selection round tests (Likert-scale voting)
# ===========================================================================
class TestSelectionRounds:
    def test_survey_view_paginates_to_stay_within_discord_component_limit(self):
        games = [{"id": game_id, "name": f"Game {game_id}"} for game_id in range(1, 7)]
        view = LikertView(bot=None, round_id=1, user_id=100, games=games)

        view.build_rows()

        assert view.page_count == 2
        assert len(view.children) == 22
        assert all(child.row < 5 for child in view.children)
        assert [child.label for child in view.children[:5]] == [
            f"Game 1: {score}" for score in range(1, 6)
        ]

        view.page = 1
        view.build_rows()

        assert len(view.children) == 12
        assert [child.label for child in view.children[:5]] == [
            f"Game 5: {score}" for score in range(1, 6)
        ]
        assert view.children[-1].label == "Next"
        assert view.children[-1].disabled

    def test_create_round(self, db):
        round_id = db.create_round(1, 100, "user1")
        assert round_id is not None
        row = db.get_round(round_id)
        assert row is not None
        assert row["guild_id"] == 1
        assert row["channel_id"] == 100
        assert row["status"] == "active"

    def test_add_participant(self, db):
        round_id = db.create_round(1, 100, "user1")
        db.add_participant(round_id, 100)
        db.add_participant(round_id, 200)
        parts = db.get_participants(round_id)
        assert len(parts) == 2

    def test_add_duplicate_participant(self, db):
        round_id = db.create_round(1, 100, "user1")
        db.add_participant(round_id, 100)
        db.add_participant(round_id, 100)  # duplicate
        parts = db.get_participants(round_id)
        assert len(parts) == 1

    def test_mark_responded(self, db):
        round_id = db.create_round(1, 100, "user1")
        db.add_participant(round_id, 100)
        db.add_participant(round_id, 200)
        assert not db.all_responded(round_id)
        db.mark_responded(round_id, 100)
        assert not db.all_responded(round_id)
        db.mark_responded(round_id, 200)
        assert db.all_responded(round_id)

    def test_all_responded_empty(self, db):
        round_id = db.create_round(1, 100, "user1")
        # No participants
        assert not db.all_responded(round_id)

    def test_set_rating(self, db):
        round_id = db.create_round(1, 100, "user1")
        g1 = db.add_game(1, "Minecraft")
        db.set_rating(round_id, 100, g1, 5)
        ratings = db.get_round_ratings(round_id)
        assert len(ratings) == 1
        assert ratings[0]["score"] == 5
        assert ratings[0]["game_name"] == "Minecraft"

    def test_set_rating_update(self, db):
        round_id = db.create_round(1, 100, "user1")
        g1 = db.add_game(1, "Minecraft")
        db.set_rating(round_id, 100, g1, 5)
        db.set_rating(round_id, 100, g1, 3)  # update
        ratings = db.get_round_ratings(round_id)
        assert len(ratings) == 1
        assert ratings[0]["score"] == 3

    def test_rating_score_bounds(self, db):
        round_id = db.create_round(1, 100, "user1")
        g1 = db.add_game(1, "Minecraft")
        # Valid scores
        db.set_rating(round_id, 100, g1, 1)
        db.set_rating(round_id, 100, g1, 5)
        # Out of bounds should fail (CHECK constraint)
        import sqlite3
        with pytest.raises(sqlite3.IntegrityError):
            db.set_rating(round_id, 100, g1, 0)
        with pytest.raises(sqlite3.IntegrityError):
            db.set_rating(round_id, 100, g1, 6)

    def test_round_score_totals(self, db):
        round_id = db.create_round(1, 100, "user1")
        g1 = db.add_game(1, "Minecraft")
        g2 = db.add_game(1, "Zelda")
        # User 100 rates Minecraft 5, Zelda 3
        db.set_rating(round_id, 100, g1, 5)
        db.set_rating(round_id, 100, g2, 3)
        # User 200 rates Minecraft 4, Zelda 5
        db.set_rating(round_id, 200, g1, 4)
        db.set_rating(round_id, 200, g2, 5)
        totals = db.get_round_score_totals(round_id)
        assert totals["Minecraft"] == 9  # 5 + 4
        assert totals["Zelda"] == 8  # 3 + 5

    def test_round_score_totals_includes_zero(self, db):
        round_id = db.create_round(1, 100, "user1")
        g1 = db.add_game(1, "Minecraft")
        g2 = db.add_game(1, "Zelda")
        # Only rate Minecraft
        db.set_rating(round_id, 100, g1, 5)
        totals = db.get_round_score_totals(round_id)
        assert totals["Minecraft"] == 5
        assert totals["Zelda"] == 0  # no ratings

    def test_complete_round(self, db):
        round_id = db.create_round(1, 100, "user1")
        db.complete_round(round_id, "Minecraft")
        row = db.get_round(round_id)
        assert row["status"] == "complete"
        assert row["winner_name"] == "Minecraft"
        assert row["completed_at"] is not None

    def test_cancel_round(self, db):
        round_id = db.create_round(1, 100, "user1")
        db.cancel_round(round_id)
        row = db.get_round(round_id)
        assert row["status"] == "cancelled"

    def test_full_round_workflow(self, db, engine):
        """Simulate a complete round: create, add participants, rate, finalize."""
        # Setup games
        g1 = db.add_game(1, "Minecraft")
        g2 = db.add_game(1, "Zelda")
        g3 = db.add_game(1, "Tetris")

        # Create round
        round_id = db.create_round(1, 100, "user1")

        # Add participants
        db.add_participant(round_id, 100)
        db.add_participant(round_id, 200)

        # User 100 rates
        db.set_rating(round_id, 100, g1, 5)
        db.set_rating(round_id, 100, g2, 3)
        db.set_rating(round_id, 100, g3, 2)
        db.mark_responded(round_id, 100)

        # User 200 rates
        db.set_rating(round_id, 200, g1, 4)
        db.set_rating(round_id, 200, g2, 5)
        db.set_rating(round_id, 200, g3, 1)
        db.mark_responded(round_id, 200)

        # All responded?
        assert db.all_responded(round_id)

        # Get totals
        totals = db.get_round_score_totals(round_id)
        assert totals["Minecraft"] == 9
        assert totals["Zelda"] == 8
        assert totals["Tetris"] == 3

        # Select winner
        active = {g: s for g, s in totals.items() if s > 0}
        result = engine.select(active)
        assert result is not None
        assert result.winner in ("Minecraft", "Zelda", "Tetris")

        # Complete round
        db.complete_round(round_id, result.winner)
        row = db.get_round(round_id)
        assert row["status"] == "complete"
        assert row["winner_name"] == result.winner

    def test_rounds_cascade_delete(self, db):
        """Deleting a game should cascade-delete its ratings."""
        round_id = db.create_round(1, 100, "user1")
        g1 = db.add_game(1, "Minecraft")
        db.set_rating(round_id, 100, g1, 5)
        db.remove_game(1, "Minecraft")
        ratings = db.get_round_ratings(round_id)
        assert len(ratings) == 0

    def test_get_game_by_id(self, db):
        gid = db.add_game(1, "Minecraft")
        row = db.get_game_by_id(1, gid)
        assert row is not None
        assert row["name"] == "Minecraft"
        assert db.get_game_by_id(1, 99999) is None
