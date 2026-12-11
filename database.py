"""
SQLite persistence layer for the Game Roulette bot.

Stores games, votes, and selection history per guild.
"""

import sqlite3
import logging
from pathlib import Path
from typing import Optional

log = logging.getLogger("game-roulette.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    name        TEXT    NOT NULL,
    added_by    TEXT,
    created_at  TEXT    DEFAULT (datetime('now')),
    UNIQUE (guild_id, name)
);

CREATE TABLE IF NOT EXISTS votes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    game_id     INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL,
    created_at  TEXT    DEFAULT (datetime('now')),
    UNIQUE (guild_id, game_id, user_id)
);

CREATE TABLE IF NOT EXISTS selection_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    game_id     INTEGER NOT NULL REFERENCES games(id) ON DELETE SET NULL,
    game_name   TEXT,
    winner_user TEXT,
    created_at  TEXT    DEFAULT (datetime('now'))
);

-- A selection round: one /start-selection invocation
CREATE TABLE IF NOT EXISTS selection_rounds (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    channel_id    INTEGER NOT NULL,
    started_by    TEXT,
    status        TEXT    NOT NULL DEFAULT 'active',  -- active | complete | cancelled
    winner_name   TEXT,
    created_at    TEXT    DEFAULT (datetime('now')),
    completed_at  TEXT
);

-- A participant invited into a round
CREATE TABLE IF NOT EXISTS round_participants (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id      INTEGER NOT NULL REFERENCES selection_rounds(id) ON DELETE CASCADE,
    user_id       INTEGER NOT NULL,
    responded     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (round_id, user_id)
);

-- A Likert rating (1-5) for one game by one user in a round
CREATE TABLE IF NOT EXISTS ratings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id      INTEGER NOT NULL REFERENCES selection_rounds(id) ON DELETE CASCADE,
    user_id       INTEGER NOT NULL,
    game_id       INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    score         INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
    UNIQUE (round_id, user_id, game_id)
);

CREATE INDEX IF NOT EXISTS idx_games_guild   ON games (guild_id);
CREATE INDEX IF NOT EXISTS idx_votes_guild   ON votes (guild_id);
CREATE INDEX IF NOT EXISTS idx_votes_game    ON votes (game_id);
CREATE INDEX IF NOT EXISTS idx_history_guild ON selection_history (guild_id);
CREATE INDEX IF NOT EXISTS idx_rounds_guild  ON selection_rounds (guild_id);
CREATE INDEX IF NOT EXISTS idx_part_round    ON round_participants (round_id);
CREATE INDEX IF NOT EXISTS idx_ratings_round ON ratings (round_id);
"""


class Database:
    """Thin wrapper around SQLite for the game roulette bot."""

    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        log.info("Database ready at %s", path)

    # ------------------------------------------------------------------
    # Games
    # ------------------------------------------------------------------
    def add_game(self, guild_id: int, name: str, added_by: str = "") -> Optional[int]:
        """Add a game. Returns the game id, or None if it already exists."""
        name = name.strip()
        try:
            cur = self._conn.execute(
                "INSERT INTO games (guild_id, name, added_by) VALUES (?, ?, ?)",
                (guild_id, name, added_by),
            )
            self._conn.commit()
            return cur.lastrowid
        except sqlite3.IntegrityError:
            return None

    def remove_game(self, guild_id: int, name: str) -> bool:
        """Remove a game by name. Returns True if a row was deleted."""
        cur = self._conn.execute(
            "DELETE FROM games WHERE guild_id = ? AND name = ?",
            (guild_id, name),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def get_game(self, guild_id: int, name: str) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM games WHERE guild_id = ? AND name = ?",
            (guild_id, name),
        ).fetchone()

    def get_game_by_id(self, guild_id: int, game_id: int) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM games WHERE guild_id = ? AND id = ?",
            (guild_id, game_id),
        ).fetchone()

    def list_games(self, guild_id: int) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM games WHERE guild_id = ? ORDER BY name COLLATE NOCASE",
            (guild_id,),
        ).fetchall()

    def rename_game(self, guild_id: int, old_name: str, new_name: str) -> bool:
        """Rename a game. Returns True on success."""
        try:
            self._conn.execute(
                "UPDATE games SET name = ? WHERE guild_id = ? AND name = ?",
                (new_name, guild_id, old_name),
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    # ------------------------------------------------------------------
    # Votes
    # ------------------------------------------------------------------
    def cast_vote(self, guild_id: int, game_id: int, user_id: int) -> bool:
        """Cast a vote. Returns True if the vote was new, False if already voted."""
        try:
            self._conn.execute(
                "INSERT INTO votes (guild_id, game_id, user_id) VALUES (?, ?, ?)",
                (guild_id, game_id, user_id),
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def remove_vote(self, guild_id: int, game_id: int, user_id: int) -> bool:
        cur = self._conn.execute(
            "DELETE FROM votes WHERE guild_id = ? AND game_id = ? AND user_id = ?",
            (guild_id, game_id, user_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def has_voted(self, guild_id: int, game_id: int, user_id: int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM votes WHERE guild_id = ? AND game_id = ? AND user_id = ?",
            (guild_id, game_id, user_id),
        ).fetchone()
        return row is not None

    def get_votes_for_game(self, guild_id: int, game_id: int) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT v.*, g.name AS game_name FROM votes v "
            "JOIN games g ON v.game_id = g.id "
            "WHERE v.guild_id = ? AND v.game_id = ?",
            (guild_id, game_id),
        ).fetchall()

    def get_all_votes(self, guild_id: int) -> list[sqlite3.Row]:
        """Return every vote joined with its game name for a guild."""
        return self._conn.execute(
            "SELECT v.*, g.name AS game_name FROM votes v "
            "JOIN games g ON v.game_id = g.id "
            "WHERE v.guild_id = ? ORDER BY g.name COLLATE NOCASE",
            (guild_id,),
        ).fetchall()

    def get_vote_counts(self, guild_id: int) -> dict[str, int]:
        """Return {game_name: vote_count} for all games in a guild."""
        rows = self._conn.execute(
            "SELECT g.name, COUNT(v.id) AS cnt FROM games g "
            "LEFT JOIN votes v ON g.id = v.game_id AND v.guild_id = g.guild_id "
            "WHERE g.guild_id = ? GROUP BY g.id ORDER BY g.name COLLATE NOCASE",
            (guild_id,),
        ).fetchall()
        return {row["name"]: row["cnt"] for row in rows}

    def reset_votes(self, guild_id: int) -> int:
        """Delete all votes for a guild. Returns number of rows deleted."""
        cur = self._conn.execute("DELETE FROM votes WHERE guild_id = ?", (guild_id,))
        self._conn.commit()
        return cur.rowcount

    # ------------------------------------------------------------------
    # History
    # ------------------------------------------------------------------
    def record_selection(self, guild_id: int, game_id: int, game_name: str, winner_user: str = "") -> None:
        self._conn.execute(
            "INSERT INTO selection_history (guild_id, game_id, game_name, winner_user) "
            "VALUES (?, ?, ?, ?)",
            (guild_id, game_id, game_name, winner_user),
        )
        self._conn.commit()

    def get_history(self, guild_id: int, limit: int = 20) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM selection_history WHERE guild_id = ? "
            "ORDER BY created_at DESC LIMIT ?",
            (guild_id, limit),
        ).fetchall()

    # ------------------------------------------------------------------
    # Selection rounds (Likert-scale voting)
    # ------------------------------------------------------------------
    def create_round(self, guild_id: int, channel_id: int, started_by: str) -> int:
        cur = self._conn.execute(
            "INSERT INTO selection_rounds (guild_id, channel_id, started_by) VALUES (?, ?, ?)",
            (guild_id, channel_id, started_by),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_round(self, round_id: int) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM selection_rounds WHERE id = ?", (round_id,)
        ).fetchone()

    def add_participant(self, round_id: int, user_id: int) -> None:
        try:
            self._conn.execute(
                "INSERT INTO round_participants (round_id, user_id) VALUES (?, ?)",
                (round_id, user_id),
            )
            self._conn.commit()
        except sqlite3.IntegrityError:
            pass  # already a participant

    def get_participants(self, round_id: int) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM round_participants WHERE round_id = ?", (round_id,)
        ).fetchall()

    def mark_responded(self, round_id: int, user_id: int) -> None:
        self._conn.execute(
            "UPDATE round_participants SET responded = 1 WHERE round_id = ? AND user_id = ?",
            (round_id, user_id),
        )
        self._conn.commit()

    def has_responded(self, round_id: int, user_id: int) -> bool:
        """Check if a participant has already responded to the round."""
        row = self._conn.execute(
            "SELECT responded FROM round_participants WHERE round_id = ? AND user_id = ?",
            (round_id, user_id),
        ).fetchone()
        return row is not None and row["responded"] == 1

    def all_responded(self, round_id: int) -> bool:
        row = self._conn.execute(
            "SELECT COUNT(*) AS total, SUM(responded) AS done "
            "FROM round_participants WHERE round_id = ?",
            (round_id,),
        ).fetchone()
        return row["total"] > 0 and row["done"] == row["total"]

    def set_rating(self, round_id: int, user_id: int, game_id: int, score: int) -> None:
        """Insert or update a Likert rating (1-5)."""
        self._conn.execute(
            "INSERT INTO ratings (round_id, user_id, game_id, score) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (round_id, user_id, game_id) DO UPDATE SET score = excluded.score",
            (round_id, user_id, game_id, score),
        )
        self._conn.commit()

    def get_round_ratings(self, round_id: int) -> list[sqlite3.Row]:
        """All ratings in a round, joined with game name."""
        return self._conn.execute(
            "SELECT r.*, g.name AS game_name FROM ratings r "
            "JOIN games g ON r.game_id = g.id "
            "WHERE r.round_id = ? ORDER BY g.name COLLATE NOCASE",
            (round_id,),
        ).fetchall()

    def get_user_ratings(self, round_id: int, user_id: int) -> dict[int, int]:
        """Return {game_id: score} for a specific user in a round."""
        rows = self._conn.execute(
            "SELECT game_id, score FROM ratings WHERE round_id = ? AND user_id = ?",
            (round_id, user_id),
        ).fetchall()
        return {row["game_id"]: row["score"] for row in rows}

    def get_round_score_totals(self, round_id: int) -> dict[str, int]:
        """Return {game_name: total_score} summing Likert scores across users."""
        rows = self._conn.execute(
            "SELECT g.name, COALESCE(SUM(r.score), 0) AS total FROM games g "
            "LEFT JOIN ratings r ON g.id = r.game_id AND r.round_id = ? "
            "WHERE g.guild_id = (SELECT guild_id FROM selection_rounds WHERE id = ?) "
            "GROUP BY g.id ORDER BY g.name COLLATE NOCASE",
            (round_id, round_id),
        ).fetchall()
        return {row["name"]: row["total"] for row in rows}

    def complete_round(self, round_id: int, winner_name: str) -> None:
        self._conn.execute(
            "UPDATE selection_rounds SET status = 'complete', winner_name = ?, "
            "completed_at = datetime('now') WHERE id = ?",
            (winner_name, round_id),
        )
        self._conn.commit()

    def cancel_round(self, round_id: int) -> None:
        self._conn.execute(
            "UPDATE selection_rounds SET status = 'cancelled' WHERE id = ?",
            (round_id,),
        )
        self._conn.commit()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def close(self) -> None:
        self._conn.close()
