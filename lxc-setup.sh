#!/bin/bash
# =============================================================================
# Game Roulette ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â Proxmox LXC Setup (Auto)
# =============================================================================
# Run this ON THE PROXMOX HOST. It auto-detects everything it can and only
# asks for the Discord token.
#
# Handles:
#   - Fresh install (creates LXC, installs Docker, deploys bot)
#   - Reinstall / redeploy (detects existing LXC, updates in place)
#   - Update only (pulls latest image, restarts container)
#
# Usage:
#   chmod +x lxc-setup.sh
#   ./lxc-setup.sh
#
# Optional: pass the token as an argument to skip the prompt:
#   ./lxc-setup.sh "MTA2MjI0..."
#
# Optional: force update-only mode (skips LXC creation):
#   ./lxc-setup.sh --update "TOKEN"
#
# Optional: force fresh install (destroys existing LXC if present):
#   ./lxc-setup.sh --fresh "TOKEN"
# =============================================================================

set -euo pipefail

# --- Defaults ---
HOSTNAME="game-roulette"
MEMORY=512
CORES=1
DISK_SIZE=4
REPO_URL="https://github.com/jonathanlo411/game-roulette.git"
APP_DIR="/opt/game-roulette"
CTID=""
MODE="auto"  # auto | fresh | update

# --- Parse arguments ---
DISCORD_TOKEN=""
MANUAL_CTID=""
args=("$@")
i=0
while [ $i -lt ${#args[@]} ]; do
    case "${args[$i]}" in
        --update) MODE="update" ;;
        --fresh)  MODE="fresh" ;;
        --ctid)
            i=$((i + 1))
            MANUAL_CTID="${args[$i]}"
            ;;
        *)        DISCORD_TOKEN="${args[$i]}" ;;
    esac
    i=$((i + 1))
done

echo "============================================"
echo "  Game Roulette ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â Proxmox LXC Setup"
echo "============================================"
echo ""

# --- Helper: find the LXC by hostname or name ---
find_ctid_by_hostname() {
    local hostname="$1"
    local ctid
    # pct list shows: VMID NAME ... Ã¢â‚¬â€ the NAME column may match our hostname
    ctid=$(pct list 2>/dev/null | awk -v h="$hostname" '$NF==h {print $1; exit}')
    if [ -z "$ctid" ]; then
        # Fallback: check each LXC's config for the hostname
        for id in $(pct list 2>/dev/null | awk 'NR>1 {print $1}'); do
            local h
            h=$(pct config "$id" 2>/dev/null | grep '^hostname:' | awk '{print $2}')
            if [ "$h" = "$hostname" ]; then
                ctid="$id"
                break
            fi
        done
    fi
    echo "$ctid"
}

# --- Helper: auto-detect bridge ---
detect_bridge() {
    local bridge
    # Check /etc/network/interfaces for a bridge
    bridge=$(grep -oP 'bridge\s+\K\S+' /etc/network/interfaces 2>/dev/null | head -1 || true)
    if [ -z "$bridge" ]; then
        # Fall back to ip link
        bridge=$(ip link show 2>/dev/null | grep -oP '^\d+:\s+\K\S+(?=:)' | grep '^vmbr' | head -1 || true)
    fi
    if [ -z "$bridge" ]; then
        bridge="vmbr0"
    fi
    echo "$bridge"
}

# --- Helper: auto-detect next available CTID ---
auto_detect_ctid() {
    local existing_ids
    existing_ids=$(pct list 2>/dev/null | awk 'NR>1 {print $1}')
    existing_ids="$existing_ids
$(qm list 2>/dev/null | awk 'NR>1 {print $1}')"

    local ctid=100
    while echo "$existing_ids" | grep -q "^${ctid}$"; do
        ((ctid++))
    done
    echo "$ctid"
}

# --- Helper: auto-detect storage for rootfs ---
detect_rootfs_storage() {
    local storage
    storage=$(pvesm status 2>/dev/null | awk 'NR>1 && $4=="lvmthin" {print $1; exit}')
    if [ -z "$storage" ]; then
        storage=$(pvesm status 2>/dev/null | awk 'NR>1 && $4=="lvm" {print $1; exit}')
    fi
    if [ -z "$storage" ]; then
        storage=$(pvesm status 2>/dev/null | awk 'NR>1 && $4=="dir" && $5=="1" {print $1; exit}')
    fi
    if [ -z "$storage" ]; then
        storage="local-lvm"
    fi
    echo "$storage"
}

# --- Helper: ensure Ubuntu template is available ---
ensure_template() {
    local template_name=""
    for f in /var/lib/vz/template/cache/ubuntu-*.tar.zst /var/lib/vz/template/root/ubuntu-*.tar.zst; do
        if [ -s "$f" ]; then
            template_name=$(basename "$f")
            break
        fi
    done

    if [ -z "$template_name" ]; then
        echo "  No Ubuntu template found. Downloading via pveam..."
        pveam update &>/dev/null
        template_name=$(pveam available 2>/dev/null | grep -i "ubuntu-24.04" | head -1 | awk '{print $2}' || true)
        if [ -z "$template_name" ]; then
            template_name=$(pveam available 2>/dev/null | grep -i "ubuntu" | head -1 | awk '{print $2}' || true)
        fi
        if [ -z "$template_name" ]; then
            echo "  ERROR: No Ubuntu template available via pveam."
            exit 1
        fi
        echo "  Downloading ${template_name} (takes a few minutes)..."
        pveam download "local" "$template_name"
        if [ ! -s "/var/lib/vz/template/cache/${template_name}" ]; then
            echo "  ERROR: Template download failed."
            exit 1
        fi
        echo "  Template downloaded: $(du -h "/var/lib/vz/template/cache/${template_name}" | cut -f1)"
    fi

    # Return the template reference
    if [ -s "/var/lib/vz/template/cache/${template_name}" ]; then
        echo "local:vztmpl/${template_name}"
    elif [ -s "/var/lib/vz/template/root/${template_name}" ]; then
        echo "local:vztmpl/${template_name}"
    else
        echo "  ERROR: Template file not found after download."
        exit 1
    fi
}

# --- Helper: install Docker inside LXC ---
install_docker() {
    local ctid="$1"
    pct exec "$ctid" -- bash -c '
        set -euo pipefail
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -qq
        apt-get install -y -qq ca-certificates curl git >/dev/null
        # Check if Docker is already installed
        if command -v docker &>/dev/null; then
            echo "  Docker already installed."
        else
            curl -fsSL https://get.docker.com | sh
        fi
        systemctl enable docker
        systemctl start docker
    '
}

# --- Helper: deploy app (clone repo, write .env, start) ---
deploy_app() {
    local ctid="$1"
    local token="$2"

    pct exec "$ctid" -- bash -c "
        set -euo pipefail
        mkdir -p ${APP_DIR}
        cd ${APP_DIR}
        # Clone or update repo
        if [ -d .git ]; then
            git fetch origin
            git reset --hard origin/main
            echo '  Repo updated to latest main.'
        else
            git clone ${REPO_URL} . 2>/dev/null
            echo '  Repo cloned.'
        fi
        # Write .env (preserve existing token if not provided)
        if [ -f .env ] && grep -q '^DISCORD_TOKEN=' .env; then
            # Update token if a new one was provided
            if [ -n '${token}' ]; then
                sed -i \"s/^DISCORD_TOKEN=.*/DISCORD_TOKEN=${token}/\" .env
            fi
        else
            cat > .env <<ENVEOF
DISCORD_TOKEN=${token}
ENVEOF
        fi
        chmod 600 .env
    "
}

# --- Helper: start/restart the bot container ---
start_bot() {
    local ctid="$1"
    pct exec "$ctid" -- bash -c '
        set -euo pipefail
        cd '"$APP_DIR"'
        # Ensure data directory exists and is writable by the container user (uid 1000)
        mkdir -p data
        chown 1000:1000 data
        docker compose pull
        docker compose up -d
    '
}

# --- Helper: verify bot is running ---
verify_bot() {
    local ctid="$1"
    sleep 3
    if pct exec "$ctid" -- docker compose -f "${APP_DIR}/docker-compose.yml" ps 2>/dev/null | grep -q "Up"; then
        echo "  ÃƒÂ¢Ã…â€œÃ¢â‚¬Å“ Bot container is running."
    else
        echo "  ÃƒÂ¢Ã…Â¡Ã‚Â  Container may still be starting. Check logs:"
        echo "    pct exec ${ctid} -- docker compose -f ${APP_DIR}/docker-compose.yml logs -f"
    fi
}

# =============================================================================
# MODE: UPDATE ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â just pull latest image and restart
# =============================================================================
if [ "$MODE" = "update" ]; then
    echo "  Mode: UPDATE (pull latest image, restart)"
    echo ""

    # Find existing CTID (use manual if provided)
    if [ -n "$MANUAL_CTID" ]; then
        CTID="$MANUAL_CTID"
        echo "  Using specified CTID: ${CTID}"
    else
        CTID=$(find_ctid_by_hostname "$HOSTNAME")
        if [ -z "$CTID" ]; then
            echo "  ERROR: No existing LXC found with hostname '${HOSTNAME}'."
            echo "  Use --ctid <ID> to specify the CTID manually."
            echo "  Run without --update to do a fresh install."
            exit 1
        fi
        echo "  Found existing LXC: CTID ${CTID}"
    fi
    echo ""

    # Ensure Docker is running
    pct exec "$CTID" -- systemctl start docker 2>/dev/null || true

    # Update repo and restart
    deploy_app "$CTID" "$DISCORD_TOKEN"
    echo "  Repo updated."

    start_bot "$CTID"
    echo "  Bot restarted."

    verify_bot "$CTID"

    echo ""
    echo "============================================"
    echo "  Update Complete!"
    echo "============================================"
    echo ""
    echo "  Container:  LXC ${CTID} (${HOSTNAME})"
    echo "  Logs:       pct exec ${CTID} -- docker compose -f ${APP_DIR}/docker-compose.yml logs -f"
    echo "============================================"
    exit 0
fi

# =============================================================================
# MODE: FRESH or AUTO ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â detect existing LXC and handle accordingly
# =============================================================================

# Check if an LXC with our hostname already exists
EXISTING_CTID=$(find_ctid_by_hostname "$HOSTNAME")

if [ -n "$EXISTING_CTID" ] && [ "$MODE" != "fresh" ]; then
    echo "  Found existing LXC: CTID ${EXISTING_CTID} (${HOSTNAME})"
    echo ""
    read -rp "  Update in place? [Y/n] (n = abort, use --fresh to destroy and recreate): " confirm
    if [[ "$confirm" == "n" || "$confirm" == "N" ]]; then
        echo "  Aborted. Use --fresh to destroy and recreate, or --update to just update."
        exit 0
    fi
    # Switch to update mode
    CTID="$EXISTING_CTID"
    echo ""
    pct exec "$CTID" -- systemctl start docker 2>/dev/null || true
    deploy_app "$CTID" "$DISCORD_TOKEN"
    echo "  Repo updated."
    start_bot "$CTID"
    echo "  Bot restarted."
    verify_bot "$CTID"
    echo ""
    echo "============================================"
    echo "  Update Complete!"
    echo "============================================"
    echo ""
    echo "  Container:  LXC ${CTID} (${HOSTNAME})"
    echo "  Logs:       pct exec ${CTID} -- docker compose -f ${APP_DIR}/docker-compose.yml logs -f"
    echo "============================================"
    exit 0
fi

if [ -n "$EXISTING_CTID" ] && [ "$MODE" = "fresh" ]; then
    echo "  Found existing LXC: CTID ${EXISTING_CTID} (${HOSTNAME})"
    echo "  Mode: FRESH ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â destroying existing container..."
    echo ""
    read -rp "  Destroy LXC ${EXISTING_CTID}? This will DELETE all data. [yes/N]: " confirm
    if [[ "$confirm" != "yes" ]]; then
        echo "  Aborted."
        exit 0
    fi
    pct stop "$EXISTING_CTID" 2>/dev/null || true
    pct destroy "$EXISTING_CTID"
    echo "  Destroyed LXC ${EXISTING_CTID}."
    echo ""
fi

# --- Fresh install path ---

# Auto-detect CTID
CTID=$(auto_detect_ctid)
echo "  Auto-selected CTID: ${CTID}"

# Auto-detect bridge
BRIDGE=$(detect_bridge)
echo "  Network bridge: ${BRIDGE}"

# Auto-detect storage
ROOTFS_STORAGE=$(detect_rootfs_storage)
echo "  Rootfs storage: ${ROOTFS_STORAGE}"

# Ensure template
echo "  Checking for Ubuntu template..."
TEMPLATE=$(ensure_template)
echo "  Template: ${TEMPLATE}"

# --- Discord token (only required input) ---
if [ -z "$DISCORD_TOKEN" ]; then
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
echo "  Network:       DHCP on ${BRIDGE}"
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
    --net0 "name=eth0,bridge=${BRIDGE},ip=dhcp" \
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
install_docker "$CTID"
echo "  Done."

# --- Step 4: Clone repo and configure ---
echo ""
echo "  [4/5] Cloning repo and configuring bot..."
deploy_app "$CTID" "$DISCORD_TOKEN"
echo "  Done."

# --- Step 5: Start the bot ---
echo ""
echo "  [5/5] Pulling image and starting the bot..."
start_bot "$CTID"
echo "  Done."

# --- Verify ---
verify_bot "$CTID"

# --- Done ---
echo ""
echo "============================================"
echo "  Setup Complete!"
echo "============================================"
echo ""
echo "  Container:  LXC ${CTID} (${HOSTNAME})"
echo ""
echo "  Useful commands (run on Proxmox host):"
echo "    pct exec ${CTID} -- docker compose -f ${APP_DIR}/docker-compose.yml logs -f"
echo "    pct exec ${CTID} -- docker compose -f ${APP_DIR}/docker-compose.yml down"
echo "    pct exec ${CTID} -- docker compose -f ${APP_DIR}/docker-compose.yml up -d"
echo ""
echo "  To update the bot (pulls latest image from GHCR):"
echo "    ./lxc-setup.sh --update"
echo ""
echo "  Verify the bot is online in Discord."
echo "============================================"
