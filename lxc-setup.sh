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

# --- Auto-detect storage for rootfs ---
# Need a storage that supports container directories (lvmthin, lvm, or dir with mountpoint)
ROOTFS_STORAGE=$(pvesm status 2>/dev/null | awk 'NR>1 && $4=="lvmthin" {print $1; exit}')
if [ -z "$ROOTFS_STORAGE" ]; then
    ROOTFS_STORAGE=$(pvesm status 2>/dev/null | awk 'NR>1 && $4=="lvm" {print $1; exit}')
fi
if [ -z "$ROOTFS_STORAGE" ]; then
    ROOTFS_STORAGE=$(pvesm status 2>/dev/null | awk 'NR>1 && $4=="dir" && $5=="1" {print $1; exit}')
fi
if [ -z "$ROOTFS_STORAGE" ]; then
    ROOTFS_STORAGE="local-lvm"
fi
echo "  Rootfs storage: ${ROOTFS_STORAGE}"

# --- Auto-detect or download Ubuntu template ---
echo "  Checking for Ubuntu template..."

# Check if already downloaded (pveam downloads to /var/lib/vz/template/cache/)
TEMPLATE_NAME=""
for f in /var/lib/vz/template/cache/ubuntu-*.tar.zst /var/lib/vz/template/root/ubuntu-*.tar.zst; do
    if [ -s "$f" ]; then
        TEMPLATE_NAME=$(basename "$f")
        break
    fi
done

if [ -z "$TEMPLATE_NAME" ]; then
    pveam update &>/dev/null
    TEMPLATE_NAME=$(pveam available 2>/dev/null | grep -i "ubuntu-24.04" | head -1 | awk '{print $2}' || true)
    if [ -z "$TEMPLATE_NAME" ]; then
        TEMPLATE_NAME=$(pveam available 2>/dev/null | grep -i "ubuntu" | head -1 | awk '{print $2}' || true)
    fi
    if [ -z "$TEMPLATE_NAME" ]; then
        echo "  ERROR: No Ubuntu template available via pveam."
        exit 1
    fi
    echo "  Downloading ${TEMPLATE_NAME} (takes a few minutes)..."
    pveam download "local" "$TEMPLATE_NAME"
    if [ ! -s "/var/lib/vz/template/cache/${TEMPLATE_NAME}" ]; then
        echo "  ERROR: Template download failed."
        exit 1
    fi
    echo "  Template downloaded: $(du -h "/var/lib/vz/template/cache/${TEMPLATE_NAME}" | cut -f1)"
fi

# Template path for pct create (check cache first, then root)
if [ -s "/var/lib/vz/template/cache/${TEMPLATE_NAME}" ]; then
    TEMPLATE="local:vztmpl/${TEMPLATE_NAME}"
elif [ -s "/var/lib/vz/template/root/${TEMPLATE_NAME}" ]; then
    TEMPLATE="local:vztmpl/${TEMPLATE_NAME}"
else
    echo "  ERROR: Template file not found after download."
    exit 1
fi
echo "  Template: ${TEMPLATE}"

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
echo "  Rootfs:        ${ROOTFS_STORAGE}:${DISK_SIZE}"
echo "  Network:       DHCP"
echo "  Memory:        ${MEMORY} MB"
echo "  Cores:         ${CORES}"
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
    --rootfs "${ROOTFS_STORAGE}:${DISK_SIZE}" \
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
    apt-get install -y -qq ca-certificates curl git >/dev/null
    # Official Docker install script (handles repo, GPG, all packages)
    curl -fsSL https://get.docker.com | sh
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
