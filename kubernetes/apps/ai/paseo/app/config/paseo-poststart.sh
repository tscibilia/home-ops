#!/usr/bin/env bash
# Start the pinned-plugin installer detached, then fail closed unless the
# image's mise-ensure plugin is running.
set -o pipefail

export PATH=/usr/local/bin:/opt/bun/bin:/usr/bin:/bin

setsid -f /bin/bash /etc/paseo/paseo-plugins.sh >/proc/1/fd/1 2>&1 </dev/null &

status=
for _ in $(seq 1 60); do
  status=$(/usr/local/bin/paseo plugin ls --json 2>/dev/null | /usr/bin/jq -r '.[] | select(.id == "mise-ensure") | .status' 2>/dev/null)
  [ "$status" = running ] && exit 0
  sleep 2
done

echo "[paseo-poststart] mise-ensure not running (status=$status)" >&2
exit 1
