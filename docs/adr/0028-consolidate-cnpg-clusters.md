# Consolidate CloudNativePG to two clusters with declarative tenants

**Status:** accepted
**Date:** 2026-12-04
**Supersedes:** [ADR-0011](0011-pgvector-cluster-split.md)

[ADR-0011](0011-pgvector-cluster-split.md) established a second cluster for vector workloads. That split grew into three 3-instance clusters (`pg-default`, `pg-vector`, `pg-timescale`); only the extension preload differed: `pg-vector` added vchord, `pg-timescale` used the vendor `timescaledb-ha` image for tracearr. That cost 9 Postgres pods, three backup streams, and three catalogs to operate.

This ADR replaces the split with two clusters:

| Cluster      | Namespace     | Instances | Image                               | Consumers                 |
| ------------ | ------------- | --------: | ----------------------------------- | ------------------------- |
| `pg-main`    | `cnpg-system` |         3 | `18.7-standard-trixie` + extensions | Everything except litellm |
| `pg-litellm` | `ai`          |         2 | `18.7-standard-trixie`              | litellm only              |

`pg-main` mounts vchord and TimescaleDB as CNPG image-volume extensions, so Timescale no longer needs a vendor PostgreSQL image. `pg-litellm` isolates the litellm database — and therefore the model sessions that depend on it — from every other app.

## Decision

- **Databases and roles are declarative.** Every app gets `Database` and `DatabaseRole` resources in a `database/` directory beside `app/`; the `postgres-init` init container and `${APP}-initdb-secret` go away. Shared tenants target `cnpg-system`; litellm targets `ai`.
- **`ClusterImageCatalog/postgresql`** carries the trixie operand and the extension images, because a namespaced `ImageCatalog` cannot serve the `ai` cluster. The old namespaced catalogs stay until their clusters are deleted.
- **Migration is a logical dump/restore**, not a physical replica: only a logical copy can merge three clusters and rebuild indexes across the glibc change. The new clusters start on trixie so that hop is paid once.
- **The old clusters stay until the soak ends.** Rollback is repointing `CNPG_NAME`/`CNPG_NAMESPACE`, not restoring a backup.

## Rollout order

litellm moves to `pg-litellm` before anything touches `pg-default`: a litellm restart interrupts every model session, and deleting `pg-default` before the cutover would strand litellm with no database. `pg-default`, `pg-vector`, and `pg-timescale` remain serving until each consumer has been restored into the new cluster and a full backup cycle has passed.

## Migration hazards

- `ALTER EXTENSION vchord UPDATE` can report success and leave every `vchordrq` index `indisvalid=true` while vector queries fail with `deserialization: bad version number`. The on-disk index format changed; REINDEX is owed to the extension jump, and only running a query proves it.
- `PG_VER` moves in the same commit as the cluster it serves. `pg_dump` cannot dump from a newer server, so a lagging `PG_VER` breaks that app's nightly dump silently.
- Consumers embed the cluster name in connection URLs and `servers.json`; a survey that greps only `CNPG_NAME` misses them. Grep the literal name across `kubernetes/apps`, `kubernetes/components`, and `docs/context`, and confirm membership from `pg_stat_activity`, not labels.
- A rehearsal on an idle clone under-reports by roughly 2x. The upgrade Job is named after the current primary, not instance 1.

## Considered options

- **Three pods, no litellm isolation.** Rejected: an AI session's database load would share the cluster every other app depends on.
- **Keep Timescale separate.** Rejected: 8 pods, and the only remaining reason was the vendor image.
- **In-place trixie bump.** Rejected: vchord's on-disk format changed before and a REINDEX is required; a restore rebuilds indexes for free.
- **Physical replica cutover.** Rejected: cannot merge clusters, and Timescale replication has limits.
- **Client-certificate auth.** Rejected for now: every app would need TLS changes; password auth already comes from aKeyless.

## Consequences

- `Database` locale fields are immutable. Each tenant must copy the source database's `datcollate`/`datctype`/`datlocprovider` rather than assume `C.UTF-8`; the current clusters are all `C`/`C` with the libc provider.
- `DatabaseRole` adoption resets omitted attributes. Set `login`, `passwordSecret`, and any `inRoles` explicitly.
- The TimescaleDB extension image is built in `tscibilia/containers`. Until that image is published, `pg-main` pins `jfroy/timescaledb-extension-18` with an interim digest; swap the catalog reference when `tscibilia/timescaledb-18` exists.
- The `cnpg` component keeps `${APP}-pguser-secret` and `${APP}-pg-backups` during the transition; only `${APP}-initdb-secret` is removed.
