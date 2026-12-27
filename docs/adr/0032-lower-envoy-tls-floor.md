# Envoy accepts TLS 1.2; TLS 1.3 preferred

**Status:** accepted
**Date:** 2026-12-27
**Supersedes:** [ADR-0030](0030-post-quantum-tls.md) (Envoy `minVersion` only)

Since [ADR-0030](0030-post-quantum-tls.md), the shared `envoy`
ClientTrafficPolicy required TLS 1.3, so TLS 1.2-only clients were rejected
at both gateways. Remote Plex access from a Samsung Tizen 6.0 TV (2021) in
Massachusetts has been unreliable since that change. The 1.3-only floor is
not proven to be the cause — the TV completed 236 TLS requests on 2026-12-17
and then stopped — but a client that cannot always negotiate the newer
handshake or its larger hybrid messages cannot be served by a 1.3-only
gateway, and no other benefit requires the floor.

## Decision

- Lower `minVersion` on `ClientTrafficPolicy/envoy` from `"1.3"` to `"1.2"`,
  restoring the pre-#5543 value. The policy is shared, so both
  `envoy-internal` and `envoy-external` accept TLS 1.2.
- Keep `ecdhCurves: [X25519MLKEM768, X25519, P-256]`. TLS 1.3 clients still
  negotiate the hybrid post-quantum group first; TLS 1.2 clients use
  `X25519` or `P-256` with the ECDSA P-384 certificates.

## Consequences

- TLS 1.2 traffic is again terminated at the gateways. Its key exchange is
  not post-quantum; harvest-now-decrypt-later exposure applies to sessions
  that fall back, while TLS 1.3 clients are unaffected.
- The CNPG `ssl_groups` and Let's Encrypt ECDSA decisions in
  [ADR-0030](0030-post-quantum-tls.md) stand unchanged.
