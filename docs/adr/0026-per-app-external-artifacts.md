# Per-app ExternalArtifacts via ArtifactGenerator

**Status:** accepted
**Date:** 2026-12-02
**Supersedes:** — (extends [ADR-0025](0025-fluxinstance-synced-apps.md))

Every app Kustomization read the same `flux-system` GitRepository, so any commit reconciled every app. An `ArtifactGenerator` splits that source into one `ExternalArtifact` per app directory; a commit only reconciles the apps whose files or shared components changed.

## Decision

- `ArtifactGenerator/apps` scans `kubernetes/apps/{namespace}/{app}` and publishes an `ExternalArtifact` named after the app into the app's namespace, copying the app directory plus `kubernetes/components`.
- `ArtifactGenerator/exporters` does the same for the nested exporter apps under `observability/exporters/`, because `{app}` matches a single path segment.
- Every app `ks.yaml` uses `sourceRef: {kind: ExternalArtifact, name: <app>}`. The source namespace defaults to the Kustomization's namespace, which is the app namespace.
- `flux-operator` and `flux-instance` share the `flux-operator` artifact.
- The FluxInstance child-Kustomization patch sets `retryInterval: 2m`, so a failed reconciliation after a cross-app revision skew clears on retry.

## Considered options

- **Keep the GitRepository sourceRef.** Rejected: every commit reconciles every app, which is the cost this removes.
- **One artifact for the whole tree.** Rejected: no per-app isolation.
- **Leave the nested exporters on Git.** Rejected: a second generator is smaller than an inconsistent layout.

## Consequences

- A commit only reconciles affected apps; a `kubernetes/components` change regenerates every artifact.
- Cross-app CRD changes can transiently fail a dependent app's dry run because artifacts carry independent revisions; `retryInterval: 2m` recovers it.
- `source-watcher` is required. If it is down, temporarily point `flux-operator` and `flux-instance` at the `flux-system` GitRepository.
- flate 0.8.1 or newer is required to render this layout; the local tool and the image-pull workflow are pinned to it.
