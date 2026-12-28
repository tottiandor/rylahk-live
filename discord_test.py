#!/usr/bin/env python3
"""One message to the Discord channel, to see that DISCORD_WEBHOOK_URL works (Actions, "discord test")."""
import sys
from common import _discord, log

try:
    ok = _discord('This channel will hear when a Draft Society post is scheduled on X or Instagram.')
except Exception as e:                                      # never the message or the URL: the address is a password
    log('discord said no: %s %s' % (type(e).__name__, getattr(e, 'code', '')))
    ok = False
sys.exit(0 if ok else 1)
