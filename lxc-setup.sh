#!/bin/bash
# =============================================================================
# Game Roulette — Proxmox LXC Setup Script
# =============================================================================
# Run this ON THE PROXMOX HOST (not inside the container).
# It will prompt for required info, then create the LXC, install Docker,
# clone the repo, and start the bot.
#
# Usage:
#   chmod +x lxc-setup.sh
#   sudo ./lxc-setup.sh
# =============================================================================

set -euo pipefail

# --- Defaults (can be overridden by prompts) ---
CTID=200
HOSTNAME="game-roulette"
TEMPLATE="local:vztmpl/ubuntu-22.04-x86_64-20240101.tar.zst"
MEMORY=512
CORES=1
DISK_SIZE=4
REPO_URL="https://github.com/jonathanlo411/game-roulette.git"

# --- Prompt for required info ---
echo "============================================"
echo "  Game Roulette — Proxmox LXC Setup"
echo "============================================"
echo ""

# Container ID
read -rp "Container ID (CTID) [${CTID}]: " input
CTID="${input:-$CTID}"

# Hostname
read -rp "Hostname [${HOSTNAME}]: " input
HOSTNAME="${input:-$HOSTNAME}"

# Template
read -rp "LXC template path [${TEMPLATE}]: " input
TEMPLATE="${input:-$TEMPLATE}"

# Network config
read -rp "Static IP address (e.g. 192.168.1.100) [none]: " IP_ADDR
read -rp "Gateway (e.g. 192.168.1.1) [192.168.1.1]: " GATEWAY
GATEWAY="${GATEWAY:-192.168.1.1}"
read -rp "Netmask (e.g. 24) [24]: " NETMASK
NETMASK="${NETMASK:-24}"
read -rp "DNS (e.g. 1.1.1.1) [1.1.1.1]: " DNS
DNS="${DNS:-1.1.1.1}"

# Discord token
echo ""
read -rsp "Discord bot token (input hidden): " DISCORD_TOKEN
echo ""
if [ -z "$DISCORD_TOKEN" ]; then
    echo "ERROR: Discord token is required."
    exit 1
fi

# Memory / cores / disk
read -rp "Memory in MB [${MEMORY}]: " input
MEMORY="${input:-$MEMORY}"
read -rp "CPU cores [${CORES}]: " input
CORES="${input:-$CORES}"
read -rp "Disk size in GB [${DISK_SIZE}]: " input
DISK_SIZE="${input:-$DISK_SIZE}"

# Repo URL
read -rp "Git repo URL [${REPO_URL}]: " input
REPO_URL="${input:-$REPO_URL}"

# --- Summary ---
echo ""
echo "============================================"
echo "  Configuration Summary"
echo "============================================"
echo "  CTID:          ${CTID}"
echo "  Hostname:      ${HOSTNAME}"
echo "  Template:      ${TEMPLATE}"
echo "  IP:            ${IP_ADDR:-dhcp}"
echo "  Memory:        ${MEMORY} MB"
echo "  Cores:         ${CORES}"
echo "  Disk:          ${DISK_SIZE} GB"
echo "  Repo:          ${REPO_URL}"
echo "  Discord Token: ${DISCORD_TOKEN:0:10}..."
echo "============================================"
echo ""
read -rp "Proceed? [y/N]: " confirm
if [[ "$confirm" != "y" && "$confirm" != "Y" ]]; then
    echo "Aborted."
    exit 0
fi

# --- Step 1: Create LXC ---
echo ""
echo "[1/5] Creating LXC container ${CTID}..."

# Build network config
if [ -n "$IP_ADDR" ]; then
    NET_CONFIG="ip=${IP_ADDR}/${NETMASK} gw=${GATEWAY} name=eth0"
    DNS_CONFIG="nameserver=${DNS}"
else
    NET_CONFIG="ip=dhcp name=eth0"
    DNS_CONFIG=""
fi

pct create "$CTID" "$TEMPLATE" \
    --hostname "$HOSTNAME" \
    --memory "$MEMORY" \
    --cores "$CORES" \
    --rootfs "local:${DISK_SIZE}" \
    --net0 "$NET_CONFIG" \
    --features nesting=1 \
    --onboot 1

# Set DNS if static IP
if [ -n "$DNS_CONFIG" ]; then
    pct push "$CTID" /etc/resolv.conf /dev/stdin <<EOF
nameserver ${DNS}
EOF
fi

echo "  LXC created."

# --- Step 2: Start LXC ---
echo ""
echo "[2/5] Starting LXC container..."
pct start "$CTID"
sleep 5
echo "  LXC started."

# --- Step 3: Install Docker inside LXC ---
echo ""
echo "[3/5] Installing Docker inside LXC (this takes a few minutes)..."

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
    echo "Docker installed and running."
'

echo "  Docker installed."

# --- Step 4: Clone repo and configure ---
echo ""
echo "[4/5] Cloning repo and configuring bot..."

pct exec "$CTID" -- bash -c "
    set -euo pipefail
    mkdir -p /opt/game-roulette
    cd /opt/game-roulette
    git clone ${REPO_URL} . 2>/dev/null || true
    # Create .env with the Discord token
    cat > .env <<ENVEOF
DISCORD_TOKEN=${DISCORD_TOKEN}
ENVEOF
    chmod 600 .env
    echo 'Repo cloned and .env created.'
"

echo "  Repo configured."

# --- Step 5: Start the bot ---
echo ""
echo "[5/5] Starting the bot..."

pct exec "$CTID" -- bash -c '
    set -euo pipefail
    cd /opt/game-roulette
    docker compose pull
    docker compose up -d
    echo "Bot container started."
'

# --- Done ---
echo ""
echo "============================================"
echo "  Setup Complete!"
echo "============================================"
echo ""
echo "  Container:  LXC ${CTID} (${HOSTNAME})"
echo "  IP:         ${IP_ADDR:-dhcp}"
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
