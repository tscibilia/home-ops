#!/usr/bin/env bash
# Flux postBuild substitution rewrites dollar-open-brace expressions in every resource;
# avoid them (no substring/array/pattern forms) and use plain "$var".

set -o pipefail

[ -n "$PROJECTS_ROOT" ] || PROJECTS_ROOT=/home/paseo/workspace
[ -n "$WORKTREES_ROOT" ] || WORKTREES_ROOT=/workspace/worktrees
[ -n "$DRY_RUN" ] || DRY_RUN=0
[ -n "$MIN_AGE_HOURS" ] || MIN_AGE_HOURS=24
[ -n "$CACHE_AGE_DAYS" ] || CACHE_AGE_DAYS=30
export GIT_TERMINAL_PROMPT=0

cutoff=$(( $(date +%s) - MIN_AGE_HOURS * 3600 ))
deleted_total=0
kept_total=0

log() { printf '%s\n' "$*"; }

for repo in "$PROJECTS_ROOT"/*; do
  [ -d "$repo" ] || continue
  git -C "$repo" rev-parse --git-dir >/dev/null 2>&1 || continue
  log "== $(basename "$repo")"

  default_ref=$(git -C "$repo" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)
  [ -n "$default_ref" ] || default_ref=origin/main
  if ! git -C "$repo" show-ref --verify --quiet "refs/remotes/$default_ref"; then
    log "   no $default_ref, skipped"
    continue
  fi
  default_branch=$(printf '%s' "$default_ref" | cut -d/ -f2-)

  if ! timeout 120 git -C "$repo" fetch --prune --quiet origin; then
    log "   fetch failed, skipped (no deletions on stale refs)"
    continue
  fi

  declare -A checked=() open_prs=() merged_heads=()
  while IFS= read -r br; do
    checked[$br]=1
  done < <(git -C "$repo" worktree list --porcelain | sed -n 's|^branch refs/heads/||p')

  if command -v gh >/dev/null 2>&1 &&
    grep -q 'github\.com' <<<"$(git -C "$repo" remote get-url origin 2>/dev/null)"; then
    while IFS=$'\t' read -r kind sha ref; do
      [ -n "$ref" ] || continue
      case $kind in
        open) open_prs[$ref]=1 ;;
        merged) merged_heads[$sha]=1 ;;
      esac
    done < <(
      cd "$repo" || exit 0
      exec 2>/dev/null
      timeout 120 gh pr list --state open --limit 300 \
        --json headRefName,headRefOid --jq '.[] | ["open", .headRefOid, .headRefName] | @tsv'
      timeout 120 gh pr list --state merged --limit 300 \
        --json headRefName,headRefOid --jq '.[] | ["merged", .headRefOid, .headRefName] | @tsv'
    )
  fi

  if [[ -v checked[$default_branch] ]]; then
    log "   $default_branch checked out, not fast-forwarded"
  elif git -C "$repo" show-ref --verify --quiet "refs/heads/$default_branch"; then
    local_tip=$(git -C "$repo" rev-parse "refs/heads/$default_branch")
    remote_tip=$(git -C "$repo" rev-parse "refs/remotes/$default_ref")
    short_local=$(git -C "$repo" rev-parse --short=9 "$local_tip")
    short_remote=$(git -C "$repo" rev-parse --short=9 "$remote_tip")
    if [ "$local_tip" = "$remote_tip" ]; then
      log "   $default_branch current"
    elif [ "$(git -C "$repo" rev-list --count "$remote_tip..$local_tip")" = 0 ]; then
      if [ "$DRY_RUN" = 1 ]; then
        log "   would fast-forward $default_branch $short_local -> $short_remote"
      else
        git -C "$repo" update-ref "refs/heads/$default_branch" "$remote_tip" "$local_tip"
        log "   fast-forwarded $default_branch $short_local -> $short_remote"
      fi
    else
      log "   $default_branch has local commits, not fast-forwarded"
    fi
  fi

  while IFS= read -r branch; do
    [ "$branch" = "$default_branch" ] && continue
    if [[ -v checked[$branch] ]]; then
      log "   keep $branch (checked out)"
      ((kept_total++))
      continue
    fi
    if [[ -v open_prs[$branch] ]]; then
      log "   keep $branch (open PR)"
      ((kept_total++))
      continue
    fi
    tip=$(git -C "$repo" rev-parse --verify --quiet "refs/heads/$branch") || continue
    tip_time=$(git -C "$repo" log -1 --format=%ct "$tip" 2>/dev/null || echo 0)
    if [ "$tip_time" -gt "$cutoff" ]; then
      log "   keep $branch (recent)"
      ((kept_total++))
      continue
    fi

    reason=
    if [[ -v merged_heads[$tip] ]]; then
      reason="merged PR"
    elif git -C "$repo" merge-base --is-ancestor "$tip" "refs/remotes/$default_ref"; then
      reason="ancestor of $default_ref"
    elif ! grep -q '^+' <<<"$(git -C "$repo" cherry "refs/remotes/$default_ref" "$tip")"; then
      reason="patches on $default_ref"
    fi

    if [ -z "$reason" ]; then
      log "   keep $branch (unique commits)"
      ((kept_total++))
      continue
    fi
    if [ "$DRY_RUN" = 1 ]; then
      log "   would delete $branch ($reason)"
      ((deleted_total++))
    elif git -C "$repo" branch -D "$branch" >/dev/null 2>&1; then
      log "   deleted $branch ($reason)"
      ((deleted_total++))
    else
      log "   keep $branch (delete failed)"
      ((kept_total++))
    fi
  done < <(git -C "$repo" for-each-ref --format='%(refname:short)' refs/heads)

  [ "$DRY_RUN" = 1 ] || git -C "$repo" worktree prune
done

if [ -d "$WORKTREES_ROOT" ]; then
  while IFS= read -r dir; do
    if [ "$DRY_RUN" = 1 ]; then
      log "would remove empty $dir"
    elif rmdir "$dir" 2>/dev/null; then
      log "removed empty $dir"
    fi
  done < <(find "$WORKTREES_ROOT" -mindepth 1 -maxdepth 2 -type d -empty 2>/dev/null)
fi

# Cache maintenance for the home PVC. Reclaim only what a tool can rebuild:
# each cache gets its own prune (unreferenced entries only), and file sweeps
# are age-gated so an in-use entry is never taken from under a live process.
# Deliberately untouched: omp sessions and their blobs (history, not cache),
# puppeteer/playwright browsers, Chrome profile state (cookies, history),
# and mise installs (mise prune above owns those).
sweep_old() {
  local dir=$1
  [ -d "$dir" ] || return 0
  if [ "$DRY_RUN" = 1 ]; then
    local count
    count=$(find "$dir" -type f -mtime +"$CACHE_AGE_DAYS" 2>/dev/null | wc -l | tr -d ' ')
    log "   would sweep $count file(s) older than $CACHE_AGE_DAYS d in $dir"
  else
    find "$dir" -type f -mtime +"$CACHE_AGE_DAYS" -delete 2>/dev/null || true
    find "$dir" -depth -type d -empty -delete 2>/dev/null || true
  fi
}

log "home PVC: $(df -h "$HOME" 2>/dev/null | awk 'NR == 2 {print $4" free ("$5" used)"}')"

if [ "$DRY_RUN" = 1 ]; then
  log "would prune superseded mise tool versions, mise cache, and rebuildable caches"
else
  # mise prune drops superseded installs; mise cache prune drops stale
  # version-list and downloads-cas entries by atime, not installed tools.
  if command -v mise >/dev/null 2>&1; then
    mise prune >/dev/null 2>&1 && log "pruned superseded mise tool versions"
    mise cache prune >/dev/null 2>&1 && log "pruned stale mise cache (incl. downloads-cas)"
  fi
  # pnpm ships only via corepack here; store prune drops unreferenced packages.
  if command -v corepack >/dev/null 2>&1; then
    timeout 120 corepack pnpm store prune >/dev/null 2>&1 && log "pruned unreferenced pnpm store packages"
  fi
  uv_bin=$(command -v uv 2>/dev/null || printf '%s' "$HOME/.local/share/mise/shims/uv")
  if [ -x "$uv_bin" ]; then
    "$uv_bin" cache prune >/dev/null 2>&1 && log "pruned dangling uv cache entries"
  fi
  rm -rf "$HOME/.npm/_npx"/* 2>/dev/null || true
  log "cleared npx cache"
  if command -v npm >/dev/null 2>&1; then
    npm cache verify >/dev/null 2>&1 && log "verified npm cacache"
  fi
fi

sweep_old "$HOME/.npm/_cacache"
sweep_old "$HOME/.cache/pnpm"
sweep_old "$HOME/.omp/agent/cache"
sweep_old "$HOME/.omp/cache"
sweep_old "$HOME/.omp/logs"
# Chrome caches only; profile state (cookies, history, logins) stays.
# Caches sit under each profile dir (Default/, etc.), not just the root.
for root in "$HOME/.config/google-chrome" "$HOME/.config/google-chrome-headless" \
  "$HOME/.cache/google-chrome" "$HOME/.cache/google-chrome-headless"; do
  for sub in Cache "Code Cache" GPUCache "Crash Reports"; do
    sweep_old "$root/$sub"
    for profile in "$root"/*; do
      sweep_old "$profile/$sub"
    done
  done
done

log "home PVC: $(df -h "$HOME" 2>/dev/null | awk 'NR == 2 {print $4" free ("$5" used)"}')"

log ""
log "deleted $deleted_total branch(es), kept $kept_total"
[ "$DRY_RUN" = 1 ] && log "(dry run)"
exit 0
