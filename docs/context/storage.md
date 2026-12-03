# Storage

## ⚠️ Gotchas & Interactions

- **CNPG endpoints are named after the cluster, not the app:** the `host` key is `{cluster}-rw.${CNPG_NAMESPACE}.svc.cluster.local` — `pg-default-rw.cnpg-system` or `pgcluster-vector-rw.database`, shared by every app on that cluster. Use the `host` key from `${APP}-pguser-secret` rather than composing a name. Never point an app at `-ro`; that is the read replica.
- **Ceph mutes four `AUTH_INSECURE_*` warnings on purpose:** Ceph Tentacle (v20) flags the older `aes` cephx cipher. Daemon keys (mon/mgr/osd) are rotated to `aes256k` via `security.cephx.daemon`, but CSI keys are pinned to `aes` because `aes256k` needs a host kernel of 7.0+ and the Talos nodes are below that. The remaining warnings cannot clear, so they are muted declaratively in `cephClusterSpec.healthCheck.muteHealthWarning`. Unmute — and drop `security.cephx.csi.keyType` — once the nodes reach kernel 7.0+.
- **openebs-hostpath is node-local:** Data is tied to the node. A pod rescheduling to a different node loses access to its PVC.

## Storage Classes

| Class              | Backend                                                              | Use case                                                              |
| ------------------ | -------------------------------------------------------------------- | --------------------------------------------------------------------- |
| `ceph-ssd`         | Rook Ceph (default)                                                  | All persistent app workloads                                          |
| `openebs-hostpath` | Local node NVMe (`/var/mnt/local-hostpath`)                          | CNPG, log DBs, actions-runner — node-local, no replication            |
| `local-hdd`        | Static PV, ai3090 HDD (`/var/mnt/local-hdd`)                         | ai3090-only bulk storage — comfyui workspace; no dynamic provisioning |
| `nfs-share`        | External NFS via csi-driver-nfs (TrueNAS `/mnt/nas/data/shares/k8s`) | General shared storage between apps                                   |

The media library is **not** a storage class. Media apps mount it directly as a `type: nfs` volume in the HelmRelease — `server: truenas.internal`, `path: /mnt/nas/data/media` — with no PVC involved.

## Kopiur (PVC Backup/Restore via Kopia)

Kopiur backs up PVCs via Kopia to a `ClusterRepository` on NFS (`clonenas.internal:/mnt/vault/backups/kubernetes/kopia`). Uses `kopiur.home-operations.com/v1alpha1` CRDs (SnapshotPolicy, SnapshotSchedule, Restore). Movers run centrally in `kopiur-system` (`execution.mode: Central`, [ADR-0032](../adr/0032-kopiur-central-execution.md)), which needs the `CrossNamespaceVolumeDataSource` gate on the API server and controller manager plus the CSI provisioner. rclone syncs the NFS repo to B2 separately. ([ADR-0013](../adr/0013-kopiur-over-volsync.md))

Backing up an app's PVC, the substitution vars, and the restore procedure are all in `components.md` → `kopiur/backup`.

## CNPG (PostgreSQL)

**Backups:** layered — pgdumps (via `cnpg` component CronJob) to NFS on `clonenas.internal` (`/mnt/vault/backups/kubernetes/postgres`), and continuous WAL archival via barman-cloud to Backblaze B2.

Clusters serving apps in `cnpg-system` and `database` ([ADR-0004](../adr/0004-cloudnativepg-for-postgresql.md), [ADR-0011](../adr/0011-pgvector-cluster-split.md)):

| Cluster               | Purpose                | Notes                                                              |
| --------------------- | ---------------------- | ------------------------------------------------------------------ |
| `pg-default`          | All general apps       | Serving from `cnpg-system`; catalog 18.7                           |
| `pg-vector`           | Immich + pgvector apps | Serving from `cnpg-system`; catalog 18.7 + vchord 1.5.0            |
| `pgcluster-default`   | Warm rollback          | Blue copy of the default cluster; delete after the soak            |
| `pgcluster-vector`    | Warm rollback          | Blue copy of the vector cluster; delete after the soak             |
| `pgcluster-timescale` | tracearr               | Time-series; built from an `ImageCatalog`, not a plain image tag   |
| `pg-timescale`        | Blue/green target      | Replica of `pgcluster-timescale` in `cnpg-system`; cutover pending |

`pgsql-cluster` and `pgvector-cluster` are the pre-rename names of the first two.
They are still on disk as warm rollback copies and are deleted once the new
clusters have soaked ([ADR-0021](../adr/0021-blue-green-rename-then-in-place-major-upgrade.md)).

The operator, barman-cloud plugin, and the catalogs for the new clusters live in
`cnpg-system`; the blue clusters still use the `database` catalogs until
[#5207](https://redirect.github.com/tscibilia/home-ops/issues/5207) finishes.

<!-- verify-ignore: cnpg-undocumented pgsql-cluster -->
<!-- verify-ignore: cnpg-undocumented pgvector-cluster -->

The PostgreSQL major version is not recorded here — it is whatever `imageName`
or `imageCatalogRef` selects in each cluster's manifest. Renovate bumps that, so
a version written here would be stale the day it changes.

**Connection endpoints:**

- Read-write: `${CNPG_NAME}-rw.${CNPG_NAMESPACE}.svc.cluster.local:5432`
- Read-only: `${CNPG_NAME}-ro.${CNPG_NAMESPACE}.svc.cluster.local:5432`

General and vector apps use `CNPG_NAMESPACE=cnpg-system`; timescale apps use `database`. `pgcluster-default` and `pgcluster-vector` remain reachable at their old endpoints for rollback, but no app points at them.

Secret keys (from component-generated ExternalSecret):

- `host`, `ro_host`, `port`, `user`, `password`, `db`, `uri`, `dsn`

Connecting an app to one of these clusters — the `ks.yaml` stanza, the health checks, and the aKeyless credential the component expects — is in `components.md` → `cnpg`.
