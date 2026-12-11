# Weighted Random Selection System for Game Voting

## Overview
Instead of a traditional roulette wheel, we'll implement a weighted random selection system based on vote counts. This approach provides more nuanced results while maintaining fairness.

## System Design

### Core Algorithm
1. **Vote Collection**: Gather all votes from users
2. **Weight Calculation**: Assign weights to games based on vote counts
3. **Selection Process**: Use weighted random selection to choose a game
4. **Edge Case Handling**: Special handling when all users select the same top game

### Implementation Details

#### 1. Vote Collection and Weight Assignment
```python
# Example vote structure
votes = {
    "Game A": 5,
    "Game B": 3,
    "Game C": 2
}

# Weight calculation
total_votes = sum(votes.values())
weights = {game: count/total_votes for game, count in votes.items()}
```

#### 2. Weighted Random Selection
```python
import random

def weighted_random_selection(games_and_weights):
    """Select a game based on weighted probabilities"""
    games = list(games_and_weights.keys())
    weights = list(games_and_weights.values())
    return random.choices(games, weights=weights)[0]
```

#### 3. Edge Case Handling
```python
def select_game_with_edge_cases(votes):
    # Check if all users selected the same top game
    if len(set(votes.values())) == 1 and len(votes) > 1:
        # All games have equal votes - return first game
        return list(votes.keys())[0]
    
    # Otherwise, use weighted selection
    total_votes = sum(votes.values())
    weights = {game: count/total_votes for game, count in votes.items()}
    return weighted_random_selection(weights)
```

## Advantages of Weighted Selection

1. **Fairness**: Games with more votes have higher probability of selection
2. **Nuanced Results**: Provides more sophisticated outcomes than simple tie-breaking
3. **Scalability**: Works well with any number of games and voters
4. **Predictability**: Clear relationship between votes and selection probability

## Implementation Steps

1. **Initialize Game List**: Store games in persistent storage
2. **Voting Interface**: Create commands for users to vote
3. **Vote Tracking**: Maintain vote counts for each game
4. **Selection Logic**: Implement weighted random selection
5. **Result Display**: Show selected game with vote breakdown

## Example Workflow

1. Users rate games on a 1–5 Likert scale (private ephemeral survey)
2. System sums scores per game across all participants
3. If all games have equal scores, pure roulette (uniform random)
4. Otherwise, perform weighted random selection
5. Edit the original survey message to announce the winner (no score breakdown shown)

This approach provides a more sophisticated and fair selection mechanism compared to a simple roulette wheel while maintaining the core functionality of helping users decide when no one wants to pick.