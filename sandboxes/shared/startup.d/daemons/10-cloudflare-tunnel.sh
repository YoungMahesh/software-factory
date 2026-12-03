# Start Cloudflare Tunnel service and port watcher if enabled (default: enabled)
if [ "${ENABLE_CLOUDFLARE:-1}" != "0" ]; then
    CF_TOKEN="${CLOUDFLARE_TUNNEL_TOKEN:-${CF_TOKEN:-}}"
    if [ -n "$CF_TOKEN" ]; then

    if [ ! -f /etc/init.d/cloudflared ]; then
        echo "🚇 Installing Cloudflare Tunnel service..."
        cloudflared service install "$CF_TOKEN"
    elif [ -f /etc/cloudflared/token ]; then
        CURRENT_TOKEN=$(cat /etc/cloudflared/token 2>/dev/null || true)
        if [ "$CURRENT_TOKEN" != "$CF_TOKEN" ]; then
            echo "$CF_TOKEN" > /etc/cloudflared/token
        fi
    fi

    # Patch /etc/init.d/cloudflared to reject zombie processes so stop/status/start
    # correctly handle defunct child processes in container environments where PID 1
    # does not reap re-parented child zombies.
    if [ -f /etc/init.d/cloudflared ]; then
        sed -i 's|\[ -f "$pid_file" \] && ps $(get_pid) > /dev/null 2>&1|[ -f "$pid_file" ] \&\& [ -d "/proc/$(get_pid)" ] \&\& ! grep -q "^State:[[:space:]]*Z" "/proc/$(get_pid)/status" 2>/dev/null|' /etc/init.d/cloudflared
    fi

    # Initially stop the service until the target web port actually opens
    /etc/init.d/cloudflared stop >/dev/null 2>&1 || true
    rm -f /var/run/cloudflared.pid

    # Port watcher daemon: starts cloudflared only when the port is listening,
    # and immediately stops it when the app stops, preventing traffic hijacking.
    cat << 'EOF' > /usr/local/bin/cloudflared-port-watcher
#!/usr/bin/env bash
TARGET_PORT="${1:-3000}"
CHECK_INTERVAL=2

while true; do
    TARGET_HEX=$(printf "%04X" "$TARGET_PORT")
    if grep -q -E ":${TARGET_HEX} [0-9A-F:]+ 0A" /proc/net/tcp /proc/net/tcp6 2>/dev/null; then
        # Port is OPEN: ensure cloudflared is running
        if ! /etc/init.d/cloudflared status >/dev/null 2>&1; then
            echo "[$(date +%T)] 🚇 Port $TARGET_PORT is active. Starting Cloudflare Tunnel..."
            /etc/init.d/cloudflared start >/dev/null 2>&1 || true
        fi
    else
        # Port is CLOSED: ensure cloudflared is stopped so it doesn't take traffic
        if /etc/init.d/cloudflared status >/dev/null 2>&1; then
            echo "[$(date +%T)] 🚇 Port $TARGET_PORT is closed. Stopping Cloudflare Tunnel..."
            /etc/init.d/cloudflared stop >/dev/null 2>&1 || true
        fi
    fi
    sleep "$CHECK_INTERVAL"
done
EOF
    chmod +x /usr/local/bin/cloudflared-port-watcher

    nohup /usr/local/bin/cloudflared-port-watcher "${PORT:-3000}" > /var/log/cloudflared-watcher.log 2>&1 &
    else
        echo "⚠️  Cloudflare Tunnel enabled but CLOUDFLARE_TUNNEL_TOKEN is not set. Skipping tunnel initialization." >&2
    fi
fi

