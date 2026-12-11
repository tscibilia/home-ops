# PairDrop uses STUN only; no TURN relay

**Status:** superseded
**Superseded by:** [ADR-0031](0031-pairdrop-lan-turn.md)
**Date:** 2026-12-01
**Supersedes:** the VPS coturn relay decision (git history; PRs #5182, #5184, #5202)
**Known issue:** #5485

PairDrop's signaling works over HTTPS/WebSocket, but WebRTC media needs a UDP path. A public coturn on the VPS was deployed for that. Its Prometheus counters over its whole life showed ICE control traffic only — 430 packets, five allocation episodes, zero relayed media bytes — including a verified off-LAN transfer. STUN-derived `srflx` candidates connected every tested pair, so the relay cost a public UDP surface and a static credential for no media.

## Decision

- No `RTC_CONFIG`: the image default is the whole ICE config, Google STUN only (`stun:stun.l.google.com:19302`).
- No coturn in the cluster or on the VPS. The VPS compose stack, doco-cd mapping, scrape job, and UFW rules are removed; the aKeyless credential is deleted, not rotated.
- PairDrop stays on `envoy-external` at `air.${SECRET_DOMAIN}` behind tinyauth (`components/auth`). The route pins `X-Forwarded-For` to `10.42.0.1` for the PairDrop backend only, so every authenticated session shares one global room; the auth gate is the boundary between internet and LAN browsers.

## Consequences

- CGNAT and symmetric-NAT pairs fail the transfer with a UI error. `WS_FALLBACK` stays off, so there is no server-mediated fallback.
- The ICE server set is upstream code; a digest-pinned image bump is the only way it changes, and the bump's diff shows it.
- Re-adding a relay is cheap: the compose file, UFW specs, and `RTC_CONFIG` mount remain in git history.
