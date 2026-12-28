# Envoy accepts TLS 1.2; TLS 1.3 preferred

**Status:** accepted
**Date:** 2026-12-27
**Amended:** 2026-12-28 (rationale restated from webOS 4.x TLS support; forensic detail removed)
**Supersedes:** [ADR-0030](0030-post-quantum-tls.md) (Envoy `minVersion` only)

ADR-0030 raised the shared `envoy` ClientTrafficPolicy floor to TLS 1.3.
A webOS 4.x television running Plex for LG stopped connecting after that
change. LG's webOS TV TLS table lists webOS TV 4.x as TLS 1.3 "Not
supported" and TLS 1.2 "Supported"
([webostv.developer.lge.com](https://webostv.developer.lge.com/develop/specifications/tls)).
Restoring
TLS 1.2 restored connectivity, consistent with a TLS 1.2-only client. The
post-quantum curves were not the obstacle: `X25519` and `P-256` were
already offered as fallbacks.

The timing is consistent but not conclusive: client software changed
during the same interval, and access logs did not record the negotiated
TLS version. A separate television with intermittent playback is a
different, unverified case.

## Decision

- Set `minVersion` on `ClientTrafficPolicy/envoy` to `"1.2"`. No
  `maxVersion` is set, so TLS 1.3 remains the negotiated version whenever
  a client offers it. The policy is shared by both gateways.
- Keep `ecdhCurves: [X25519MLKEM768, X25519, P-256]`, so TLS 1.3 clients
  prefer hybrid post-quantum key exchange, while TLS 1.2 clients use
  `X25519` or `P-256` with the ECDSA P-384 certificates.

## Consequences

- TLS 1.2 sessions are again terminated at the gateways. Their key
  exchange is not post-quantum, so harvest-now-decrypt-later exposure
  applies to fallback sessions; TLS 1.3 sessions are unaffected.
- The CNPG `ssl_groups` and Let's Encrypt ECDSA decisions in
  [ADR-0030](0030-post-quantum-tls.md) stand unchanged.
- Do not re-raise the floor until downstream TLS-version logging shows
  the affected client negotiating TLS 1.3. No gateway logging records
  the negotiated version today, so enable that logging first.
