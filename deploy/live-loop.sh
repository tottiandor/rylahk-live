#!/bin/bash
# Keeps the live feed on. live.py ends when games are over (or after maxRunMinutes, or when no
# game is within 18 hours); this starts it again. A short run means nothing is on, so it waits
# 10 minutes before asking again; after a real run it restarts at once so a game is not missed.
while true; do
  git -C "$HOME/rylahk-live" pull -q || true     # keeps these scripts up to date
  t=$(date +%s)
  "$HOME/rylahk-live/deploy/job.sh" live python3 live.py
  if [ $(( $(date +%s) - t )) -lt 120 ]; then sleep 600; else sleep 10; fi
done
