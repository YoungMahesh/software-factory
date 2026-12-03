if [ "${ENABLE_XFCE:-}" = "1" ]; then
    cat << 'EOF' > /usr/local/bin/check-xfce
#!/usr/bin/env bash
if [ -x /usr/local/bin/desktop-service ]; then
    /usr/local/bin/desktop-service status
else
    echo "desktop-service not installed at /usr/local/bin/desktop-service"
fi
echo "=== Chrome Version ===" && (/opt/google/chrome/google-chrome --version 2>/dev/null || echo "Chrome not found")
echo "=== Desktop Processes ===" && (ps aux | grep -E "(xfce|vnc|websockify)" | grep -v grep || true)
EOF
    chmod +x /usr/local/bin/check-xfce 2>/dev/null || true
    ln -sf /usr/local/bin/check-xfce /usr/local/bin/check-desktop 2>/dev/null || true
fi
