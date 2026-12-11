# Prefer post-quantum key exchange on TLS terminators and Postgres

**Status:** accepted
**Date:** 2026-12-11

Harvest-now-decrypt-later makes recorded TLS traffic a future risk even though no quantum computer can forge today's certificate signatures. The first migration step is the key exchange: a hybrid group combines a classical ECDH secret with ML-KEM, so an attacker must break both to recover session keys. Certificate signatures (RSA/ECDSA) and post-quantum certificates are a separate, later migration.

## Decision

- **Envoy gateways** (`ClientTrafficPolicy/envoy`, serving both `envoy-internal` and `envoy-external`) require TLS 1.3 and set `ecdhCurves: [X25519MLKEM768, X25519, P-256]`. Envoy 1.39 defaults to `X25519:P-256` and needs the explicit list; Envoy 1.40 adds the hybrid group to defaults. Clients without TLS 1.3 are no longer accepted.
- **Let's Encrypt certificates** request ECDSA P-384 keys instead of cert-manager's RSA-2048 default. This is classical hardening and smaller handshakes, not PQ authentication. cert-manager's default `rotationPolicy: Always` reissues and the existing `PushSecret` writes the new pair back to aKeyless.
- **Both CNPG clusters** (`pg-main`, `pg-litellm`) set `ssl_groups: "X25519MLKEM768:X25519:prime256v1"`. PostgreSQL 18 defaults to `X25519:prime256v1`, so the explicit list is required even though the trixie image ships OpenSSL 3.5.
- **No VPS Caddy change.** Caddy 2.11.9 already negotiates `X25519MLKEM768` by default, and its layer4 SNI splitter forwards everything else untouched to Envoy.
- **No kube-apiserver change.** v1.37.4's Go TLS stack already negotiates the hybrid group.

## Consequences

- Old clients that cannot speak TLS 1.3 fail at the Envoy gateways. TLS 1.2 fallback was traded away for a uniform policy.
- Hybrid ClientHello/ServerHello messages grow by about 1.2 KB each way; broken middleboxes are the main compatibility risk, not CPU cost.
- The Postgres parameter is `sighup` context: CloudNativePG reloads it in place, so no pod restart or switchover occurs. A misspelled group logs an error during reload and PostgreSQL keeps the previous list.
- The certificate reissue touches the live `*.tld` and CEAPP certificates once; `PushSecret` keeps aKeyless in sync.
- PQ signatures and post-quantum certificates remain out of scope.

## Considered options

- **Keep TLS 1.2 and only add curves.** Rejected: PQ groups are TLS 1.3-only, so a 1.2-capable listener advertises a weaker floor for no compatibility benefit the operator wants.
- **Leave RSA-2048 certificates.** Rejected: P-384 is smaller and stronger, matches the upstream references, and reissuance is automated.
- **Set curves on Caddy explicitly.** Rejected: it would pin behavior the image already provides; the live probe proves the default negotiates the hybrid group.
