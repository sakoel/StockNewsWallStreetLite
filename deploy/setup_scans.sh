#!/bin/bash
# Runs the three daily market scans on this server at the right time (GitHub started them 4-5 hours late).
# Use after setup_radar.sh:  sudo bash /opt/news-radar/deploy/setup_scans.sh
set -e
[ "$(id -u)" = 0 ] || { echo "Run it with sudo."; exit 1; }
RADAR=/opt/news-radar; DIR=/opt/market-scans; ENV=/etc/market-scans.env
USER_NAME=$(stat -c %U "$RADAR"); PY=$RADAR/.venv/bin/python
[ -x "$PY" ] || { echo "News Radar is not installed here."; exit 1; }

if [ ! -d "$DIR/.git" ]; then
  rm -rf "$DIR"; mkdir -p "$DIR"; chown "$USER_NAME" "$DIR"
  sudo -u "$USER_NAME" git clone -q --depth 1 https://github.com/sakoel/StockNewsWallStreetLite "$DIR"
fi
echo "== installing math libraries (a few minutes on a small server)"
sudo -u "$USER_NAME" "$PY" -m pip install -q --only-binary :all: yfinance scipy pandas requests

if [ ! -f "$ENV" ]; then
  echo "Paste the Discord webhook URL for #auto-scans (Edit Channel > Integrations > Webhooks > Copy Webhook URL):"
  read -r HOOK < /dev/tty
  case "$HOOK" in https://*discord*.com/api/webhooks/*) ;; *) echo "That is not a Discord webhook link. Run this again."; exit 1;; esac
  (umask 077; echo "SCANS_WEBHOOK=$HOOK" > "$ENV"); chown "$USER_NAME" "$ENV"
fi
if ! grep -q SETUPS_WEBHOOK "$ENV"; then
  echo "Paste the webhook URL for #reports (the Setup Radar card), or press Enter to keep it in #auto-scans:"
  read -r HOOK2 < /dev/tty
  echo "SETUPS_WEBHOOK=$HOOK2" >> "$ENV"
fi

cat > /etc/systemd/system/market-scans@.service <<UNIT
[Unit]
Description=Market scan (%i)
After=network-online.target
[Service]
Type=oneshot
User=$USER_NAME
WorkingDirectory=$DIR
EnvironmentFile=$ENV
Nice=10
TimeoutStartSec=5400
Environment=PY=$PY
ExecStart=/bin/bash $DIR/deploy/run_scan.sh %i
UNIT
timer() { cat > "/etc/systemd/system/market-scans-$1.timer" <<UNIT
[Unit]
Description=Market scan $1
[Timer]
OnCalendar=Mon..Fri $2 America/New_York
Unit=market-scans@$1.service
[Install]
WantedBy=timers.target
UNIT
systemctl enable -q --now "market-scans-$1.timer"; }
systemctl daemon-reload
timer midday 10:15; timer preclose 15:10; timer close 16:35
echo "== done. Next runs:"; systemctl list-timers --no-pager 'market-scans-*' | head -5
echo "Now turn OFF the GitHub workflow (GitHub > Actions > market-scans > ... > Disable workflow), or every scan posts twice."
