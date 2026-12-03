# Start Docker daemon in background if enabled (VM Sandbox)
if [ "${ENABLE_DOCKER:-}" = "1" ]; then
    echo "Starting dockerd..."
    /usr/bin/dockerd > /var/log/dockerd.log 2>&1 &
    # Wait for Docker daemon to become ready (up to 30s)
    echo "Waiting for dockerd to be ready..."
    for i in $(seq 1 30); do
        if [ -S /var/run/docker.sock ] && docker info >/dev/null 2>&1; then
            echo "Docker is ready!"
            break
        fi
        if [ "$i" -eq 30 ]; then
            echo "ERROR: dockerd failed to start within 30s. Logs:" >&2
            cat /var/log/dockerd.log >&2
            exit 1
        fi
        sleep 1
    done
fi
