#!/bin/bash
set -eu
cd "$(dirname "$0")"
test "$(id -u)" = 0
apt-get update
apt-get install -y python3 python3-requests python3-qrcode tzdata ca-certificates
/usr/bin/python3 -B -m unittest
id saures-bridge >/dev/null 2>&1 || useradd --system --home-dir /var/lib/saures-bridge --shell /usr/sbin/nologin saures-bridge
install -d -m 755 /opt/saures-bridge
install -m 755 bootstrap.sh /opt/saures-bridge/
install -m 644 VERSION bridge.py wizard.py panel.py notifications.py report.py mos.py LICENSE-mos.txt /opt/saures-bridge/
install -d -m 700 -o saures-bridge /var/lib/saures-bridge
cfg=/var/lib/saures-bridge/config.json
if [ ! -e "$cfg" ]; then
    install -o saures-bridge -m 600 example.json "$cfg"
fi
install -m 644 saures-bridge.timer saures-bridge.service /etc/systemd/system/
install -m 755 sauresctl /usr/local/bin/
systemctl daemon-reload
echo "Конфигурация: $cfg. Для первого запуска: sauresctl setup"
