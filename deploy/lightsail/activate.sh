#!/usr/bin/env bash
# Run as ubuntu from the extracted release directory. No credentials in the archive.
set -euo pipefail
cd "$(dirname "$0")/../.."
release=$(pwd -P)
[[ "$release" =~ ^/opt/tomato/releases/[a-zA-Z0-9_-]+$ ]] || exit 2
for role in api worker; do
    id "tomato-$role" &>/dev/null || sudo useradd --system --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin "tomato-$role"
done
for env in runtime api; do
    sudo test "$(sudo stat -c '%a:%U' "/etc/tomato/$env.env")" = 600:root
done
uv sync --locked --no-dev --no-install-project --python /usr/bin/python3
sudo chown -R root:root "$release"
sudo chmod -R go-w "$release"
sudo install -m 644 deploy/lightsail/tomato-*.service deploy/lightsail/tomato-monitor.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo ln -sfnT "$release" /opt/tomato/current
sudo systemctl enable tomato-api.service tomato-worker.service tomato-monitor.timer
sudo systemctl restart tomato-worker.service tomato-api.service
for attempt in {1..45}; do
    if curl -fsS --max-time 5 http://127.0.0.1:8000/health 2>/dev/null && sudo systemctl is-active --quiet tomato-worker; then
        sudo systemctl restart tomato-monitor.timer
        sudo systemctl start tomato-monitor.service
        sudo systemctl is-active nginx tomato-api tomato-worker tomato-monitor.timer snap.certbot.renew.timer
        exit 0
    fi
    sleep 2
done
echo 'Check the API and worker journals before retrying.' >&2
exit 1
