#!/bin/bash
set -eu
cd "$(dirname "$0")"
test "$(id -u)" = 0
apt-get update
apt-get install -y python3 python3-requests python3-qrcode tzdata ca-certificates openssl iproute2
/usr/bin/python3 -B -m unittest
id saures-bridge >/dev/null 2>&1 || useradd --system --home-dir /var/lib/saures-bridge --shell /usr/sbin/nologin saures-bridge
install -d -m 755 /opt/saures-bridge
install -m 755 bootstrap.sh /opt/saures-bridge/
install -m 644 VERSION bridge.py wizard.py panel.py webconfig.py catalog.py dashboard.html app.js style.css notifications.py report.py mos.py LICENSE-mos.txt /opt/saures-bridge/
install -d -m 700 -o saures-bridge /var/lib/saures-bridge
cfg=/var/lib/saures-bridge/config.json
if [ ! -e "$cfg" ]; then
    initial=$(mktemp)
    python3 -c 'import json; print(json.dumps(dict(json.load(open("example.json")),routes=[])))' > "$initial"
    install -o saures-bridge -m 600 "$initial" "$cfg"
    rm -f "$initial"
fi
install -m 644 saures-bridge.timer saures-bridge.service saures-bridge-web.service /etc/systemd/system/
install -m 755 sauresctl /usr/local/bin/
systemctl daemon-reload
echo "Saures Bridge $(cat VERSION) · конфигурация: $cfg"
if [ -f /var/lib/saures-bridge/web.json ]; then
    systemctl try-restart saures-bridge-web.service
    /usr/local/bin/sauresctl web || true
elif [ -t 0 ]; then
    /usr/local/bin/sauresctl web-setup
else
    echo 'Для настройки HTTPS выполните sauresctl web-setup'
fi
