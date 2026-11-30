# PairDrop relay: public coturn on the VPS

**Status:** accepted
**Date:** 2026-11-30

PairDrop's signaling works over HTTPS/WebSocket, but WebRTC media needs a UDP
path. An in-cluster coturn advertised relay candidates on the Cilium LB VIP,
whose Service exposed only `3478`; Cilium forwards only declared service ports,
so every peer→relay packet was dropped. Same-LAN direct ICE never used the
relay, which masked the gap; cross-VLAN and remote transfers fell back to it
and failed.

## Decision

- Run coturn on the VPS (`198.23.244.18`, host network, port `3479`, relay
  range `20000-20099`). The VPS is the only public UDP endpoint; the towonel
  path carries TCP/443 only.
- Do not run a coturn in the cluster. The VPS instance relays for both LAN and
  remote peers; a second relay is not worth the extra surface to operate.
- Expose PairDrop on `envoy-external` (`air.t0m.co`) with `RATE_LIMIT=true`.
- The cluster reads the TURN credentials from `/default/pairdrop`; the VPS
  reads them as text secrets `docker/vps-coturn/{username,password}`.

## Alternatives

- **Expose the relay range on a cluster LB Service.** Rejected: coturn's relay
  sockets live in the pod netns, so relayed packets leave with the pod/node
  source IP, not the VIP, and peers drop the mismatch.
- **Run a LAN coturn on a Multus address.** Rejected for now: it keeps same-LAN
  relay local, but adds a second relay to rotate and operate; the VPS covers
  both cases. Revisit if LAN relay latency or WAN independence becomes a
  requirement.
- **Port-forward the home WAN to a cluster coturn.** Rejected: the home WAN is
  not the ingress path (the VPS is), and a dynamic/CGNAT WAN would make
  `--external-ip` unstable.
- **No coturn (STUN only), as some home-ops repos run it.** Rejected: it only
  works when both peers have a direct path; the user's networks need relay.

## Consequences

- Same-LAN relay goes through the VPS: it depends on the UDM hairpin NAT and
  the WAN path, and uses home upload/VPS bandwidth for large files. Direct P2P
  still normally wins on the LAN.
- PairDrop is publicly reachable without auth. Files remain peer-to-peer; the
  server stores nothing, but the signaling endpoint and TURN credentials are
  public. Rate limiting is on. Forward auth (`components/auth`) or
  Tailscale-only ingress are the follow-ups if that changes.
- Rotate `/default/pairdrop` (cluster) and `docker/vps-coturn/*` (VPS) together.
- VPS UFW must allow `3479/tcp`, `3479/udp`, and `20000:20099/udp`; coturn
  avoids `3478/udp` and `10001/udp`, which the UniFi container already
  publishes. The VPS coturn denies private/multicast peer ranges and caps
  allocations at 100 total / 50 per user.
