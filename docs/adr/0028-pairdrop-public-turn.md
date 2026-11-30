# PairDrop relay: LAN coturn on Multus, public coturn on the VPS

**Status:** accepted
**Date:** 2026-11-30

PairDrop's signaling works over HTTPS/WebSocket, but WebRTC media needs a UDP
path. The in-cluster coturn advertised relay candidates as
`192.168.42.102:10000-20000` while the `pairdrop-coturn-lb` Service exposed only
`3478`. Cilium's eBPF LB forwards only declared service ports, so every
peer→relay packet was dropped. Same-LAN direct ICE never used the relay, which
masked the gap; cross-VLAN and remote transfers fell back to it and failed.

## Decision

- Attach the pairdrop pod to a new Multus `lan` network (macvlan on `bond0`,
  VLAN 5) at `192.168.5.240`. Bind coturn's listeners and relay range to that
  address. Relay traffic stays on the LAN and bypasses Cilium's LB.
- Run a second coturn on the VPS (`198.23.244.18`, host network, port `3479`,
  relay range `20000-20099`). The VPS is the only public UDP endpoint; the
  towonel path carries TCP/443 only.
- Expose PairDrop on `envoy-external` (`air.t0m.co`) with `RATE_LIMIT=true`.
- Both coturn instances share the aKeyless TURN credentials. The cluster reads
  them from `/default/pairdrop`; the VPS reads them as text secrets
  `docker/vps-coturn/{username,password}`.

## Alternatives

- **Expose the relay range on the LB Service.** Rejected: coturn's relay
  sockets live in the pod netns, so relayed packets leave with the pod/node
  source IP, not the VIP, and peers drop the mismatch.
- **Port-forward the home WAN to the cluster coturn.** Rejected: the home WAN
  is not the ingress path (the VPS is), and a dynamic/CGNAT WAN would make
  `--external-ip` unstable.
- **No coturn (STUN only), as some home-ops repos run it.** Rejected: it only
  works when both peers have a direct path; the user's networks need relay.

## Consequences

- PairDrop is publicly reachable without auth. Files remain peer-to-peer; the
  server stores nothing, but the signaling endpoint and TURN credentials are
  public. Rate limiting is on.
- Two coturn instances must be rotated together: `/default/pairdrop` (cluster)
  and `docker/vps-coturn/*` (VPS).
- VPS UFW must allow `3479/tcp`, `3479/udp`, and `20000:20099/udp`; coturn
  avoids `3478/udp` and `10001/udp`, which the UniFi container already
  publishes. The VPS coturn denies private/multicast peer ranges and caps
  allocations at 100 total / 50 per user.
- The `lan` macvlan address must stay outside the VLAN 5 DHCP pool.
