#!/usr/bin/env bash
# One-command setup of the News Radar on an always-on Ubuntu server (Oracle Cloud free tier or any VPS). Sako, Dec 19, 2026.
# Run on the server:  curl -sL https://raw.githubusercontent.com/sakoel/StockNewsWallStreetLite/main/deploy/setup_radar.sh | sudo bash
# What it does: installs Python, copies the radar code to /opt/news-radar, asks for your Discord webhook once,
# and runs the radar every 60 seconds forever (auto-restarts, survives reboots). Updates itself from GitHub every hour.
set -euo pipefail
DIR=/opt/news-radar
ENV=/etc/news-radar.env
USER_NAME=${SUDO_USER:-$(id -un 1000 2>/dev/null || echo ubuntu)}

echo "== installing packages"
if command -v apt-get >/dev/null; then          # Ubuntu / Debian
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git python3 python3-venv python3-pip >/dev/null
else                                            # Oracle Linux / RHEL (user "opc")
  dnf install -y -q git python3.12 python3.12-pip >/dev/null 2>&1 || dnf install -y -q git python3 python3-pip >/dev/null
  if command -v python3.12 >/dev/null; then alternatives --set python3 "$(command -v python3.12)" 2>/dev/null || ln -sf "$(command -v python3.12)" /usr/local/bin/python3; fi
fi

echo "== getting the radar code"
if [ -d "$DIR/.git" ]; then git -C "$DIR" pull -q; else git clone -q --depth 1 https://github.com/sakoel/StockNewsWallStreetLite "$DIR"; fi
PY=$(command -v python3.12 || command -v python3)
"$PY" -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q --upgrade pip
"$DIR/.venv/bin/pip" install -q feedparser requests yfinance
chown -R "$USER_NAME":"$USER_NAME" "$DIR"

if [ ! -f "$ENV" ]; then
  echo
  echo "Paste the Discord webhook URL for #wallstreet-lite (Channel settings > Integrations > Webhooks > Copy URL):"
  read -r HOOK < /dev/tty
  echo "Your Discord user ID for @pings on holdings (optional, press Enter to skip):"
  read -r PING < /dev/tty
  cat > "$ENV" <<EOF
DISCORD_WEBHOOK=$HOOK
PING_USER_ID=$PING
SEC_UA=news-radar sako-research
RADAR_SLOW_EVERY=300
EOF
  chmod 600 "$ENV"; chown "$USER_NAME":"$USER_NAME" "$ENV"
fi

echo "== installing the service"
cat > /etc/systemd/system/news-radar.service <<EOF
[Unit]
Description=News Radar (every 60s)
After=network-online.target
Wants=network-online.target

[Service]
User=$USER_NAME
WorkingDirectory=$DIR
EnvironmentFile=$ENV
ExecStart=/bin/bash -c 'while true; do timeout 240 $DIR/.venv/bin/python news_radar.py >> $DIR/radar.log 2>&1; tail -n 2000 $DIR/radar.log > $DIR/radar.log.tmp && mv $DIR/radar.log.tmp $DIR/radar.log; sleep 60; done'
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/news-radar-update.service <<EOF
[Unit]
Description=Pull News Radar code updates from GitHub
[Service]
Type=oneshot
User=$USER_NAME
WorkingDirectory=$DIR
ExecStart=/bin/bash -c 'rm -rf /tmp/nr-new && git clone -q --depth 1 https://github.com/sakoel/StockNewsWallStreetLite /tmp/nr-new && cd /tmp/nr-new && $DIR/.venv/bin/python test_radar.py >/dev/null && cp news_radar.py test_radar.py $DIR/ && cp -r deploy $DIR/ && echo updated || echo "update failed tests, kept old code"'
EOF
cat > /etc/systemd/system/news-radar-update.timer <<EOF
[Unit]
Description=Hourly News Radar update
[Timer]
OnCalendar=hourly
Persistent=true
[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now news-radar.service news-radar-update.timer
sleep 5
echo
echo "== done. Status:"
systemctl --no-pager --lines=0 status news-radar.service | head -5
echo "Live log:   tail -f $DIR/radar.log"
echo "Stop:       sudo systemctl stop news-radar     Start: sudo systemctl start news-radar"
echo "IMPORTANT: now turn OFF the GitHub 'news-radar' workflow (GitHub > Actions > news-radar > ... > Disable workflow) so alerts are not posted twice."
