#!/usr/bin/env bash
# Forward a Claude Code hook event (JSON on stdin) to Byte, the desktop pet.
# Never blocks Claude Code: 1 s timeout, prints nothing, always exits 0 (even if Byte isn't running).
dir="${BYTEBUDDY_HOME:-$APPDATA/ByteBuddy}"
token=$(cat "$dir/token" 2>/dev/null) || { cat >/dev/null; exit 0; }
port=$(cat "$dir/port" 2>/dev/null)
curl -s -o /dev/null --max-time 1 --noproxy '*' -X POST \
  -H "Content-Type: application/json" -H "X-Byte-Token: $token" \
  --data-binary @- "http://127.0.0.1:${port:-47770}/hook" >/dev/null 2>&1
exit 0
