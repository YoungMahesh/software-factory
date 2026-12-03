if [ "${ENABLE_CLOUDFLARE:-1}" != "0" ]; then
    cat << 'EOF' > /usr/local/bin/check-cloudflare
#!/usr/bin/env bash
echo "=== Cloudflared Version ===" && cloudflared --version
echo "=== Service Status ===" && /etc/init.d/cloudflared status
echo "=== Process ===" && ps aux | grep [c]loudflared
echo "=== Port Watcher Process ===" && ps aux | grep [c]loudflared-port-watcher
echo "=== Port Watcher Log ===" && cat /var/log/cloudflared-watcher.log 2>/dev/null || true
echo "=== Config / Token ===" && ls -la /etc/cloudflared/
echo "=== Tunnel Token Set ===" && ([ -n "${CLOUDFLARE_TUNNEL_TOKEN:-}" ] && echo "Yes" || echo "No")
EOF
    chmod +x /usr/local/bin/check-cloudflare 2>/dev/null || true
    ln -sf /usr/local/bin/check-cloudflare /usr/local/bin/check-cf
fi

