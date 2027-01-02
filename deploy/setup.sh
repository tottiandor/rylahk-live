#!/bin/bash
# One-time setup on a fresh Ubuntu 24.04 server, run as root:
#   bash <(curl -fsSL https://raw.githubusercontent.com/tottiandor/rylahk-live/main/deploy/setup.sh)
# It makes a 'rylahk' user, a GitHub deploy key (write access to this one repo only), three copies
# of the repo (live, injuries, bot), a private file with the Telegram token, and the services that
# run the feed. Safe to run again.
set -eu
REPO=git@github.com:tottiandor/rylahk-live.git
U=rylahk
H=/home/$U

apt-get update -qq && apt-get install -y -qq git python3 ca-certificates >/dev/null
timedatectl set-timezone UTC || true
id $U >/dev/null 2>&1 || useradd -m -s /bin/bash $U

# deploy key: lets this server push to rylahk-live and nothing else
if [ ! -f $H/.ssh/id_ed25519 ]; then
  sudo -u $U mkdir -p $H/.ssh
  sudo -u $U ssh-keygen -q -t ed25519 -N '' -C rylahk-live-server -f $H/.ssh/id_ed25519
fi
sudo -u $U sh -c "ssh-keyscan -q github.com >> $H/.ssh/known_hosts 2>/dev/null; sort -u -o $H/.ssh/known_hosts $H/.ssh/known_hosts"
until sudo -u $U git ls-remote -q $REPO >/dev/null 2>&1; do
  echo
  echo "Add this deploy key on GitHub: rylahk-live > Settings > Deploy keys > Add deploy key,"
  echo "title 'server', paste the line below, tick 'Allow write access', Add key."
  echo
  cat $H/.ssh/id_ed25519.pub
  echo
  read -r -p "Press Enter when it is added... " _ </dev/tty
done
sudo -u $U git config --global user.name "rylahk-live bot"
sudo -u $U git config --global user.email "actions@users.noreply.github.com"
sudo -u $U git config --global pull.rebase true

for d in rylahk-live live injuries bot; do
  [ -d $H/$d/.git ] || sudo -u $U git clone -q $REPO $H/$d
done
sudo -u $U git -C $H/rylahk-live pull -q

# Telegram token: typed here, never shown, readable only by the rylahk user
ENV=/etc/rylahk-live.env
if [ ! -s $ENV ]; then
  read -r -s -p "Telegram bot token (hidden): " tok </dev/tty; echo
  read -r -p "Telegram chat id (your own, same as the GitHub secret): " chat </dev/tty
  umask 077
  printf 'TELEGRAM_BOT_TOKEN=%s\nTELEGRAM_CHAT_ID=%s\nCOMMIT_STATE=1\nPYTHONUTF8=1\n' "$tok" "$chat" > $ENV
  chown $U:$U $ENV; chmod 600 $ENV
  unset tok
fi

D=$H/rylahk-live/deploy
cat > /etc/systemd/system/rylahk-live.service <<UNIT
[Unit]
Description=rylahk-live: live feed and points ledger
After=network-online.target
Wants=network-online.target
[Service]
User=$U
EnvironmentFile=$ENV
ExecStart=$D/live-loop.sh
Restart=always
RestartSec=30
[Install]
WantedBy=multi-user.target
UNIT
for job in injuries:injuries.py:10min bot:bot.py:1min; do
  IFS=: read n script every <<<"$job"
  cat > /etc/systemd/system/rylahk-$n.service <<UNIT
[Unit]
Description=rylahk-live: $n
[Service]
Type=oneshot
User=$U
EnvironmentFile=$ENV
TimeoutStartSec=9min
ExecStart=$D/job.sh $n python3 $script
UNIT
  cat > /etc/systemd/system/rylahk-$n.timer <<UNIT
[Unit]
Description=rylahk-live: $n every $every
[Timer]
OnBootSec=1min
OnUnitActiveSec=$every
[Install]
WantedBy=timers.target
UNIT
done
systemctl daemon-reload
systemctl enable --now rylahk-live.service rylahk-injuries.timer rylahk-bot.timer

echo
echo "Done. This server's IP for Fantrax: $(curl -4 -fsS https://api.ipify.org || hostname -I)"
echo "Logs: journalctl -u rylahk-live -f    (or -u rylahk-injuries, -u rylahk-bot)"
echo "Last step: on GitHub set the repository variable ON_SERVER to 1 so the GitHub timers stop."
