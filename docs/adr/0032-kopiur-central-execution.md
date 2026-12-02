# Central kopiur movers

**Status:** accepted
**Date:** 2026-12-02
**Supersedes:** the per-namespace secret distribution in ADR-0013

Every kopiur mover ran in the backed-up app's namespace, so every namespace that
opted into `kopiur/backup` also needed a copy of the repository password. Movers
now run in `kopiur-system`, and the password exists only beside the
`ClusterRepository`.

## Decision

- `ClusterRepository/nas` sets `execution.mode: Central`. Backup, verification,
  pin, browse, and populator restores run in `kopiur-system`; the workload
  namespace keeps only the `Snapshot`/`Restore` object.
- One `kopiur-nas-secret` ExternalSecret lives in
  `kubernetes/apps/kopiur-system/kopiur/repository/`. The
  `components/kopiur/secret` namespace component is deleted, and no app
  namespace reads the password.
- The CSI copy needs the alpha `CrossNamespaceVolumeDataSource` gate in three
  places: kube-apiserver, kube-controller-manager, and the RBD
  `csi-provisioner`. The provisioner also gets read access to
  `referencegrants`; the CRD ships with envoy-gateway.
- kopiur creates the per-`Snapshot` `ReferenceGrant` and staged PVC itself, so
  policies and apps are unchanged.

## Considered options

- **Keep the per-namespace secret.** Rejected: the repository password would
  spread with every new backed-up namespace.
- **Credential projection into each namespace.** Rejected: still puts the
  password in the workload namespace.
- **Wait for the feature to graduate.** Rejected: the gate is stable enough in
  Kubernetes 1.37, and this cluster's policies use the snapshot copy method
  central execution supports.

## Consequences

- Backups depend on an alpha feature. If the gate is off, a backup fails with
  `CentralExecutionUnsupported` rather than falling back to the workload
  namespace.
- Apply the Talos control-plane config before (or immediately after) the Flux
  change merges; a backup that fires in between fails.
- Cache volumes are now created in `kopiur-system` and are cold once.
- Restores into an existing PVC and `stream` sources still run in the workload
  namespace and would need credentials there; this repository uses populator
  restores and PVC sources only.
- Turning central mode off again leaves the central cache PVCs behind.
