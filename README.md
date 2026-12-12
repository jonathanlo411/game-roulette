# 🎮 Game Roulette Discord Bot

A Discord bot that helps groups decide which game to play. Users add games, then start a **selection round** where each participant gets a private (ephemeral) Likert-scale survey (1–5) in-channel for how much they want to play each game. Once everyone responds, the bot announces the winner **publicly in chat** by editing the original message.

## How It Works

### Quick Flow (Selection Round)
1. **Add games** to the list with `/add-game`
2. **Start a selection round** with `/start-selection`
3. A single public message appears with a **Start Survey** button
4. Each participant clicks the button to receive a **private (ephemeral) survey** in-channel: rate each game 1–5
5. Once **everyone responds**, the bot edits the original message to announce the winner
6. Games with higher total scores have a higher chance of winning (weighted roulette)

### Alternative: Manual Voting
You can also use the simpler vote-and-spin flow:
1. `/vote <game>` to cast votes
2. `/spin` to pick a winner via weighted roulette

## Commands

### Game Management
| Command | Description |
|---------|-------------|
| `/add-game <game>` | Add a game to the list |
| `/remove-game <game>` | Remove a game from the list |
| `/rename-game <old> <new>` | Rename a game |
| `/list-games` | Show all games |
| `/clear-games` | Remove all games (admin only) |

### Selection Round (Recommended)
| Command | Description |
|---------|-------------|
| `/start-selection` | Start a Likert-scale voting round. Participants get a private in-channel survey. |

**Options:**
- `participants`: Comma-separated user IDs (e.g., `123456789,987654321`). If omitted, everyone in the channel is invited.
- `games`: Comma-separated game names (e.g., `Minecraft,Zelda`). If omitted, all games in the list are used.

### Manual Voting
| Command | Description |
|---------|-------------|
| `/vote <game>` | Vote for a game |
| `/unvote <game>` | Remove your vote |
| `/votes` | Show all current votes with a bar chart |
| `/reset-votes` | Reset all votes (admin only) |
| `/spin` | Spin the roulette to pick a winner! |
| `/history` | Show recent selections |

## Setup

### 1. Create a Discord Application

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications)
2. Click **New Application** and give it a name (e.g., "Game Roulette")
3. Go to the **Bot** tab:
   - Click **Reset Token** and copy the token
   - **Disable** "Public Bot" (optional, for private use)
   - Under **Privileged Gateway Intents**, you do NOT need any enabled (we only use slash commands)
4. Go to the **OAuth2** tab:
   - Under **URL Generator**, check: `bot` and `applications.commands`
   - Under **Bot Permissions**, check: `Send Messages`, `Embed Links`, `Use Slash Commands`
   - Copy the generated URL and open it in your browser to invite the bot to your server

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Set Your Token

**Windows:**
```cmd
set DISCORD_TOKEN=your-token-here
```

**Linux/Mac:**
```bash
export DISCORD_TOKEN=your-token-here
```

Or create a `.env` file (not required, but convenient).

### 4. Run the Bot

```bash
python bot.py
```

You should see:
```
INFO  game-roulette.db        Database ready at games.db
INFO  game-roulette           Synced 13 slash command(s)
INFO  game-roulette           Logged in as GameRoulette#1234 (ID: ...)
```

## Project Structure

```
game-roulutte/
├── bot.py              # Main entry point
├── database.py         # SQLite persistence layer (games, votes, rounds, ratings)
├── selection.py        # Weighted random selection engine
├── rounds.py           # Selection round orchestration (ephemeral surveys, Likert views)
├── requirements.txt    # Python dependencies
├── cogs/
│   ├── __init__.py
│   ├── games.py        # /add-game, /remove-game, /rename-game, /list-games, /clear-games
│   ├── voting.py       # /vote, /unvote, /votes, /reset-votes
│   ├── roulette.py     # /spin, /history
│   └── selection.py    # /start-selection (Likert-scale round)
├── tests/
│   └── test_bot.py     # Unit tests (51 tests)
├── weighted_selection_system.md   # Design doc
└── discord_game_selection_comparison.md  # Bot vs Slash Commands comparison
```

## Running Tests

```bash
python -m pytest tests/ -v
```

## Design Decisions

- **discord.py** with slash commands (not prefix commands) — modern, discoverable, no message content intent needed
- **SQLite** for persistence — zero-config, single file, perfect for a small bot
- **Weighted random selection** — games with higher total scores have proportionally higher win probability
- **Per-guild isolation** — each Discord server has its own independent game list and votes
- **Cascading deletes** — removing a game automatically removes its votes and ratings
- **Private ephemeral surveys** — participants rate games privately (1–5 Likert scale) via interactive buttons, visible only to them
- **In-place winner announcement** — the original survey message is edited to show the winner (no extra messages)
- **Ephemeral cleanup** — private survey messages are deleted once the round completes

## CI / CD

GitHub Actions (`.github/workflows/ci.yml`):

- **Every push / PR** — runs the full unit test suite (pytest)
- **Push to `main`** — builds the Docker image and pushes it to GitHub Container Registry (`ghcr.io/jonathanlo411/game-roulette:latest`)

No secrets needed beyond the default `GITHUB_TOKEN` (auto-provided for GHCR push).

## Deployment (Proxmox LXC)

The bot is designed to run as a Docker container inside a Proxmox LXC. No ports are exposed — the bot connects outbound to Discord's gateway. The Docker image is pre-built by CI and pulled from GHCR.

### One-shot setup

Run `lxc-setup.sh` on the Proxmox host. It auto-detects everything (CTID, bridge, storage, template) and only asks for the Discord token:

```bash
chmod +x lxc-setup.sh
./lxc-setup.sh
# or pass the token directly:
./lxc-setup.sh "MTA2MjI0..."
```

The script will:
1. Auto-detect a free CTID, network bridge, rootfs storage, and Ubuntu template
2. Create the LXC container (Ubuntu 24.04, nesting enabled for Docker)
3. Install Docker inside the container
4. Clone the repo and write `.env` with your Discord token
5. Start the bot with `docker compose up -d`

### Updating the bot

To update to the latest version (pulls new image from GHCR, updates repo):

```bash
./lxc-setup.sh --update
```

If the script detects an existing LXC (by hostname `game-roulette`), it will offer to update in place automatically.

### Fresh reinstall

To destroy and recreate the LXC from scratch (deletes all data):

```bash
./lxc-setup.sh --fresh "TOKEN"
```

### Manual setup

If you prefer to do it step by step:

```bash
# 1. Create LXC (nesting required for Docker)
pct create 200 local:vztmpl/ubuntu-22.04-x86_64-20240101.tar.zst \
    --hostname game-roulette --memory 512 --cores 1 \
    --rootfs local:4 --net0 ip=192.168.1.100/24 gw=192.168.1.1 \
    --features nesting=1 --onboot 1
pct start 200

# 2. Install Docker inside
pct exec 200 -- bash -c '
    apt-get update && apt-get install -y ca-certificates curl git
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
    echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian jammy stable" > /etc/apt/sources.list.d/docker.list
    apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
    systemctl enable docker
'

# 3. Clone and configure
pct exec 200 -- bash -c '
    mkdir -p /opt/game-roulette && cd /opt/game-roulette
    git clone https://github.com/jonathanlo411/game-roulette.git .
    echo "DISCORD_TOKEN=your-token-here" > .env
'

# 4. Start
pct exec 200 -- bash -c 'cd /opt/game-roulette && docker compose up -d'
```

### Managing the bot

```bash
# View logs
pct exec 107 -- docker compose -f /opt/game-roulette/docker-compose.yml logs -f

# Stop
pct exec 107 -- docker compose -f /opt/game-roulette/docker-compose.yml down

# Start
pct exec 107 -- docker compose -f /opt/game-roulette/docker-compose.yml up -d

# Update (pull latest image from GHCR — CI builds it on push to main)
./lxc-setup.sh --update
```

### Data persistence

The SQLite database is stored at `/data/games.db` inside the container, backed by a Docker volume on the LXC filesystem. It survives container rebuilds and updates.
