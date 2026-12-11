# Networking

## ⚠️ Gotchas & Interactions

- **DNS source partitioning:** `external-dns` writes to Cloudflare; `unifi-dns` writes to UniFi LAN. The `service` source is UniFi-only. Gateway annotations create split-horizon LAN entries — not a Cloudflare conflict.
- **BGP peerAddress is the VLAN5 gateway, not the router-id:** UDM-Pro BGP router-id is `192.168.1.1` but it sources connections from `192.168.5.1` (its VLAN5 interface). `CiliumBGPClusterConfig` must use `peerAddress: 192.168.5.1`. Using `192.168.1.1` will fail — Cilium rejects connections from the wrong source IP.
- **No HTTP/3 on either gateway, and don't re-add it:** the `envoy` ClientTrafficPolicy needs `proxyProtocol` for towonel, and Envoy cannot apply PROXY protocol to a QUIC listener. Setting both makes the UDP listener invalid; Envoy rejects it silently and serves its last good config forever, so a new `SecurityPolicy` lands on the TCP listener only and forward auth doesn't run over HTTP/3. ([ADR-0016](../adr/0016-no-http3-on-envoy-gateways.md))
- **Tailscale state secrets are not ExternalSecrets:** `ts-ai3090-node-0` and `operator` are written by `tailscaled` and the operator themselves. ESO must never template `_current-profile`, `_profiles`, `_machinekey` or `profile-*` into either — an hourly refresh replays a stale profile, the device re-registers under a new identity, and the pod crash-loops on `invalid key`. Credentials live in separate ESO-managed secrets: `ts-ai3090-node-authkey` for the node, `tailscale-operator-secret` (OAuth) for the operator.
- **Don't set `TS_DEBUG_MTU` in the ProxyClass:** 1280 is already tailscaled's default TUN MTU, so the override changed nothing and the operator logs a warning that custom Tailscale env vars may break in future releases.
- **BGP CRDs are feature-gated:** They only install when `bgpControlPlane.enabled: true` in the Helm chart. Enabling it in an existing cluster via Flux causes a dry-run deadlock (the Kustomization validates `networks.yaml` before the HelmRelease upgrades). Fix: `kubectl apply -n kube-system -f kubernetes/apps/kube-system/cilium/app/helmrelease.yaml --server-side --field-manager=kustomize-controller` to break the cycle.
- **Cilium replaces kube-proxy with eBPF:** use the `cilium` CLI for network debugging; the iptables/kube-proxy paths do not exist.

## Gateways

| Gateway          | Namespace | Use case             |
| ---------------- | --------- | -------------------- |
| `envoy-internal` | `network` | LAN-only apps        |
| `envoy-external` | `network` | Internet-facing apps |

Domain variable: `${SECRET_DOMAIN}` (from `cluster-secrets` Secret).

## TLS and post-quantum key exchange

Both gateways terminate TLS 1.3 only. The shared `envoy` ClientTrafficPolicy pins `ecdhCurves` to `X25519MLKEM768`, then `X25519`, then `P-256`, so compliant clients negotiate hybrid post-quantum key exchange and TLS 1.2 clients are refused. Envoy 1.39 needs the explicit list; 1.40 includes the hybrid group in its defaults. Certificates are ECDSA P-384. The VPS `caddy-l4` image already negotiates the hybrid group for its own vhosts, and SNI-passthrough traffic terminates at Envoy. ([ADR-0030](../adr/0030-post-quantum-tls.md))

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

PairDrop runs without `RTC_CONFIG`, so the server advertises the image's
built-in ICE config: Google STUN only (`stun:stun.l.google.com:19302`). There
is no TURN relay anywhere; the retired VPS coturn never carried media bytes
([ADR-0024](../adr/0024-pairdrop-stun-only.md)), and a verified LAN↔remote-WiFi
transfer rode on STUN-derived `srflx` candidates. Peers that cannot traverse
(e.g. CGNAT pairs) fail the transfer with a UI error; `WS_FALLBACK` stays off.
Current transfers fail; see #5485.

The route is behind tinyauth (`components/auth`). With the XFF pin below,
discovery is one global room for every authenticated session, so the auth gate
is the only boundary between the internet and the browsers.

PairDrop groups peers by the client IP it sees in `X-Forwarded-For`. Envoy sets
that to each device's LAN IP, so two devices on the same network land in
different rooms and never see each other. The route pins the header to
`10.42.0.1` for the PairDrop backend only; the ext-auth still sees the real
client IP.

## Gatus Health Monitoring

The `gatus-sidecar` runs with `--auto-httproute --enable-httproute --enable-service`. **No annotation or action is needed** — it auto-discovers every HTTPRoute automatically.

**Exception — apps using the `auth` component:** the tinyauth redirect means the route never returns 200, so monitoring has to move from the route to the service. The annotations are in `components.md` → `auth`.

## DNS

- `external-dns` manages Cloudflare DNS records automatically from HTTPRoute annotations.
- `external-dns` does **not** create wildcard records. `*.s3.${SECRET_DOMAIN}` (rustfs virtual-hosted-style S3 addressing) is a manual Cloudflare record, pointing at the same target as `s3.${SECRET_DOMAIN}`.
- Internal DNS: CoreDNS + `unifi-dns` for `.internal` hostnames.
