# Apps Inventory

## ⚠️ Gotchas & Interactions

- **Namespace = directory name:** Verify the `targetNamespace` in the app's `ks.yaml` before referencing it in manifests.
- **kustomization.yaml must include the new app:** When adding a new app, its `ks.yaml` path must be added to `kubernetes/apps/{namespace}/kustomization.yaml` or Flux will never reconcile it.
- **Component flags listed here:** Each app's entry notes which app components it uses (gpu, kopiur, cnpg, zeroscaler, auth). Check before assuming.
- **App components go in ks.yaml:** The five per-app components (`auth`, `cnpg`, `gpu`, `kopiur/backup`, `zeroscaler`) live in `spec.components` of the Flux Kustomization (`ks.yaml`), never in the app's `kustomization.yaml`.
- **Namespace components are not listed here:** `alerts` and `secrets` are declared once per namespace in `kubernetes/apps/{ns}/kustomization.yaml` and apply to every app in it. The `[flags]` below track app components only — see `components.md`.
- **`[auth]` vs `[oidc]`:** `[auth]` = the `components/auth` component (tinyauth forward auth). `[oidc]` = a `PocketIDOIDCClient` CR in the app dir (native OIDC, no component). They are alternatives, not companions — see `security.md`.
- **Forward-auth apps skip Gatus route monitoring:** Apps using the `auth` component sit behind a tinyauth redirect which breaks health checks. Route monitoring is disabled; service monitoring is enabled instead.
- **Paseo worktrees get credentials by link:** `.mise.toml` expects `kubeconfig` and `talosconfig` at the checkout root. The `worktree.setup` hook in the tracked `paseo.json` links them from the project clone, falling back to `/etc/paseo`. A checkout without that hook entry reaches neither Kubernetes nor Talos.
- **Paseo image ships no toolchain:** `ghcr.io/tscibilia/paseo` carries the agent runtimes, `mise`, the akeyless CLI, the base image's `git`, `jq`, `rg`, `curl`, and `python3`, and the secret guards; the home-ops toolchain (`kubectl`, `flux`, `helm`, `talosctl`, `gh`, and the rest) comes from each repository's `.mise.toml`. A tool that is neither pinned nor part of the image baseline is a hard error; `sops` and `go` are in that category. The start wrapper resolves its bootstrap `jq` from `/usr/bin`, so a PVC shim cannot break boot. The image's `mise-ensure` plugin runs `mise install` for a repository's pins on first agent or terminal launch; the `paseo.json` hook only trusts the config and links credentials. The first open of a repository on a fresh PVC blocks on that install; later opens reuse the PVC.
- **Paseo hides OpenCode Go models:** the app's `opencode.json` sets `disabled_providers: ["opencode-go"]`, so Paseo's model picker lists the `opencode` (Zen) models without the OpenCode Go plan's; remove that entry to show the Go models again. The pinned OpenCode ignores the newer `policies` `provider.use`/`deny` form, so keep this key until an image bump to an OpenCode that honors it.
- **Paseo plugins are pinned in GitOps:** `plugins.json` (from `paseo-configmap`) pins each third-party plugin to a Git release tag (resolved to a commit at install) or an npm version; the app container's `postStart` hook backgrounds an installer that applies a pin only when the installed revision or source kind differs, so a registry install is replaced by the explicit source. Readiness does not wait for the install; plugins land asynchronously after the daemon is up. The hook uses `setsid -f` to detach the installer and writes to the container's stdout via `/proc/1/fd/1`, which VictoriaLogs captures. The same hook fails closed if `mise-ensure` is not running after ~120s. `pluginsEnabled` stays true. Renovate tracks both pins against upstream releases; the Git pin stores a release tag that the installer resolves to its commit via `git ls-remote`, so a bump PR appears per release, not per push to `main`. Any bump still needs review — plugins now run inside the pod's gVisor sandbox, so the blast radius narrows, but the pin still governs what gets installed.
- **Paseo branch maintenance:** `/etc/paseo/prune-branches.sh` (from the `paseo-configmap`) fast-forwards each project's local default branch and deletes local branches already merged upstream; the `branch-maintenance` Paseo schedule runs it daily. It skips branches checked out in a worktree, branches with open PRs, and branch tips younger than 24 h. It also maintains the home PVC: `mise prune`/`mise cache prune` (incl. `downloads-cas`), `pnpm store prune`, `uv cache prune`, `npm cache verify`, plus age-gated (`CACHE_AGE_DAYS`, default 30) sweeps of `~/.npm/_cacache`, `~/.cache/pnpm`, omp `agent/cache`/`cache`/`logs`, and Chrome `Cache`/`Code Cache`/`GPUCache`/`Crash Reports` only. Omp sessions and blobs, browsers, Chrome profile state, and omp `run/` are untouched; the script logs free space before and after.
- **Paseo project clones are live state:** the checkouts under `/home/paseo/workspace` live only on the `paseo` PVC, not in Git. A registered project whose directory is missing (deleted to reclaim space, or a PVC restore older than the clone) makes every OMP snapshot spawn in that cwd time out, and paseo caches the error — the chat's OMP model list stays empty until the directory is re-cloned and the daemon restarted. Remove projects through paseo, not by deleting the directory. The separate `paseo-workspace` PVC (worktrees) is outside the snapshot policy; worktrees are regenerable, the clones are not.
- **Paseo runs under gVisor:** the pod sets `runtimeClassName: gvisor`, so it will not start on a node whose Talos schematic lacks the extension ([ADR-0029](../adr/0029-kritika-replaces-konflate-and-pr-reviewer.md)); the sandbox also rules out nested container runtimes such as Docker-in-Docker.
- **Paseo RBAC stops before secret reads:** `paseo-agent` adds pod delete, `deployments/scale`/`statefulsets/scale` (scale only, specs read-only), ExternalSecret reconcile, and kopiur `Snapshot`/`Restore` create on top of cluster read and Flux write; Secrets and ConfigMaps stay unreadable. The `paseo-kopiur-guard` ValidatingAdmissionPolicy denies that SA's mover overrides, repository credential projection, and `Restore` `streamExec` — `streamExec` runs an arbitrary argv in a selected Pod and exposes its env/mounted secrets; `mover` overrides can become privileged in the two `privileged-movers` namespaces. `kopiur snapshot` writes to the backup repository; `just kube restore` suspends Flux, scales the workload to 0, and overwrites the target PVC from the chosen snapshot. Tier 2 (`create pods`, `pods/exec`, `pods/attach`, `pods/portforward` for `browse-pvc`/`debug-node`) is deliberately deferred: exec/attach surfaces env vars and mounted secret files, PVC mounts read app data, port-forward reaches databases. If added, scope it to named app namespaces and decide explicitly about the secret-adjacent verbs instead of treating "no secret values in output" as a blanket RBAC ban.
- **Flux state is Git state:** `kubectl edit` is ephemeral and reverted on the next reconcile — always change `git`. Check failures with `mise && kubectl get ks -A | grep -v True`.

Full list by namespace. The source of truth is `kubernetes/apps/`; the list below is rendered from it by `just docs generate` and checked by `just docs test`. Don't hand-edit it — the one exception is the `_(description)_` after an app name, which is hand-written and preserved across regenerations.

<!-- BEGIN GENERATED: apps -->

## actions-runner-system

- actions-runner-controller

## ai

- comfyui
- hermes _(AI agent gateway — Nous Research)_ [kopiur, oidc]
- kokoro [kopiur]
- litellm _(LLM API proxy)_ [cnpg, oidc]
- litellm-operator
- llmkube _(LLM inference orchestrator)_
- memini _(AI memory/context — pgvector + semantic search)_ [cnpg]
- paseo [kopiur]

## cert-manager

- cert-manager

## cnpg-system

- cloudnative-pg _(CloudNativePG operator + barman-cloud plugin)_
- pg-main

## default

- actual _(budgeting)_ [kopiur, oidc]
- cetranscript _(CE Transcript — custom app)_ [cnpg]
- chaski _(Radarr/Sonarr webhook → Pushover relay)_
- filebrowser _(NFS file share/drive UI)_ [kopiur, oidc]
- forgejo [kopiur, cnpg, oidc]
- homebox _(inventory)_ [kopiur, cnpg, oidc]
- homepage _(dashboard)_ [oidc]
- immich _(photos)_ [gpu, cnpg, oidc]
- kept _(household inventory)_ [kopiur, cnpg, oidc]
- mailflow _(mail account syncer)_ [cnpg, oidc]
- mealie _(recipes)_ [kopiur, cnpg, oidc]
- mindwtr [kopiur, auth]
- obsidian-couchdb _(CouchDB for Obsidian LiveSync)_ [kopiur]
- pairdrop _(airdrop alternative)_
- pgadmin _(PostgreSQL web UI)_ [kopiur]
- radicale _(CalDAV/CardDAV)_ [kopiur]
- rustfs _(S3-compatible object store)_ [kopiur, oidc]
- searxng _(metasearch engine)_
- smtp-relay
- spoolman _(filament tracker)_ [kopiur, auth]
- thelounge _(IRC)_ [kopiur]
- vaultwarden _(Bitwarden)_ [kopiur, oidc]

## dragonfly-system

- dragonfly _(Redis-compatible cache)_

## external-secrets

- external-secrets
- secret-stores _(ClusterSecretStore → akeyless)_

## flux-system

- flux-operator [auth]

## home-automation

- esphome [kopiur]
- home-assistant [kopiur]
- matter-server _(Matter controller)_ [kopiur]
- mosquitto _(MQTT broker)_
- music-assistant _(Music library manager and player bridge)_ [kopiur]
- openwakeword
- otbr _(OpenThread Border Router)_ [kopiur]
- whisper [kopiur]
- zwave [kopiur]

## kopiur-system

- b2-sync _(kopia sync-to rclone CronJob to B2)_
- kopiur _(PVC backup/restore operator)_ [auth]

## kritika-system

- kritika _(AI PR reviewer)_

## kube-system

- cilium _(CNI/eBPF)_ [auth]
- coredns
- csi-driver-nfs
- descheduler _(k8s eviction rules)_
- generic-device-plugin _(TUN/DRI device exposure DaemonSet)_
- gpu-operator
- gvisor
- intel-gpu-resource-driver
- k8tz _(timezone injection admission controller)_
- metrics-server
- reloader
- snapshot-controller
- spegel _(OCI mirror)_

## media

- autobrr _(torrent automation)_ [kopiur, oidc]
- bazarr _(subtitles)_ [kopiur, auth, zeroscaler]
- bookorbit [kopiur, cnpg, zeroscaler, oidc]
- byparr _(Cloudflare challenge solver)_
- cleanrr
- hometube _(yt-dlp UI)_ [kopiur, auth, zeroscaler]
- imagemaid _(Plex image cleanup)_
- kometa _(Plex metadata)_ [kopiur]
- maintainerr _(media deletion rules)_ [kopiur, auth]
- plex [gpu, kopiur, zeroscaler]
- prowlarr _(indexer manager)_ [kopiur, auth]
- qbittorrent [kopiur, zeroscaler]
- qui _(qbittorrent UI)_ [kopiur, zeroscaler, oidc]
- radarr [kopiur, auth, zeroscaler]
- recyclarr _(auto-sync TRaSH Guides)_ [kopiur]
- seanime _(anime library; webtoons plugin pinned via ConfigMap)_ [kopiur, zeroscaler]
- seerr _(Plex request UI)_ [kopiur]
- sonarr [kopiur, auth, zeroscaler]
- tofa _(media server)_ [gpu, kopiur, cnpg]
- tracearr _(Plex/Jellyfin tracker)_ [cnpg]
- trailarr [kopiur, auth]

## network

- certificates
- echo
- envoy-gateway
- external-dns
- greenlight _(custom UniFi network status app)_ [auth]
- multus
- tailscale
- towonel-agent _(VPS tunnel ingress via iroh QUIC — see ADR-0015)_
- unifi-dns

## observability

- exporters/blackbox-exporter
- exporters/nut-exporter
- exporters/nvidia-gpu-exporter
- exporters/plex-exporter
- exporters/prowlarr-exporter
- exporters/qbittorrent-exporter
- exporters/radarr-exporter
- exporters/seerr-exporter
- exporters/sonarr-exporter
- exporters/talos-logs-relay
- fluent-bit
- gatus _(health monitoring)_ [cnpg]
- grafana-operator _(Grafana operator + instance)_ [cnpg, oidc]
- karma _(alertmanager UI)_
- kite [kopiur, cnpg, oidc]
- kromgo
- kube-prometheus-stack
- prometheus-adapter _(external-metrics API for HPA)_
- scrutiny _(SMART disk monitoring)_ [kopiur, auth]
- silence-operator
- termix _(remote SSH and RDP console)_ [kopiur, oidc]
- unpoller _(UniFi metrics)_
- victoria-logs [auth]

## openebs-system

- openebs _(local hostpath CSI)_

## rook-ceph

- ceph-csi-drivers _(Ceph-CSI Driver/OperatorConfig CRs + driver SAs/RBAC; required since rook v1.20)_
- rook-ceph _(Ceph cluster + operator)_

## security

- pocket-id _(OIDC identity provider)_ [kopiur, cnpg]
- tinyauth _(forward-auth proxy)_ [oidc]

## tuppr-system

- tuppr _(Talos upgrade controller)_

<!-- END GENERATED: apps -->
