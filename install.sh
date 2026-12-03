#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $EUID != 0 ]]; then echo 'Bitte sudo bash install.sh verwenden'; exit 1; fi
apt-get update
apt-get install -y python3 python3-serial python3-paho-mqtt
id stromzaehler >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin stromzaehler
install -d -m 755 /opt/stromzaehler
install -m 644 stromzaehler.py /opt/stromzaehler/
if [[ ! -f /opt/stromzaehler/config.ini ]]; then install -m 640 -o root -g "$(id -gn stromzaehler)" config.ini /opt/stromzaehler/; fi
read -r -p 'IP oder Hostname des MQTT-Brokers (leer = bisherige Einstellung): ' host
if [[ -n "$host" ]]; then
python3 - "$host" <<'PY2'
import configparser,sys
p='/opt/stromzaehler/config.ini'; c=configparser.ConfigParser(interpolation=None); c.read(p); c['mqtt']['host']=sys.argv[1]
with open(p,'w') as f: c.write(f)
PY2
fi
if grep -q '192.168.178.XXX' /opt/stromzaehler/config.ini; then echo 'Bitte Installation mit gueltiger Broker-IP erneut starten.'; exit 1; fi
install -m 644 stromzaehler.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable stromzaehler.service
systemctl restart stromzaehler.service
