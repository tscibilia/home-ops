# FluxInstance syncs kubernetes/apps directly

**Status:** accepted
**Date:** 2026-12-02
**Supersedes:** the `kubernetes/flux/cluster` path in ADR-0002 and ADR-0012

The committed `cluster-apps` Kustomization existed only to point at `kubernetes/apps`
and inject HelmRelease defaults. flux-operator already generates the root Kustomization
from `FluxInstance.spec.sync` and names it after the namespace (`flux-system`), and
`FluxInstance.spec.kustomize.patches` can patch that generated object. The extra layer
was one more reconcile hop with no rendered difference.

## Decision

- Point `FluxInstance.spec.sync.path` at `kubernetes/apps` and delete `kubernetes/flux/`.
- Move the HelmRelease-defaults patch into `instance.kustomize.patches`, targeting the
  generated `flux-system` Kustomization. It adds `/spec/patches` to the root, which then
  applies the HelmRelease defaults to every child Kustomization. Child Kustomizations
  keep Flux's default `deletionPolicy`; the root does not set one.
- `FLATE_PATH`, the image-pull workflow, and local validation use `kubernetes/apps`.
- Keep konflate, with `clusterPath: ./kubernetes/apps`. flate renders the entry path as
  a root Kustomization, so the root layer stays visible; remove konflate when kritika
  replaces it (#5111). Upstream removed konflate in
  [onedr0p/home-ops#11866](https://redirect.github.com/onedr0p/home-ops/pull/11866).

Rolled out in two merges: `cluster-apps` `deletionPolicy` → `Orphan` first (#5206), then
the path change. Without `Orphan` live, pruning `cluster-apps` deletes its whole inventory.

## Considered options

- **Keep `cluster-apps`.** Rejected: the FluxInstance generates the same root Kustomization
  anyway; the layer only carried patches.
- **Point `spec.sync.path` at a small committed root directory.** Rejected: indirection
  that exists only so flate can see the root. Pointing flate at the sync path renders the
  entry path as a root Kustomization directly; flate cannot infer a FluxInstance root when
  pointed elsewhere ([home-operations/flate#853](https://redirect.github.com/home-operations/flate/issues/853)).
- **Remove konflate with the path change.** Rejected for now: the PR reviewer workflow and
  litellm still use its MCP endpoint, and kritika is on hold.

## Consequences

- One fewer Kustomization; the rendered app objects are unchanged.
- `flate build`/`diff` now render the entry path as a root Kustomization, so namespace
  indexes and app Kustomizations stay visible. flate still cannot infer a FluxInstance
  root when pointed elsewhere, so the sync path is set explicitly.
- The FluxInstance HelmRelease is now the only place the root sync and cluster-wide
  defaults live.
