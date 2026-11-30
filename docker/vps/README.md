# VPS

A single Ubuntu VPS (`198.23.244.18`, `vps.internal`) acting as the public
ingress gateway for the home-ops cluster and host for the UniFi Network
Application. Everything here is deployed and kept in sync by
[doco-cd](https://github.com/kimdre/doco-cd) — a GitOps pull agent that runs
on the VPS itself and reconciles each stack against this repo on a 1-hour
poll cycle.

## Architecture

DNS for the public hostnames is **DNS-only** (not Cloudflare-proxied), so
clients connect straight to the VPS on port 443. `caddy-l4` owns that port and
splits traffic by TLS SNI without decrypting it: VPS-local hostnames terminate
at Caddy, everything else is forwarded raw to the towonel edge. TLS therefore
terminates at the in-cluster gateway, not here.

```mermaid
graph LR
    client[Internet client] -->|443 TLS| caddy[caddy-l4\nVPS:443 SNI split]
    caddy -->|VPS-local SNI| local[Caddy vhosts\ntun. and unf.]
    caddy -->|everything else\nPROXY v2, no decrypt| edge[towonel edge\n:4443]
    edge <-->|iroh QUIC 51820/udp| agent[towonel-agent\nin-cluster pod]
    agent --> envoy[envoy-external\nk8s gateway]
    envoy --> apps[Cluster apps]
```

`caddy-l4` owns `443` and `4443`. `towonel-hub` owns `51820/udp` and publishes
its hub and edge metrics on loopback only. The UniFi container publishes its own
device ports (`8080`, `8843`, `6789`, `3478/udp`, `10001/udp`) directly.
`coturn` uses host networking on `3479/tcp+udp` with relay range
`20000-20099/udp`, avoiding the UniFi-published `3478` and `10001`.

The UniFi UI is served on **both** ports from one site block. `https://unf.t0m.co`
is the browser URL and rides the layer4 SNI path; `:4443` is bound directly and
is what the UniFi iOS app needs — it treats port 443 as a UniFi OS console and
probes `/proxy/network/*`, which a standalone Network Application does not serve.

The towonel binary runs the hub (control plane) and the edge (data plane) in one
process. The agent **dials out** from the cluster, so no inbound port is needed
on the cluster side.

```mermaid
graph TD
    subgraph VPS Docker network: edge
        caddy[caddy-l4 :443 :4443]
        towonel[towonel-hub\nhub + edge, one process]
        unifi[unifi-network-application]
        dococd[doco-cd]
    end
    caddy -->|PROXY v2| towonel
    caddy -->|unf. vhost\nHTTPS, Host preserved| unifi
```

## Stacks

All stacks join the external `edge` Docker network so containers can resolve
each other by name regardless of which compose project they belong to. Unlike
the network it replaced, `edge` is provisioned by Ansible
(`ansible/vps/playbook.yaml`, tag `network`) rather than by a stack — so it
survives any stack being removed.

Directories are numbered by dependency order — `caddy-l4` owns the public
listeners and must come up first, `towonel` is the tunnel it feeds, and
`crowdsec` watches both.

| #   | Directory           | Services                                    | Data path       |
| --- | ------------------- | ------------------------------------------- | --------------- |
| 01  | `01-caddy-l4/`      | caddy-l4 (SNI splitter, UniFi vhost)        | —               |
| 02  | `02-towonel/`       | towonel-node (hub + edge)                   | `/opt/towonel/` |
| 03  | `03-crowdsec/`      | crowdsec engine (LAPI on 127.0.0.1:8088)    | —               |
| 04  | `04-unifi/`         | unifi-network-application, unifi-db (mongo) | `/opt/unifi/`   |
| 05  | `05-observability/` | node-exporter, fluent-bit, prometheus-agent | —               |
| 06  | `06-unfbkup/`       | restic (UniFi → B2), ofelia (scheduler)     | —               |
| 07  | `07-coturn/`        | coturn (public WebRTC TURN relay)           | —               |

## Monitoring

`prometheus-agent` remote-writes to the cluster. Host-networked and loopback
targets are static jobs; everything else is discovered from the Docker socket
by the `docker` job. `coturn` is host-networked, so it is a static
`localhost:9641` job in `config/scrape_configs.yml`. A bridge-networked
container opts in with three labels — no edit here, and no published port,
since the agent reaches it on its `edge` bridge IP:

```yaml
labels:
    prometheus.scrape: "true"
    prometheus.port: "9120"
    prometheus.job: "doco-cd"
```

> [!NOTE]
> Prefer a metrics endpoint over log scraping. `doco-cd` (`:9120`), `crowdsec`
> (`:6060`) and towonel export their own health, and the alerts in
> `kube-prometheus-stack/app/scrapeconfigs/prometheusrule.yaml` use those.

`fluent-bit` derives `container_log_{errors,warnings}_total` only for the
containers with no metrics endpoint — the UniFi application, `akeyless-proxy`,
`ofelia` and `restic`. Logs are discarded afterwards (`[OUTPUT] Name null`),
so a firing alert can only be investigated with `docker logs` on the host.

> [!WARNING]
> The regexes match a **log level marker**, not the word "error" — a bare
> `(?i)error` also matches prose like `Broken pipe (os error 32)` on a WARN
> line. Some containers also log ordinary events _at_ error level (caddy's
> scanner probes and client disconnects); those are dropped by name in the
> grep `Exclude` list. Re-check any change against real output:
> `docker logs <c> --since 24h | grep -cE '<regex>'`.

### Why these configs are files, not inline

doco-cd force-recreates a service when a **file** it references changes, but
skips inline configs — `internal/docker/compose.go` leaves the changed-service
scan with `if c.File == "" { continue }`. Compose recreates on neither form
(its `config-hash` covers neither), so an inline edit deploys the stack and
leaves the old container running. That is how a fluent-bit regex fix once
went live in git without reaching the running process.

> [!IMPORTANT]
> Only `content` interpolates `${VAR}`, and those blocks will **not**
> auto-recreate — hence `prometheus.yml` keeps just `global` and
> `remote_write` inline, loading its jobs from `config/scrape_configs.yml` via
> `scrape_config_files`. After editing an inline block, force-recreate with
> `docker rm -f <container>`; the `die` reconciler restores it in seconds.

`force_recreate: true` is not the fix — it bypasses the unchanged-skip
(`stage_2_pre-deploy.go`), recreating the stack on every hourly poll.

## GitOps — doco-cd

[`.doco-cd.yaml`](.doco-cd.yaml) is the doco-cd configuration. It tells the
agent to pull `https://github.com/tscibilia/home-ops.git` (main) every hour
and apply every `docker-compose.yaml` found under `docker/vps/`. Secrets are
injected at deploy time by the aKeyless HTTP proxy running alongside doco-cd
(image [`ghcr.io/tscibilia/akeyless-proxy`](https://github.com/tscibilia/akeyless-proxy),
pinned by digest in [`.doco-cd/doco-cd.compose.yaml`](.doco-cd/doco-cd.compose.yaml)).

The agent also reconciles on `unhealthy` and `die` container events — a
crashed container triggers an immediate re-apply without waiting for the
hourly poll.

> [!IMPORTANT]
> doco-cd has **no force-deploy API or webhook** configured. To trigger an
> immediate reconcile, restart the agent with `just ansible restart-doco-cd vps`
> (the container is Compose-named `doco-cd-doco-cd-N` and the suffix increments
> on every self-update, so it is resolved by label — never by name); otherwise
> wait up to 60 minutes for the next poll.

> [!NOTE]
> Reconciliation on `die` events means a manual `docker compose down` of a stack
> that is still present in git will be undone — doco-cd brings it straight back.
> To remove a stack for good, delete its directory from this repo and let
> `auto_discovery.delete` tear it down.

> [!NOTE]
> doco-cd manages **its own stack** too: [`.doco-cd/doco-cd.compose.yaml`](.doco-cd/doco-cd.compose.yaml)
> is deployed by doco-cd itself, so editing it hands over through `scale_out`
> with no downtime. Only what doco-cd cannot create for itself lives outside the
> repo — the `/opt/doco-cd/` config directory, its three secret files, and the
> external `edge` network and `doco-cd_data` volume, all provisioned by
> [`ansible/vps/playbook.yaml`](../../ansible/vps/playbook.yaml). There is no
> host-side cron and no host-side compose file any more.
>
> The file is deliberately not named `compose.yaml`: auto-discovery scans
> `docker/vps` at depth 1 without skipping hidden directories, so a default
> Compose filename under `.doco-cd/` would be discovered a second time as a
> `.doco-cd` stack. Keep it listed explicitly in `compose_files`.

## Secrets

All secrets are stored as individual text-based static secrets in aKeyless
(not JSON objects — the proxy extracts them by key and the wrong format
causes silent misparse). See [`.doco-cd.yaml`](.doco-cd.yaml) for the full
mapping. Key paths:

| Secret                   | aKeyless path                                                |
| ------------------------ | ------------------------------------------------------------ |
| towonel hub identity/KEK | `docker/vps-towonel/identity-key`, `.../hub-kek`             |
| towonel invite/operator  | `docker/vps-towonel/invite-hash-key`, `.../operator-api-key` |
| towonel hub link PSK     | `docker/vps-towonel/hub-link-psk`                            |
| towonel hub hostname     | `docker/vps-towonel/hub-hostname`                            |
| Caddy ACME email         | `docker/vps-towonel/acme-email`                              |
| UniFi hostname (vhost)   | `docker/vps-unifi/hostname`                                  |
| Primary domain           | `docker/secret-domain`                                       |
| Prometheus remote-write  | `docker/vps-prometheus/username`, `.../password`             |
| UniFi Mongo credentials  | `docker/vps-unifi/mongo-*`                                   |
| UniFi restic/B2 backup   | `docker/vps-unifi/restic-*`, `docker/vps-unifi/b2-*`         |
| CrowdSec bouncer key     | `docker/vps-crowdsec/bouncer-api-key`                        |
| CrowdSec console enrol   | `docker/vps-crowdsec/enroll-key`                             |
| PairDrop TURN creds      | `docker/vps-coturn/username`, `.../password`                 |

## SSH access

```
ssh -i ~/.ssh/home-ops -p 22222 ubuntu@vps.internal
```

Port 22222 is the host sshd port. Port 22 is unused and closed in ufw — the
tunnel that used to forward it is gone.

> [!WARNING]
> Ubuntu uses **systemd socket activation** (`ssh.socket`) for sshd. The
> `Port` directive in `/etc/ssh/sshd_config` is ignored — the socket unit
> controls which port sshd listens on. `systemctl restart ssh` does **not**
> rebind the port. See [Troubleshooting](#sshd-reverts-to-port-22-after-reboot)
> to fix it.

## Troubleshooting

### sshd reverts to port 22 after reboot

**Symptom:** `ssh -p 22222 ubuntu@vps.internal` times out; port 22 answers
instead. `systemctl restart ssh` does not fix it.

**Cause:** Ubuntu uses `ssh.socket` for socket-based activation. The socket
unit binds the port, not sshd itself — so `Port 22222` in `sshd_config` is
ignored until socket activation is reconfigured.

**Fix (requires root in VNC or a working sudo session):**

```bash
# Override the socket unit to listen on 22222 instead of 22
systemctl edit ssh.socket
```

Add the following and save:

```ini
[Socket]
ListenStream=
ListenStream=22222
```

Then apply:

```bash
systemctl daemon-reload
systemctl restart ssh.socket
```

Verify port 22222 is now listening before closing the VNC session:

```bash
ss -tlnp | grep 22222
```

> [!TIP]
> Adding `ListenStream=` (empty) before the new value is required — it clears
> the inherited default of `22` from the base unit. Without it, sshd listens
> on **both** ports.

---

### Cannot SSH to VPS (all ports refused)

If both port 22 and 22222 are unreachable, use the VPS provider's VNC/console
(RackNerd control panel). Once logged in as root:

1. Check sshd is running: `systemctl status ssh`
2. Check which ports are listening: `ss -tlnp | grep ssh`
3. Fix the socket unit as described above
