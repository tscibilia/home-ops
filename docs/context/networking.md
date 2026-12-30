# Networking

## ⚠️ Gotchas & Interactions

- **DNS source partitioning:** `external-dns` writes to Cloudflare; `unifi-dns` writes to UniFi LAN. The `service` source is UniFi-only. Gateway annotations create split-horizon LAN entries — not a Cloudflare conflict.
- **BGP peerAddress is the VLAN5 gateway, not the router-id:** UDM-Pro BGP router-id is `192.168.1.1` but it sources connections from `192.168.5.1` (its VLAN5 interface). `CiliumBGPClusterConfig` must use `peerAddress: 192.168.5.1`. Using `192.168.1.1` will fail — Cilium rejects connections from the wrong source IP.
- **No HTTP/3 on either gateway, and don't re-add it:** the `envoy` ClientTrafficPolicy needs `proxyProtocol` for towonel, and Envoy cannot apply PROXY protocol to a QUIC listener. Setting both makes the UDP listener invalid; Envoy rejects it silently and serves its last good config forever, so a new `SecurityPolicy` lands on the TCP listener only and forward auth doesn't run over HTTP/3. ([ADR-0016](../adr/0016-no-http3-on-envoy-gateways.md))
- **Tailscale state secrets are not ExternalSecrets:** `ts-ai3090-node-0` and `operator` are written by `tailscaled` and the operator themselves. ESO must never template `_current-profile`, `_profiles`, `_machinekey` or `profile-*` into either — an hourly refresh replays a stale profile, the device re-registers under a new identity, and the pod crash-loops on `invalid key`. Credentials live in separate ESO-managed secrets: `ts-ai3090-node-authkey` for the node, `tailscale-operator-secret` (OAuth) for the operator.
- **Don't set `TS_DEBUG_MTU` in the ProxyClass:** 1280 is already tailscaled's default TUN MTU, so the override changed nothing and the operator logs a warning that custom Tailscale env vars may break in future releases.
- **BGP CRDs are feature-gated:** They only install when `bgpControlPlane.enabled: true` in the Helm chart. Enabling it in an existing cluster via Flux causes a dry-run deadlock (the Kustomization validates `networks.yaml` before the HelmRelease upgrades). Fix: `kubectl apply -n kube-system -f kubernetes/apps/kube-system/cilium/app/helmrelease.yaml --server-side --field-manager=kustomize-controller` to break the cycle.
- **Cilium replaces kube-proxy with eBPF:** use the `cilium` CLI for network debugging; the iptables/kube-proxy paths do not exist.
- **The WAN is CGNAT:** the UDM's PCP/PMP mapping reports `100.35.75.195` (inside `100.64.0.0/10`), and STUN from the LAN returns the same address. There is no inbound port forward and no hairpin, so any app needing an inbound UDP path needs a relay on a LAN address instead.

## Gateways

| Gateway          | Namespace | Use case             |
| ---------------- | --------- | -------------------- |
| `envoy-internal` | `network` | LAN-only apps        |
| `envoy-external` | `network` | Internet-facing apps |

Domain variable: `${SECRET_DOMAIN}` (from `cluster-secrets` Secret).

## TLS and post-quantum key exchange

Both gateways accept TLS 1.2 and above, with TLS 1.3 preferred. The shared `envoy` ClientTrafficPolicy pins `ecdhCurves` to `X25519MLKEM768`, then `X25519`, then `P-256`, so TLS 1.3 clients negotiate hybrid post-quantum key exchange; TLS 1.2 clients fall back to `X25519`/`P-256`. Envoy 1.39 needs the explicit list; 1.40 includes the hybrid group in its defaults. Certificates are ECDSA P-384. The VPS `caddy-l4` image already negotiates the hybrid group for its own vhosts, and SNI-passthrough traffic terminates at Envoy. ([ADR-0030](../adr/0030-post-quantum-tls.md), floor lowered in [ADR-0032](../adr/0032-lower-envoy-tls-floor.md))

## HTTPRoute Pattern

Routes are **inline in the HelmRelease** `values.route` block — no separate HTTPRoute manifest. Exceptions: charts that can't template routes (`cilium`'s hubble-ui, `flux-webhook`, `kopiur`, `grafana-operator`) and routes needing path-level auth (e.g., `prometheus-remote-write`) use a standalone `httproute*.yaml` file. ([ADR-0002](../adr/0002-flux-repository-conventions.md))

```yaml
# values section of HelmRelease
route:
    app:
        hostnames: ["${GATUS_SUBDOMAIN}.${SECRET_DOMAIN}"]
        parentRefs:
            - name: envoy-internal # or envoy-external
              namespace: network
        rules:
            - backendRefs:
                  - identifier: app
                    port: *port # YAML anchor ref to port defined earlier in values
```

## WebRTC / TURN (PairDrop)

PairDrop shows a device only once `peer-connected` fires, which needs the
WebRTC data channel — a peer that joins the room but never connects is
invisible. Same-LAN pairs have no direct path here: Firefox obfuscates its host
candidate to a `.local` mDNS name that iOS Safari cannot resolve, the CGNAT WAN
makes `srflx` useless between two peers behind it, and a Windows client whose
network is classified `Public` drops the peer's inbound ICE checks outright
(Zen's firewall rules are `Private` only). A coturn Deployment relays on a
Multus `lan` address (`192.168.5.240:3478`, UDP `10000-10099`), so each peer only
needs an outbound allocation and no client setting matters. `RTC_CONFIG`
(secret `pairdrop-turn`, built by ESO from the shared `password32` generator and
pushed to aKeyless `/default/pairdrop-turn` as the durable record) advertises
Google STUN plus that relay
([ADR-0031](../adr/0031-pairdrop-lan-turn.md)). PairDrop depends on
`multus-networks`, and a `pairdrop-coturn-netcheck` CronJob waits for Multus
readiness on the node before deleting the coturn pod when its Multus
`network-status` lacks the current pod IP or the `network/lan` (`192.168.5.240`)
attachment, so the next pod reattaches `net1` after the node-boot race.
`WS_FALLBACK` does not help: v1.11.3 only builds a `WSPeer` for peers without
WebRTC support; two real browsers always get an `RTCPeer`, and a failed ICE
connection is only logged. Off-LAN pairs still fail — the relay is not
reachable from the internet.

Netcheck runs every minute with bounded `--request-timeout=15s` on its
`kubectl` calls (a stalled API must fail the run, not hit
`activeDeadlineSeconds`) and an explicit kubeconfig written from the projected
ServiceAccount token/CA (in-cluster detection fell back to `localhost:8080` in
the pod), and `failedJobsHistoryLimit: 0` so a one-off failure is not pinned in
`kubectl get jobs` forever. Its failure signal is instead
`PairdropCoturnNetcheckNotSuccessful`, alerting when
`kube_cronjob_status_last_successful_time` is over 5 minutes old.

The route is public, with no auth gate. With the XFF pin below, discovery is
one global room for every visitor.

PairDrop groups peers by the client IP it sees in `X-Forwarded-For`. Any address
it treats as private (`10/8`, `172.16/12`, `192.168/16`) collapses to room
`127.0.0.1`, but the tunnel address off-LAN clients arrive on does not, so LAN
and remote browsers ended up in different rooms. The route pins the header to
`10.42.0.1` for the PairDrop backend only.

## Gatus Health Monitoring

The `gatus-sidecar` runs with `--auto-httproute --enable-httproute --enable-service`. **No annotation or action is needed** — it auto-discovers every HTTPRoute automatically.

**Exception — apps using the `auth` component:** the tinyauth redirect means the route never returns 200, so monitoring has to move from the route to the service. The annotations are in `components.md` → `auth`.

**Intentionally unmonitored:** `flux-operator` (`flux.${SECRET_DOMAIN}`) and `kopia-ui` (`kopia.${SECRET_DOMAIN}`) have no service-side Gatus swap — the flux-operator chart has no service-annotation value, and `nas-kopia-ui` is created by the kopiur operator outside this repo. Route monitoring is disabled for both; they are monitored only by their pod probes.

## DNS

- `external-dns` manages Cloudflare DNS records automatically from HTTPRoute annotations.
- `external-dns` does **not** create wildcard records. `*.s3.${SECRET_DOMAIN}` (rustfs virtual-hosted-style S3 addressing) is a manual Cloudflare record, pointing at the same target as `s3.${SECRET_DOMAIN}`.
- Internal DNS: CoreDNS + `unifi-dns` for `.internal` hostnames.
