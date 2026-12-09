# konflate (flate) over flux-local for local rendering

**Status:** accepted
**Date:** 2026-06-18
**Supersedes:** [ADR-0001](0001-follow-onedr0p-cluster-template.md) (flux-local)
**Amended by:** [ADR-0025](0025-fluxinstance-synced-apps.md) (sync path), [ADR-0029](0029-kritika-replaces-konflate-and-pr-reviewer.md) (konflate removed)

Local dry-run rendering moved from `flux-local` to `konflate` (`flate`), which resolves OCI chart sources and `postBuild` substitutions closer to what the cluster actually reconciles.

## Consequences

- `flate test all` and `flate build all` are the validation entry points; `FLATE_PATH` points at `kubernetes/apps` ([ADR-0025](0025-fluxinstance-synced-apps.md)).
- Charts served by the private `ocharted` proxy need workstation OCI credentials. The OCIRepositories deliberately carry **no** `secretRef` — ocharted's `auth.bypassNetworks` exempts in-cluster Flux, but a workstation sits outside that CIDR. The fix is `just kube registry-auth`, never a manifest edit.
- CI and local validation share one tool, so a passing local run means something.

## Amendment (2026-12-06): ocharted removed

`ocharted` was added later for charts without a public OCI source. Those sources are public again — `ghcr.io/home-operations/charts-mirror`, with `external-dns` now on `registry.k8s.io` and `k8tz` on its upstream `HelmRepository` — and the proxy cost a workstation login plus aKeyless credentials in CI, so it was reverted: no proxy, no `just kube registry-auth`, no registry credentials for `flate`.
