# PairDrop relays LAN transfers through a LAN-only coturn

**Status:** accepted
**Date:** 2026-12-11
**Amended:** 2026-12-19 (Multus boot race: ordered dependency and coturn netcheck)
**Supersedes:** [ADR-0024](0024-pairdrop-stun-only.md)
**Known issue:** #5485

Same-LAN transfers never connect without a relay. Evidence from the operator's
phone (iOS Safari, `192.168.1.164`) and workstation (Firefox 162,
`192.168.1.196`) on 2026-12-11:

- **No host-candidate path.** Firefox's default
  `media.peerconnection.ice.obfuscate_host_addresses` replaces its host
  candidate with a random `.local` mDNS name; iOS Safari cannot resolve it, so
  Safari's real host candidate has no counterpart to pair with.
- **Inbound UDP is dropped at the workstation.** With the pref off Firefox does
  advertise `192.168.1.196`, but the Ethernet network is classified `Public`
  and Zen's inbound allow rules are `Private` only, so Windows Firewall drops
  the phone's ICE checks while Zen's own checks get through. L2 is fine: the
  phone's randomised MAC is in the workstation's ARP table.
- **No `srflx` path.** The WAN is CGNAT: the UDM answers PCP/PMP with
  `100.35.75.195` (inside `100.64.0.0/10`) and STUN from the LAN returns the
  same address. Two peers behind one CGNAT need hairpin at both the UDM and the
  carrier; a hairpin probe from the LAN to that mapping times out.
- **No relay.** ADR-0024 removed coturn, so ICE has no third path. Its
  "verified transfer" was LAN↔remote, where the two public IPs differ and
  `srflx` works — a same-LAN pair was never covered.
- **Not discovery.** The route pins `X-Forwarded-For` to `10.42.0.1`, so every
  authenticated session lands in PairDrop's private-IP room `127.0.0.1`, and
  Envoy logs show the signaling WebSocket (`101`) open from both devices.
- **`WS_FALLBACK` is not a fallback here.** In v1.11.3 `_createOrRefreshPeer`
  only builds a `WSPeer` when a side reports no WebRTC support; two real
  browsers always get an `RTCPeer`, and a failed ICE connection is only
  logged. The UI shows a peer on `peer-connected`, which requires the data
  channel.

## Decision

- Run coturn as its own controller (a second Deployment in the PairDrop
  HelmRelease, `Recreate` so two pods never hold the same address), attached to
  a new Multus `lan` macvlan (`bond0`, the untagged `192.168.5.0/24` segment the
  nodes live on) at `192.168.5.240`, relaying on UDP `10000-10099`. Separate
  from the app pod so a relay fault cannot take PairDrop down.
- `RTC_CONFIG` comes back, built by ESO from the shared `password32` Password
  generator (`components/secrets`); a `PushSecret` with `IfNotExists` seeds the
  value into aKeyless `/default/pairdrop-turn` as the durable record, so no
  manual secret task is needed. It advertises Google STUN plus
  `turn:192.168.5.240:3478`; the username is the literal `pairdrop`.
- Anonymous TURN is not an option: Chromium refuses an `iceServers` entry with
  a `turn:` URL and no credentials (`InvalidAccessError: Both username and
  credential are required`), so the relay carries a static credential.
- LAN-only. Nothing forwards `192.168.5.240` or the relay range from the
  internet, and no VPS relay is re-added.

## Consequences

- Same-LAN pairs connect over the relay regardless of browser mDNS behaviour or
  client firewall policy, because each peer only makes an outbound allocation to
  `192.168.5.240` and needs no inbound port; the credential is shipped to every
  authenticated browser in `ws-config` (inherent to PairDrop,
  schlagmichdoch/PairDrop#348) but only reaches a private address.
- Off-LAN pairs still fail: the relay is unreachable from the internet, and
  CGNAT blocks `srflx` between two remote peers. A public relay is a separate
  decision.
- If the relay is unreachable the browsers fall back to host and `srflx`
  candidates, so a broken coturn degrades to today's behaviour instead of
  breaking the app.
- coturn exposes Prometheus metrics on `:9641`; relayed bytes there are how the
  fix is verified, since a working transfer is otherwise indistinguishable from
  a direct one.

## Amendment (2026-12-19)

Keep the Multus `lan` attachment and `192.168.5.240` address; do not replace
them with host networking or a Cilium LoadBalancer. Cilium Services forward only
declared ports, so the UDP `10000-10099` relay range still needs the direct LAN
address.

On a node reboot, kubelet can create pod sandboxes after Cilium writes its CNI
config but before the Multus DaemonSet writes `00-multus.conf`. Pods created in
that window miss `net1`, and restarting the container does not recreate the
sandbox. PairDrop's Kustomization depends on `multus-networks`, and the
`pairdrop-coturn-netcheck` CronJob waits for the Multus pod on the coturn node
to be Ready, then deletes the coturn pod when its `network-status` lacks the
current pod IP or the `network/lan` (`192.168.5.240`) attachment. The
Deployment's `Recreate` strategy then starts a fresh pod that reattaches `net1`.
The netcheck uses a dedicated ServiceAccount with a Role in `network` for
get/list pods (to check Multus readiness) and a Role in `default` for
get/list/delete pods; it is scoped by label selector to coturn only. Other
Multus workloads still race the same boot window and need their own check if
they bind their secondary address.
