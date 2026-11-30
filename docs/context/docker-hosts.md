# Docker Hosts

## ⚠️ Gotchas & Interactions

- **aKeyless secret format:** Use JSON format (`{"key":"value"}`) for secrets with multiple key/value pairs. Use text format for single-value secrets. Wrong format = secret parsed incorrectly at runtime.
- **Docker network isolation:** Services can only communicate if on the same named Docker network. The default bridge network does not span compose projects.
- **Ansible on TrueNAS/clonenas — no `community.docker.*`:** TrueNAS SCALE's system Python is locked down; `pip` is unavailable so the `docker` SDK can't be installed. Use `ansible.builtin.shell` + raw `docker`/`docker compose` CLI instead of `docker_compose_v2`, `docker_container_info`, etc. (VPS runs Ubuntu — SDK installs fine there, so `community.docker.*` is fine on VPS.)
- **Ansible on TrueNAS/clonenas — no `ansible.builtin.cron`:** TrueNAS SCALE may not honour `/etc/cron.d`. Register cron jobs via `midclt call cronjob.create` (TrueNAS API) — see the shell task pattern in `ansible/truenas/playbook.yaml`.
- **VPS SSH:** Always use `ssh -i ~/.ssh/home-ops -p 22222 ubuntu@vps.internal`. Port 22222, key `~/.ssh/home-ops`, user `ubuntu`.
- **Ansible playbooks use `hosts: all`:** Run with `--limit <group>` (e.g. `--limit vps`, `--limit clonenas`) to avoid running against unintended hosts.
- **`nut-upsd` config paths:** mount custom NUT configs at `/etc/nut/local/*`, not `/etc/nut/*` — the image's entrypoint copies `local/` verbatim but appends a generated `[$NAME]` UPS section to the latter, yielding two drivers for one USB device and a crash loop.
- **doco-cd's own stack must not use a default Compose filename:** the base deploy config auto-discovers `docker/<host>` at depth 1 and doco-cd's `IgnoreDirs` does not cover hidden directories, so a file named `compose.yaml` (or `compose.yml`, `docker-compose.yml`, `docker-compose.yaml`) under `.doco-cd/` would be discovered a second time under the stack name `.doco-cd` and create a second Compose project beside the running one. The self stack is therefore `doco-cd.compose.yaml`, listed explicitly in `compose_files`.

Non-Kubernetes Docker hosts managed via **doco-cd** (GitOps pull-based CD). Each host runs doco-cd, which polls this repo hourly and applies `docker compose up -d` for every numbered stack — including the stack that holds its own container, which it updates in place through a zero-downtime `scale_out` handover.

## Hosts

### truenas

Path: `docker/truenas/`

<!-- BEGIN GENERATED: stacks:truenas -->

| #   | Service                   | Compose file                       |
| --- | ------------------------- | ---------------------------------- |
| 01  | tailscale                 | `01-tailscale/docker-compose.yaml` |
| 02  | scrutiny (collector)      | `02-scrutiny/docker-compose.yaml`  |
| 03  | node-exporter, fluent-bit | `03-exporters/docker-compose.yaml` |

<!-- END GENERATED: stacks:truenas -->

NAS role: primary storage. Exports the media library (mounted directly by media apps) and the share backing the `nfs-share` storage class.

### clonenas

Path: `docker/clonenas/`

<!-- BEGIN GENERATED: stacks:clonenas -->

| #   | Service                               | Compose file                       |
| --- | ------------------------------------- | ---------------------------------- |
| 01  | matchbox                              | `01-matchbox/docker-compose.yaml`  |
| 02  | scrutiny (collector)                  | `02-scrutiny/docker-compose.yaml`  |
| 03  | node-exporter, fluent-bit, nut-server | `03-exporters/docker-compose.yaml` |

<!-- END GENERATED: stacks:clonenas -->

clonenas role: backup NAS (pools: `vault`, `media`). sysadmin home: `/mnt/vault/sysadmin`. Ansible: `ansible/clonenas/playbook.yaml`.

### vps

Path: `docker/vps/`

<!-- BEGIN GENERATED: stacks:vps -->

| #   | Service                                     | Compose file                           |
| --- | ------------------------------------------- | -------------------------------------- |
| 01  | caddy-l4                                    | `01-caddy-l4/docker-compose.yaml`      |
| 02  | towonel                                     | `02-towonel/docker-compose.yaml`       |
| 03  | crowdsec (engine; host bouncer via Ansible) | `03-crowdsec/docker-compose.yaml`      |
| 04  | unifi                                       | `04-unifi/docker-compose.yaml`         |
| 05  | node-exporter, fluent-bit, prometheus-agent | `05-observability/docker-compose.yaml` |
| 06  | unifi-backup (restic→B2), ofelia scheduler  | `06-unfbkup/docker-compose.yaml`       |
| 07  | coturn                                      | `07-coturn/docker-compose.yaml`        |

<!-- END GENERATED: stacks:vps -->

VPS role: towonel hub/edge ingress gateway (DNS-only → VPS:443 → SNI split → towonel tunnel → in-cluster `envoy-external`, which terminates TLS), UniFi controller, public WebRTC TURN relay for PairDrop. Ansible bootstrap (`ansible/vps/playbook.yaml`) provisions only the `/opt/doco-cd/` config directory, its three secret files, and the external `edge` network and `doco-cd_data` volume; doco-cd deploys every stack — including its own, from `docker/vps/.doco-cd/doco-cd.compose.yaml` — via its own git clone of the repo. ([ADR-0015](../adr/0015-towonel-over-pangolin.md), [ADR-0028](../adr/0028-pairdrop-public-turn.md))

[`docker/vps/MIGRATION.md`](../../docker/vps/MIGRATION.md) — read before renaming a stack directory, editing an inline `configs:` block, debugging a missing certificate, changing ufw or `DOCKER-USER` rules, or touching `towonel-agent`. Traps and reasons only; the live architecture is in `docker/vps/README.md`.

## doco-cd GitOps Pattern

Services are numbered (`01-`, `02-`) for apply order. To add a service: create a new numbered directory with `docker-compose.yaml` and commit — doco-cd polls and applies automatically.

doco-cd also deploys **its own stack**, from `docker/<host>/.doco-cd/doco-cd.compose.yaml`, registered as a second deploy-config document in `docker/<host>/.doco-cd.yaml`. A bump to that file is therefore an ordinary deployment: doco-cd starts a successor container, waits for it to report healthy, then retires itself — no downtime, and no host-side cron. Nothing on the host describes the stack any more: Ansible provisions only the config directory, the secret files it mounts, and the external network and data volume.

`working_dir` is relative to the **repository root**, not to `DEPLOY_CONFIG_BASE_DIR`, and the top-level `name: doco-cd` in that compose file must keep matching the `name:` of its deploy config — doco-cd recognises the stack holding its own container by the `com.docker.compose.project` and `com.docker.compose.service` labels.

## aKeyless on Docker Hosts

VPS, truenas and clonenas each run an aKeyless proxy sidecar + doco-cd webhook secret provider. Secrets are injected as environment variables for `${VAR}` substitution in compose files.

The sidecar image is [`tscibilia/akeyless-proxy`](https://github.com/tscibilia/akeyless-proxy) — a separate repo, pinned by digest in each host's `.doco-cd/doco-cd.compose.yaml`. Hosts no longer build it; there is no per-host `Dockerfile` or `proxy.py`. VPS sets `PROXY_KEEPALIVE: "1"` (high secret volume); the two NAS hosts deliberately leave it unset (low volume — the idle timeout logs a false error per connection).

**Secret mapping lives in `docker/vps/.doco-cd.yaml`** — `external_secrets` section. This is the ONLY place to declare which env vars map to which aKeyless paths. Compose files just use `${VAR}` in `environment:`. If an env var is missing at runtime, check `.doco-cd.yaml` first.

```yaml
external_secrets:
    MY_VAR:
        store_ref: akeyless
        remote_ref:
            key: docker/vps-<project>/<secret-name>
```

**Important**: aKeyless secrets on VPS Docker hosts must be individual **text** secrets (one value per secret). JSON-format secrets are not used here.
