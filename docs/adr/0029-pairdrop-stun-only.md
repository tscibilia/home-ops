# PairDrop without TURN: image-default STUN only

**Status:** accepted
**Date:** 2026-12-01
**Supersedes:** ADR-0028

ADR-0028 deployed a public coturn on the VPS on the assumption that the user's
networks need a relay. Once deployed, the VPS coturn's Prometheus counters
showed ICE control traffic only — 430 packets processed over its whole life,
five allocation episodes, zero relayed media bytes — including the verified
off-LAN transfer on 2026-12-01, whose 101 s and 208 s WebSocket sessions ran
alongside ~20 KB of TURN control bytes. The relay therefore never carried
anything: STUN-derived `srflx` candidates connected every tested pair, while
the relay cost a public UDP surface and a static credential that had already
leaked and is served to every authenticated browser in the `ws-config` frame.

## Decision

- Drop `RTC_CONFIG` from the PairDrop HelmRelease. Without it the server
  advertises the image's built-in default, Google STUN only
  (`stun:stun.l.google.com:19302`, upstream `server/index.js:42-51`). Delete
  the ExternalSecret, the mounted `rtc_config.json`, and the aKeyless keys
  `docker/vps-coturn/{username,password}` — deletion, not rotation, because no
  asset consumes the credential any more.
- Retire the whole VPS coturn stack: compose directory, doco-cd secret
  mapping, Prometheus scrape job, and the UFW rules `3479/tcp`, `3479/udp`,
  `20000:20099/udp` (removed by hand; the playbook only loses the entries).
- Keep PairDrop on `envoy-external` behind tinyauth (`components/auth`) with
  the `X-Forwarded-For` pin. The pin puts every authenticated client in one
  global room, so the auth gate is the only boundary between internet and LAN
  browsers; WebRTC data channels then connect automatically between room
  members.

## Considered options

- **Keep coturn as an unused fallback.** Rejected: it never relayed a byte,
  and the costs above are permanent while the benefit is unproven coverage.
- **Inline a STUN-only `rtc_config.json` ConfigMap.** Rejected: byte-identical
  to the image default, so it adds a drift path for no behavior change.
- **Move the route to `envoy-internal` and drop tinyauth.** Rejected for now:
  it forfeits verified off-LAN use (a remote-WiFi peer transferred media
  inbound on 2026-12-01) for access only via Tailscale. Revisit if external
  access stops earning its auth gate.

## Consequences

- Off-LAN transfers depend on direct NAT traversal. Symmetric-NAT or CGNAT
  pairs — cellular, untested — fail the transfer with a UI error; `WS_FALLBACK`
  stays off, so there is no server-mediated fallback.
- The ICE server set is upstream code now: a digest-pinned image bump is the
  only way it changes, and the bump's diff shows it.
- Re-adding a relay is cheap: the compose file, UFW specs, and `RTC_CONFIG`
  mount all live in git history behind ADR-0028.
