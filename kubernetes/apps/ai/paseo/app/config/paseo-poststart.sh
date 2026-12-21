#!/usr/bin/env bash
# Start the pinned-plugin installer detached, then fail closed unless the
# image's mise-ensure plugin is running.
set -o pipefail

export PATH=/usr/local/bin:/opt/bun/bin:/usr/bin:/bin

# Install Forgejo SSH key from the projected secret (aKeyless /default/forgejo).
# Non-fatal: GitHub signing still works without it.
if [ -f /etc/paseo/forgejo_ssh_key ]; then
  ssh_dir="${HOME:-/home/paseo}/.ssh"
  mkdir -p "$ssh_dir"
  chmod 700 "$ssh_dir"
  cp /etc/paseo/forgejo_ssh_key "$ssh_dir/forgejo"
  chmod 600 "$ssh_dir/forgejo"
  [ -f /etc/paseo/forgejo_ssh_key.pub ] && cp /etc/paseo/forgejo_ssh_key.pub "$ssh_dir/forgejo.pub" && chmod 644 "$ssh_dir/forgejo.pub"
  cat > "$ssh_dir/config" <<'EOF'
Host forgejo
    HostName ssh.git.${SECRET_DOMAIN}
    User git
    IdentityFile ~/.ssh/forgejo
    IdentitiesOnly yes
EOF
  chmod 600 "$ssh_dir/config"
  # shellcheck disable=SC2016 # ${SECRET_DOMAIN} is substituted by Flux postBuild
  if command -v ssh-keyscan >/dev/null 2>&1 && ! grep -q 'ssh.git.${SECRET_DOMAIN}' "$ssh_dir/known_hosts" 2>/dev/null; then
    ssh-keyscan -t rsa,ecdsa,ed25519 "ssh.git.${SECRET_DOMAIN}" >> "$ssh_dir/known_hosts" 2>/dev/null || true
  fi
fi

setsid -f /bin/bash /etc/paseo/paseo-plugins.sh >/proc/1/fd/1 2>&1 </dev/null &

status=
for _ in $(seq 1 60); do
  status=$(/usr/local/bin/paseo plugin ls --json 2>/dev/null | /usr/bin/jq -r '.[] | select(.id == "mise-ensure") | .status' 2>/dev/null)
  [ "$status" = running ] && exit 0
  sleep 2
done

echo "[paseo-poststart] mise-ensure not running (status=$status)" >&2
exit 1
