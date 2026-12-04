# Storage

## ⚠️ Gotchas & Interactions

- **CNPG endpoints are named after the cluster, not the app:** the `host` key is `{cluster}-rw.${CNPG_NAMESPACE}.svc.cluster.local` — `pg-default-rw.cnpg-system` or `pg-vector-rw.cnpg-system`, shared by every app on that cluster. Use the `host` key from `${APP}-pguser-secret` rather than composing a name. Never point an app at `-ro`; that is the read replica.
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

Clusters ([ADR-0004](../adr/0004-cloudnativepg-for-postgresql.md), [ADR-0033](../adr/0033-consolidate-cnpg-clusters.md) superseding [ADR-0011](../adr/0011-pgvector-cluster-split.md)):

| Cluster        | Namespace     | Purpose                | Notes                                |
| -------------- | ------------- | ---------------------- | ------------------------------------ |
| `pg-default`   | `cnpg-system` | All general apps       | Serving; catalog 18.7                |
| `pg-main`      | `cnpg-system` | Consolidation target   | New; trixie + vchord + TimescaleDB   |
| `pg-vector`    | `cnpg-system` | Immich + pgvector apps | Serving; catalog 18.7 + vchord 1.5.0 |
| `pg-timescale` | `cnpg-system` | tracearr               | Serving; `timescaledb` catalog       |
| `pg-litellm`   | `ai`          | litellm                | New; trixie `ClusterImageCatalog`    |

`pg-main` (3 instances, trixie, vchord + TimescaleDB) is the consolidation
target for everything except litellm. The old clusters stay until each consumer
is restored into its replacement and one backup cycle has passed; litellm moves
to `pg-litellm` first so `pg-default` can be retired safely.

The operator, barman-cloud plugin, and the catalogs live in `cnpg-system`.

The PostgreSQL major version is not recorded here — it is whatever `imageName`
or `imageCatalogRef` selects in each cluster's manifest. Renovate bumps that, so
a version written here would be stale the day it changes.

**Connection endpoints:**

- Read-write: `${CNPG_NAME}-rw.${CNPG_NAMESPACE}.svc.cluster.local:5432`
- Read-only: `${CNPG_NAME}-ro.${CNPG_NAMESPACE}.svc.cluster.local:5432`

All apps currently use `CNPG_NAMESPACE=cnpg-system`; litellm moves to
`pg-litellm` in `ai` as the first consolidation cutover.

Secret keys (from component-generated ExternalSecret):

- `host`, `ro_host`, `port`, `user`, `password`, `db`, `uri`, `dsn`

Connecting an app to one of these clusters — the `ks.yaml` stanza, the health checks, and the aKeyless credential the component expects — is in `components.md` → `cnpg`.
