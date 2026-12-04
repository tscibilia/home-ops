# CNPG Clusters Bootstrap with Recovery

This directory contains a Kustomize overlay for bootstrapping CNPG PostgreSQL
clusters with recovery from Barman backups.

**Clusters managed:**

- `pg-main` (`cnpg-system`) - all apps except litellm; vchord + TimescaleDB; 3 instances
- `pg-litellm` (`ai`) - litellm only; 2 instances

## When to Use

**Use this when:**

- Rebuilding the cluster and you want to restore from backups
- Recovering from a disaster scenario
- Migrating to new hardware/cluster

**Don't use this when:**

- Creating a fresh database cluster (use normal Flux deployment)
- Cluster already exists and is healthy

## How It Works

This overlay:

1. References the base cluster config from
   `kubernetes/apps/cnpg-system/pg-main/cluster.yaml` and
   `kubernetes/apps/ai/litellm/database/cluster.yaml`
2. Adds the `bootstrap.recovery` section to restore from the Barman backups
   (`pg-main`/`pg-main-v18` and `pg-litellm`/`pg-litellm-v18`)
3. Restores from the **latest available backup** by default

## Usage

### Restore from Last Backup (Rebuild / Disaster Recovery)

```bash
just bootstrap cnpg
```

Applies the restore overlay to create both clusters. If backups exist they are
restored from the latest Barman backup; if not, cluster creation fails and Flux
creates fresh clusters normally.

### Fresh Rebuild (Full Chain)

```bash
just bootstrap cluster
```

The full chain ends with the `cnpg` stage, which restores the databases once
the CNPG operator (deployed in the `apps` stage) is up. Verify they are
healthy:

```bash
kubectl get cluster -n cnpg-system
kubectl get cluster -n ai
```

### Restore to Specific Point in Time

If you need to restore to a specific backup (not latest), add a
`recoveryTarget` to the matching patch in `kustomization.yaml`:

```yaml
- op: add
  path: /spec/bootstrap/recovery/recoveryTarget
  value:
      backupID: 20251208T035402
```

Then run `just bootstrap cnpg` and remove the `recoveryTarget` after the
restore completes.

## Important Notes

- **One-time operation**: The `bootstrap.recovery` block only matters during cluster creation
- **After restore**: Flux takes over and manages the clusters via GitOps
- **No manual cleanup needed**: The bootstrap config is separate from Flux config
- **Backup location**: Configured via the barman-cloud plugin (same bucket as the running clusters)
- **Namespaces**: `pg-main` lives in `cnpg-system`; `pg-litellm` lives in `ai`

## Directory Structure

```
bootstrap/
└── cnpg/                   # Bootstrap-specific config
    ├── kustomization.yaml  # Recovery overlay (pg-main, pg-litellm)
    └── README.md           # This file

kubernetes/apps/
├── cnpg-system/
│   ├── cloudnative-pg/     # CNPG operator, barman plugin, catalog (Flux GitOps)
│   └── pg-main/            # Shared cluster (Flux GitOps)
└── ai/
    └── litellm/database/   # litellm cluster (Flux GitOps)
```

## Troubleshooting

**Cluster stuck in "Bootstrapping" state:**

```bash
# Check CNPG operator logs
kubectl logs -n cnpg-system -l app.kubernetes.io/name=cloudnative-pg -f

# Check cluster events
kubectl describe cluster -n cnpg-system pg-main
kubectl describe cluster -n ai pg-litellm
```

**Backup not found:**

- Verify backup exists in S3/Minio bucket
- Check barman plugin configuration in the cluster manifests
- Ensure bucket credentials are correct
