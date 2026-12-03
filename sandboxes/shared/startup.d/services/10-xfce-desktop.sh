if [ "${ENABLE_XFCE:-}" = "1" ]; then
    echo "🖥️  Starting XFCE Desktop service..."
    if [ -x /usr/local/bin/desktop-service ]; then
        /usr/local/bin/desktop-service start || echo "⚠️ Warning: desktop-service start failed"
    fi
fi
