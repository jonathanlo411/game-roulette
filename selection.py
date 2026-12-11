"""
Weighted random selection engine.

Given a mapping of game names to vote counts, picks a winner using
weighted random selection. Games with more votes have a higher
probability of being chosen. When all games have equal votes, a
uniform random pick is made (true roulette).
"""

import random
import logging
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger("game-roulette.selection")


@dataclass
class SelectionResult:
    """Outcome of a selection run."""
    winner: str
    votes: dict[str, int]
    total_votes: int
    was_tie: bool
    probabilities: dict[str, float]


class SelectionEngine:
    """Performs weighted random selection over a set of games."""

    def select(self, votes: dict[str, int]) -> Optional[SelectionResult]:
        """
        Pick a winner from the given vote mapping.

        Args:
            votes: {game_name: vote_count}. Games with 0 votes are
                   included but have zero weight (they can't win).

        Returns:
            A SelectionResult, or None if there are no games or no votes.
        """
        if not votes:
            return None

        # Filter out games with zero votes — they can't win
        active = {g: v for g, v in votes.items() if v > 0}
        if not active:
            return None

        total = sum(active.values())
        if total == 0:
            return None

        # Check for a tie: all active games have the same vote count
        counts = set(active.values())
        is_tie = len(counts) == 1

        # Compute probabilities
        probabilities = {g: v / total for g, v in active.items()}

        # Weighted random selection
        games = list(active.keys())
        weights = list(active.values())
        winner = random.choices(games, weights=weights, k=1)[0]

        log.info(
            "Selection: %d games, %d total votes, tie=%s, winner=%s",
            len(active), total, is_tie, winner,
        )

        return SelectionResult(
            winner=winner,
            votes=dict(votes),
            total_votes=total,
            was_tie=is_tie,
            probabilities=probabilities,
        )

    def spin_animation_frames(self, games: list[str], frames: int = 10) -> list[str]:
        """
        Generate a sequence of game names for a fake 'spinning' animation.
        Returns a list of `frames` random game names, ending with the
        actual weighted winner.
        """
        if not games:
            return []
        if len(games) == 1:
            return [games[0]] * frames

        # Build a weighted pool for the final pick
        # (caller should pass the actual votes; here we just randomize)
        spin = [random.choice(games) for _ in range(frames - 1)]
        # The last frame is the real winner — caller appends it
        return spin
