# Storage

## ⚠️ Gotchas & Interactions

- **CNPG endpoints are named after the cluster, not the app:** the `host` key is `{cluster}-rw.${CNPG_NAMESPACE}.svc.cluster.local` — `pg-main-rw.cnpg-system` or `pg-litellm-rw.ai`, shared by every app on that cluster. Use the `host` key from `${APP}-pguser-secret` rather than composing a name. Never point an app at `-ro`; that is the read replica.
- **Ceph mutes four `AUTH_INSECURE_*` warnings on purpose:** Ceph Tentacle (v20) flags the older `aes` cephx cipher. Daemon keys (mon/mgr/osd) are rotated to `aes256k` via `security.cephx.daemon`, and CSI keys rotate to `aes256k` too — Talos ≥ 1.14.1 backports kernel 7.0 support, so the 6.18-talos nodes qualify. Existing PVC mounts keep their old `aes` key until a node re-drains; revert path is setting `keyType: aes` again, which rotates back. The warnings stay muted until a follow-up sets `keepPriorKeyCountMax: 0`, restricts `allowedCiphers` to `[aes256k]`, and then unmutes `healthCheck.muteHealthWarning`.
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

Kopiur backs up PVCs via Kopia to a `ClusterRepository` on NFS (`clonenas.internal:/mnt/vault/backups/kubernetes/kopia`). Uses `kopiur.home-operations.com/v1alpha1` CRDs (SnapshotPolicy, SnapshotSchedule, Restore). Movers run centrally in `kopiur-system` (`execution.mode: Central`, [ADR-0027](../adr/0027-kopiur-central-execution.md)), which needs the `CrossNamespaceVolumeDataSource` gate on the API server and controller manager plus the CSI provisioner. rclone syncs the NFS repo to B2 separately. ([ADR-0013](../adr/0013-kopiur-over-volsync.md))

Backing up an app's PVC, the substitution vars, and the restore procedure are all in `components.md` → `kopiur/backup`.

## CNPG (PostgreSQL)

**Backups:** layered — pgdumps (via `cnpg` component CronJob) to NFS on `clonenas.internal` (`/mnt/vault/backups/kubernetes/postgres`), and continuous WAL archival via barman-cloud to Backblaze B2.

Clusters ([ADR-0004](../adr/0004-cloudnativepg-for-postgresql.md), [ADR-0028](../adr/0028-consolidate-cnpg-clusters.md) superseding [ADR-0011](../adr/0011-pgvector-cluster-split.md)):

| Cluster      | Namespace     | Purpose          | Notes                                      |
| ------------ | ------------- | ---------------- | ------------------------------------------ |
| `pg-main`    | `cnpg-system` | All general apps | 3 instances; trixie + vchord + TimescaleDB |
| `pg-litellm` | `ai`          | litellm          | 2 instances; trixie `ClusterImageCatalog`  |

`pg-main` (3 instances, trixie, vchord + TimescaleDB) serves every app except
litellm. `pg-litellm` (2 instances) isolates the litellm database and model
sessions.

Both clusters set `ssl_groups` to `X25519MLKEM768:X25519:prime256v1`; PostgreSQL 18's default is classical-only. This is a `sighup` parameter, so CloudNativePG reloads it in place without restarting the pods. ([ADR-0030](../adr/0030-post-quantum-tls.md))

The operator, barman-cloud plugin, and the catalogs live in `cnpg-system`.

The PostgreSQL major version is not recorded here — it is whatever `imageName`
or `imageCatalogRef` selects in each cluster's manifest. Renovate bumps that, so
a version written here would be stale the day it changes.

**Connection endpoints:**

- Read-write: `${CNPG_NAME}-rw.${CNPG_NAMESPACE}.svc.cluster.local:5432`
- Read-only: `${CNPG_NAME}-ro.${CNPG_NAMESPACE}.svc.cluster.local:5432`

All general apps use `pg-main` in `cnpg-system`; litellm uses `pg-litellm` in
`ai`.

Secret keys (from component-generated ExternalSecret):

- `host`, `ro_host`, `port`, `user`, `password`, `db`, `uri`, `dsn`

Connecting an app to one of these clusters — the `ks.yaml` stanza, the health checks, and the aKeyless credential the component expects — is in `components.md` → `cnpg`.
