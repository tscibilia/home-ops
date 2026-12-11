#!/usr/bin/env bash
# Pin third-party Paseo plugins to the revisions in plugins.json. A postStart
# hook runs this after the daemon answers /api/health; an install that still
# carries a registry identity is replaced by the explicit source so updates
# cannot float. Failures are logged; the daemon is not blocked.
#
# Flux postBuild substitution rewrites dollar-open-brace expressions in every
# resource; avoid them (no substring/array/pattern forms) and use plain "$var".

set -o pipefail

export PATH=/usr/local/bin:/opt/bun/bin:/usr/bin:/bin

manifest=/etc/paseo/plugins.json
[ -n "$PASEO_PLUGINS_MANIFEST" ] && manifest=$PASEO_PLUGINS_MANIFEST
daemon=http://127.0.0.1:6767
[ -n "$PASEO_DAEMON_URL" ] && daemon=$PASEO_DAEMON_URL
dry_run=0
# DRY_RUN is an environment override.
# shellcheck disable=SC2153
[ "$DRY_RUN" = "1" ] && dry_run=1
paseo_home=$HOME/.paseo
[ -n "$PASEO_HOME" ] && paseo_home=$PASEO_HOME
sources=$paseo_home/plugins/sources.json

log() { printf '[paseo-plugins] %s\n' "$*"; }

healthy() { curl -fsS --max-time 2 "$daemon/api/health" >/dev/null 2>&1; }

jq -e . "$manifest" >/dev/null 2>&1 || {
  log "invalid manifest $manifest"
  exit 0
}

for _ in $(seq 1 150); do
  healthy && break
  sleep 2
done
if ! healthy; then
  log "daemon not healthy; plugin pins not checked"
  exit 0
fi

installed=$(paseo plugin ls --json 2>/dev/null) || {
  log "paseo plugin ls failed; plugin pins not checked"
  exit 0
}
plugin_count=$(jq 'length' <<<"$installed" 2>/dev/null)
[ -n "$plugin_count" ] || plugin_count=0

jq -r 'to_entries[] | [.key, (.value.id // .key), (.value.source // ""), (.value.ref // ""), (.value.version // "")] | join("\u001f")' "$manifest" |
while IFS=$'\x1f' read -r key id source ref version; do
  if [ -z "$id" ] || [ -z "$source" ]; then
    log "skip $key: missing id or source"
    continue
  fi
  if [ -n "$ref" ] && [ -n "$version" ]; then
    log "skip $id: set either ref or version, not both"
    continue
  fi
  case "$source" in
    git:* | github:*) wanted_kind=git ;;
    npm:*) wanted_kind=npm ;;
    *)
      log "skip $id: unsupported source $source"
      continue
      ;;
  esac
  if [ "$wanted_kind" = git ]; then
    wanted=$ref
    if ! grep -Eq '^[0-9a-f]{40}$' <<<"$ref"; then
      # Release tags resolve to their commit so the pin check and install stay SHA-exact.
      repo=$(awk -F: 'NR==1 { print $2 }' <<<"$source")
      refs=$(git ls-remote "https://github.com/$repo" "refs/tags/$ref" 2>/dev/null) || refs=""
      # Annotated tags list a peeled ^{} commit; prefer it over the tag object.
      wanted=$(grep -F "refs/tags/$ref^{}" <<<"$refs" | awk 'NR==1 { print $1 }')
      [ -z "$wanted" ] && wanted=$(awk 'NR==1 { print $1 }' <<<"$refs")
      if ! grep -Eq '^[0-9a-f]{40}$' <<<"$wanted"; then
        log "skip $id: cannot resolve ref $ref of $repo to a commit"
        continue
      fi
    fi
  else
    wanted=$version
    if [ -z "$version" ]; then
      log "skip $id: no version"
      continue
    fi
  fi

  present=$(jq -r --arg id "$id" 'if any(.[]; .id == $id) then "yes" else "no" end' <<<"$installed")
  current=$(jq -r --arg id "$id" '.[] | select(.id == $id) | .installation.currentRevision // ""' <<<"$installed")
  kind=$(jq -r --arg id "$id" '.[] | select(.id == $id) | .installation.identity.kind // ""' <<<"$installed")
  registry=$(jq -r --arg id "$id" '.[] | select(.id == $id) | if .installation.identity.registry then "yes" else "no" end' <<<"$installed")

  if [ "$present" = yes ] && [ "$kind" = "$wanted_kind" ] && [ "$registry" = no ] && [ "$current" = "$wanted" ]; then
    log "$id pinned at $wanted"
    continue
  fi

  if [ "$dry_run" = 1 ]; then
    log "would install $id from $source (current=$current, registry=$registry)"
    continue
  fi

  if [ "$present" = yes ]; then
    log "replacing $id (current=$current, registry=$registry)"
    paseo plugin remove "$id" >/dev/null || { log "remove $id failed"; continue; }
  elif [ "$plugin_count" -gt 0 ] && [ -f "$sources" ] && jq -e --arg id "$id" 'has($id)' "$sources" >/dev/null 2>&1; then
    log "removing orphaned source for $id"
    paseo plugin remove "$id" >/dev/null 2>&1 || log "remove $id failed"
  elif [ "$plugin_count" -eq 0 ]; then
    log "plugin list empty; skipping orphan removal for $id"
  fi

  if [ "$wanted_kind" = git ]; then
    # Install the resolved commit so currentRevision matches the pin check for tag pins.
    log "installing $id from $source at $wanted"
    paseo plugin install "$source" --id "$id" --ref "$wanted" >/dev/null || { log "install $id failed"; continue; }
  else
    log "installing $id from $source@$version"
    paseo plugin install "$source@$version" --id "$id" >/dev/null || { log "install $id failed"; continue; }
  fi
done
