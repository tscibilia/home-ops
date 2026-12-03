# CNPG Clusters Bootstrap with Recovery

This directory contains a Kustomize overlay for bootstrapping CNPG PostgreSQL
clusters with recovery from Barman backups.

**Clusters managed:**

- `pg-default` - Main PostgreSQL cluster
- `pg-vector` - Secondary cluster with the vchord/vector extensions
- `pg-timescale` - TimescaleDB cluster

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
   `kubernetes/apps/cnpg-system/pg-default/cluster.yaml`,
   `kubernetes/apps/cnpg-system/pg-vector/cluster.yaml`, and
   `kubernetes/apps/cnpg-system/pg-timescale/cluster.yaml`
2. Adds the `bootstrap.recovery` section to restore from the new clusters'
   Barman backups
3. Restores from the **latest available backup** by default

## Usage

### Restore from Last Backup (Rebuild / Disaster Recovery)

```bash
just bootstrap cnpg
```

Applies the restore overlay to create all three clusters. If backups exist
they are restored from the latest Barman backup; if not, cluster creation
fails and Flux creates fresh clusters normally.

### Fresh Rebuild (Full Chain)

```bash
just bootstrap cluster
```

The full chain ends with the `cnpg` stage, which restores the databases once
the CNPG operator (deployed in the `apps` stage) is up. Verify they are
healthy:

```bash
kubectl get cluster -n cnpg-system
```

### Restore to Specific Point in Time

If you need to restore to a specific backup (not latest):

1. Edit `kustomization.yaml` and add `recoveryTarget`:

    ```yaml
    - op: add
      path: /spec/bootstrap/recovery/recoveryTarget
      value:
          backupID: 20251208T035402
    ```

2. Run the restore:

    ```bash
    just bootstrap cnpg
    ```

3. Remove the `recoveryTarget` section after restore completes

## Important Notes

- **One-time operation**: The `bootstrap.recovery` block only matters during cluster creation
- **After restore**: Flux takes over and manages the cluster via GitOps
- **No manual cleanup needed**: The bootstrap config is separate from Flux config
- **Backup location**: Configured via the barman-cloud plugin (uses same bucket as running cluster)

## Directory Structure

```
bootstrap/
└── cnpg/                   # Bootstrap-specific config
    ├── kustomization.yaml  # Recovery overlay (pg-default, pg-vector, pg-timescale)
    └── README.md           # This file

kubernetes/apps/cnpg-system/
├── cloudnative-pg/         # CNPG operator, barman plugin, catalog (Flux GitOps)
├── pg-default/             # Main cluster (Flux GitOps)
├── pg-vector/              # vector + vchord cluster (Flux GitOps)
└── pg-timescale/           # TimescaleDB cluster (Flux GitOps)
```

## Troubleshooting

**Cluster stuck in "Bootstrapping" state:**

```bash
# Check CNPG operator logs
kubectl logs -n cnpg-system -l app.kubernetes.io/name=cloudnative-pg -f

# Check cluster events
kubectl describe cluster -n cnpg-system pg-default
```

**Backup not found:**

- Verify backup exists in S3/Minio bucket
- Check barman plugin configuration in cluster.yaml
- Ensure bucket credentials are correct
