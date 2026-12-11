#!/bin/bash
# =============================================================================
# Game Roulette — Proxmox LXC Setup (Auto)
# =============================================================================
# Run this ON THE PROXMOX HOST. It auto-detects everything it can and only
# asks for the Discord token.
#
# Usage:
#   chmod +x lxc-setup.sh
#   sudo ./lxc-setup.sh
#
# Optional: pass the token as an argument to skip the prompt:
#   sudo ./lxc-setup.sh "MTA2MjI0..."
# =============================================================================

set -euo pipefail

# --- Defaults ---
HOSTNAME="game-roulette"
MEMORY=512
CORES=1
DISK_SIZE=4
REPO_URL="https://github.com/jonathanlo411/game-roulette.git"

# --- Auto-detect next available CTID ---
echo "============================================"
echo "  Game Roulette — Proxmox LXC Setup"
echo "============================================"
echo ""

# Find next available CTID by checking all existing VMs/CTs
EXISTING_IDS=$(pct list 2>/dev/null | awk 'NR>1 {print $1}')
EXISTING_IDS="$EXISTING_IDS
$(qm list 2>/dev/null | awk 'NR>1 {print $1}')"

CTID=100
while echo "$EXISTING_IDS" | grep -q "^${CTID}$"; do
    ((CTID++))
done
echo "  Auto-selected CTID: ${CTID}"

# --- Auto-detect or download Ubuntu template ---
# pct template list output looks like:
#   CTID  TEMPLATE  SIZE  CREATED
#   90    local:vztmpl/ubuntu-22.04-...  1.2G  2024-01-01
TEMPLATE=$(pct template list 2>/dev/null | grep -i "ubuntu" | head -1 | awk '{print $2}' || true)
if [ -z "$TEMPLATE" ]; then
    # Also check if the file exists on disk but isn't registered
    TEMPLATE_FILE=$(ls /var/lib/vz/template/root/ubuntu-22.04* 2>/dev/null | head -1 || true)
    if [ -n "$TEMPLATE_FILE" ]; then
        TEMPLATE="local:vztmpl/$(basename "$TEMPLATE_FILE")"
    fi
fi
if [ -z "$TEMPLATE" ]; then
    echo "  No LXC template found. Downloading Ubuntu 22.04 template..."
    TEMPLATE_DIR="/var/lib/vz/template/root"
    mkdir -p "$TEMPLATE_DIR"
    TEMPLATE_FILE="ubuntu-22.04-standard_22.04.xz"
    wget -q --show-progress \
        "http://download.proxmox.com/images/vztmpl/${TEMPLATE_FILE}" \
        -O "${TEMPLATE_DIR}/${TEMPLATE_FILE}"
    chmod 644 "${TEMPLATE_DIR}/${TEMPLATE_FILE}"
    TEMPLATE="local:vztmpl/${TEMPLATE_FILE}"
    echo "  Template downloaded: ${TEMPLATE}"
else
    echo "  Auto-detected template: ${TEMPLATE}"
fi

# --- Discord token (only required input) ---
if [ -n "${1:-}" ]; then
    DISCORD_TOKEN="$1"
    echo "  Discord token: provided via argument"
else
    echo ""
    read -rsp "  Discord bot token (input hidden): " DISCORD_TOKEN
    echo ""
fi
if [ -z "$DISCORD_TOKEN" ]; then
    echo "  ERROR: Discord token is required."
    exit 1
fi

# --- Summary ---
echo ""
echo "  --------------------------------------------"
echo "  CTID:          ${CTID}"
echo "  Hostname:      ${HOSTNAME}"
echo "  Template:      ${TEMPLATE}"
echo "  Network:       DHCP"
echo "  Memory:        ${MEMORY} MB"
echo "  Cores:         ${CORES}"
echo "  Disk:          ${DISK_SIZE} GB"
echo "  Repo:          ${REPO_URL}"
echo "  Discord Token: ${DISCORD_TOKEN:0:10}..."
echo "  --------------------------------------------"
echo ""
read -rp "  Proceed? [Y/n]: " confirm
if [[ "$confirm" == "n" || "$confirm" == "N" ]]; then
    echo "  Aborted."
    exit 0
fi

# --- Step 1: Create LXC ---
echo ""
echo "  [1/5] Creating LXC container ${CTID}..."
pct create "$CTID" "$TEMPLATE" \
    --hostname "$HOSTNAME" \
    --memory "$MEMORY" \
    --cores "$CORES" \
    --rootfs "local:${DISK_SIZE}" \
    --net0 "name=eth0,ip=dhcp" \
    --features nesting=1 \
    --onboot 1
echo "  Done."

# --- Step 2: Start LXC ---
echo ""
echo "  [2/5] Starting LXC container..."
pct start "$CTID"
sleep 5
echo "  Done."

# --- Step 3: Install Docker inside LXC ---
echo ""
echo "  [3/5] Installing Docker inside LXC (takes a few minutes)..."

pct exec "$CTID" -- bash -c '
    set -euo pipefail
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq ca-certificates curl gnupg git >/dev/null
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
    apt-get update -qq
    apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin >/dev/null
    systemctl enable docker
    systemctl start docker
'
echo "  Done."

# --- Step 4: Clone repo and configure ---
echo ""
echo "  [4/5] Cloning repo and configuring bot..."

pct exec "$CTID" -- bash -c "
    set -euo pipefail
    mkdir -p /opt/game-roulette
    cd /opt/game-roulette
    git clone ${REPO_URL} . 2>/dev/null || true
    cat > .env <<ENVEOF
DISCORD_TOKEN=${DISCORD_TOKEN}
ENVEOF
    chmod 600 .env
"
echo "  Done."

# --- Step 5: Start the bot ---
echo ""
echo "  [5/5] Pulling image and starting the bot..."

pct exec "$CTID" -- bash -c '
    set -euo pipefail
    cd /opt/game-roulette
    docker compose pull
    docker compose up -d
'
echo "  Done."

# --- Verify ---
echo ""
sleep 3
if pct exec "$CTID" -- docker compose -f /opt/game-roulette/docker-compose.yml ps 2>/dev/null | grep -q "Up"; then
    echo "  ✓ Bot container is running."
else
    echo "  ⚠ Container may still be starting. Check logs:"
    echo "    pct exec ${CTID} -- docker compose -f /opt/game-roulette/docker-compose.yml logs -f"
fi

# --- Done ---
echo ""
echo "============================================"
echo "  Setup Complete!"
echo "============================================"
echo ""
echo "  Container:  LXC ${CTID} (${HOSTNAME})"
echo ""
echo "  Useful commands (run on Proxmox host):"
echo "    pct exec ${CTID} -- docker compose -f /opt/game-roulette/docker-compose.yml logs -f"
echo "    pct exec ${CTID} -- docker compose -f /opt/game-roulette/docker-compose.yml down"
echo "    pct exec ${CTID} -- docker compose -f /opt/game-roulette/docker-compose.yml up -d"
echo ""
echo "  To update the bot (pulls latest image from GHCR):"
echo "    pct exec ${CTID} -- bash -c 'cd /opt/game-roulette && docker compose pull && docker compose up -d'"
echo ""
echo "  Verify the bot is online in Discord."
echo "============================================"
