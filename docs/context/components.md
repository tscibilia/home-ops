# Kustomize Components

## ⚠️ Gotchas & Interactions

- **zeroscaler requires a prometheus-adapter metric:** Adding the `zeroscaler` component to `ks.yaml` is not enough — the app also needs a custom metric entry in the `prometheus-adapter` ConfigMap. Component without metric = scaling never triggers, silently.
- **cnpg does not create the database:** the component supplies credentials and backups. Database and role creation is declarative in the app's `<app>/database/` directory (`Database`/`DatabaseRole`), applied by the app's `<app>-database` Kustomization before the app starts ([ADR-0033](../adr/0033-consolidate-cnpg-clusters.md)). Do not add a `postgres-init` init container or `${APP}-initdb-secret`.
- **Seeded CNPG passwords belong in `database/`, not `app/`:** the `<app>-database` Kustomization health-checks the password ExternalSecret, and the app Kustomization `dependsOn` it — so the `${APP}-pgpass` generator + `PushSecret` pair in `app/` deadlocks the first deploy (role → secret → push → app → database). That Kustomization must set `postBuild.substitute.APP` (it has no other substitutions) or the pair renders with a literal `${APP}` name and fails validation. Also: `/database/cnpg-users` is a `STATIC_SECRET` holding one shared JSON value; `akeyless update-secret-val --custom-field` writes metadata the provider never reads, so there is no safe CLI one-liner. See `components/cnpg/README.md`.
- **Regenerate the inventory:** Adding or removing an app component changes the app's `[flags]` in `apps.md`. Run `just docs generate` — that list is rendered from disk, not hand-edited.
- **The kopiur webhook gates every app that uses `kopiur/backup`:** its MutatingWebhookConfiguration has `failurePolicy: Fail` and an empty `namespaceSelector`, so while the webhook is unreachable _every_ kopiur CR write fails and the Flux Kustomization dry-run breaks for all ~39 apps at once. It runs 2 replicas with a PDB and a hostname topology spread so a node drain cannot take it to zero — do not drop it back to one replica, and never "fix" a failure by setting `failurePolicy: Ignore`, which silently skips defaulting.
- **Placement is not interchangeable:** An app component in a namespace `kustomization.yaml` applies to every app in the namespace; a namespace component in a `ks.yaml` is missing the substitutions it never had. Check which kind you are adding before you add it.
- **gpu template renames restart the app:** A `ResourceClaimTemplate` spec is immutable, so any claim change ships as a new `${APP}-gpu` name — the app rolls once and `prune: true` removes the old template.

Components live in `kubernetes/components/`. They come in two kinds, and the difference is where they are declared:

| Kind                    | Declared in                               | Configured by             | Components                                           |
| ----------------------- | ----------------------------------------- | ------------------------- | ---------------------------------------------------- |
| **app component**       | `ks.yaml` → `spec.components`             | `postBuild.substitute`    | `auth`, `cnpg`, `gpu`, `kopiur/backup`, `zeroscaler` |
| **namespace component** | `kubernetes/apps/{ns}/kustomization.yaml` | nothing — no per-app vars | `alerts`, `secrets`                                  |

Neither kind ever goes in an app's own `app/kustomization.yaml`.

Each section below is complete: everything a component needs in a `ks.yaml` is stated here, not split across topic files. [ADR-0002](../adr/0002-flux-repository-conventions.md) owns the _shape_ of a `ks.yaml`; this file owns what each component _needs_ in one.

## App components

### kopiur/backup — PVC backup to NFS (clonenas) via Kopia

Uses `kopiur.home-operations.com` CRDs (SnapshotPolicy, SnapshotSchedule, Restore) with a `ClusterRepository` pointing to NFS on `clonenas.internal`. ([ADR-0013](../adr/0013-kopiur-over-volsync.md), [ADR-0032](../adr/0032-kopiur-central-execution.md))

```yaml
# ks.yaml
components:
    - ../../../../components/kopiur/backup
postBuild:
    substitute:
        APP: *app
        KOPIUR_CAPACITY: 5Gi
dependsOn:
    - name: secret-stores
      namespace: external-secrets
    - name: kopiur
      namespace: kopiur-system
```

`APP` is the only required substitution. The rest have defaults:

| Var                    | Default              | Purpose                |
| ---------------------- | -------------------- | ---------------------- |
| `KOPIUR_ACCESSMODES`   | `ReadWriteOnce`      | PVC access mode        |
| `KOPIUR_CAPACITY`      | `5Gi`                | PVC size               |
| `KOPIUR_STORAGECLASS`  | `ceph-ssd`           | PVC storage class      |
| `KOPIUR_SNAPSHOTCLASS` | `csi-ceph-blockpool` | VolumeSnapshotClass    |
| `KOPIUR_CRON`          | `0 */4 * * *`        | Snapshot schedule cron |
| `KOPIUR_PUID`          | `1000`               | mover runAsUser        |
| `KOPIUR_PGID`          | `1000`               | mover runAsGroup       |

The repository password lives beside the `ClusterRepository` in `kopiur-system`; central movers read it there, so app namespaces hold no copy. Do not add it per app. A policy needing `KOPIUR_PUID`/`KOPIUR_PGID` other than `1000` (or any privileged `securityContext`) needs the `kopiur.home-operations.com/privileged-movers` annotation on **both** the `kopiur-system` Namespace and the Namespace holding the `SnapshotPolicy` — kopiur mints `kopiur-mover` in each and checks both.

**Restore:** edit the `Restore` CR (named `${APP}`, in the app's namespace) and set `spec.offset` to the number of snapshots back you want (0 = latest). The PVC is re-populated via the CSI populator; then delete and recreate the pod to mount it.

### cnpg — PostgreSQL credentials + pgdump CronJob

```yaml
# ks.yaml
# yaml-language-server: $schema=https://<site>/{group}/{kind}_{version}.json
components:
    - ../../../../components/cnpg
dependsOn:
    - name: pg-main
      namespace: cnpg-system
postBuild:
    substitute:
        APP: *app
        CNPG_NAME: &postgresAppName pg-main
        CNPG_NAMESPACE: cnpg-system
healthChecks:
    - apiVersion: &postgresVersion postgresql.cnpg.io/v1
      kind: &postgresKind Cluster
      name: *postgresAppName
      namespace: cnpg-system
healthCheckExprs:
    - apiVersion: *postgresVersion
      kind: *postgresKind
      failed: status.conditions.filter(e, e.type == 'Ready').all(e, e.status == 'False')
      current: status.conditions.filter(e, e.type == 'Ready').all(e, e.status == 'True')
interval: 1h
retryInterval: 5m
```

`retryInterval` is load-bearing here. The health check marks the Kustomization failed whenever the
cluster goes `Ready: False` — a CNPG image bump does that on every rolling restart. Flux defaults
`retryInterval` to `interval`, so without this line the app stays failed for a full hour after the
database recovers, and only a manual `just kube reconcile-ks` clears it sooner.

Creates two resources in the app's namespace:

| Resource               | Kind           | Purpose                                                                             |
| ---------------------- | -------------- | ----------------------------------------------------------------------------------- |
| `${APP}-pguser-secret` | ExternalSecret | App credentials — `host`, `ro_host`, `port`, `user`, `password`, `db`, `uri`, `dsn` |
| `${APP}-pg-backups`    | CronJob        | pgdump to NFS on clonenas, `5 */4 * * *`                                            |

`PG_VER` (default `18`) selects the `postgres-backup-local` image tag for that CronJob — override it only if the app's cluster runs a different major version.

The component stops at credentials and backups. Database and role creation is
declarative: the app's `<app>/database/` directory holds the `Database` and
`DatabaseRole`, with `targetNamespace: cnpg-system` for `pg-main` (or `ai` for
`pg-litellm`). The app's Kustomization keeps its own namespace; the
`<app>-database` Kustomization sets the cluster namespace. There is no init
container and no `${APP}-initdb-secret`.

`CNPG_NAME` picks the cluster and `CNPG_NAMESPACE` its namespace: `pg-main` lives in `cnpg-system`, `pg-litellm` in `ai`. The component defaults to `pg-main` / `cnpg-system`, but set both explicitly anyway, because the `healthChecks` and `dependsOn` blocks below need the anchor and the correct namespace.

The generated `host` is `{cluster}-rw…`, shared by every app on that cluster — apps read it from the Secret, they never compose it.

The app's Postgres password is seeded, never created by hand: the `${APP}-pgpass` ExternalSecret plus `PushSecret` pair in the app's `app/` directory, as in `media/airwave`. `secrets.md` → Seeded CNPG passwords owns the mechanism. Do not pre-create the field in aKeyless.

### auth — tinyauth forward auth

One component for **both** gateways — there is no internal/external split. Add to the **Flux Kustomization (`ks.yaml`)** `spec.components` (not the app's `kustomization.yaml`):

```yaml
# kubernetes/apps/{ns}/{app}/ks.yaml
spec:
    components:
        - ../../../../components/auth
```

Creates a `SecurityPolicy` routing ext-auth to `tinyauth.security:3000`, targeting the HTTPRoute named `${APP}`.

No `dependsOn` — the SecurityPolicy resolves tinyauth at request time, not at reconcile time. Apps using this component depend only on `secret-stores` (and `kopiur` if they back up).

**Substitution variables:**

| Var                  | Default                     | Purpose                      |
| -------------------- | --------------------------- | ---------------------------- |
| `${EXT_AUTH_TARGET}` | `${APP}`                    | Name of the targeted route   |
| `${EXT_AUTH_KIND}`   | `HTTPRoute`                 | Target kind (e.g. `Gateway`) |
| `${EXT_AUTH_GROUP}`  | `gateway.networking.k8s.io` | Target API group             |

**Gatus annotations must be swapped.** The tinyauth redirect means the route never returns 200, so route monitoring has to move to the service — otherwise the app shows permanently down:

```yaml
# HelmRelease values
route:
    app:
        annotations:
            gatus.home-operations.com/enabled: "false"
service:
    app:
        annotations:
            gatus.home-operations.com/enabled: "true"
```

Use this **only** for apps that cannot do OIDC themselves. Apps with native OIDC get a `PocketIDOIDCClient` CR instead and no component — that path is not a component at all, and is documented in `security.md`. Never apply both to one app. ([ADR-0014](../adr/0014-pocket-id-tinyauth-over-authentik.md))

**Register the app in tinyauth.** The component only attaches the `SecurityPolicy`; tinyauth must also allow the app. Add `TINYAUTH_APPS_<ID>_CONFIG_DOMAIN`, `TINYAUTH_APPS_<ID>_OAUTH_WHITELIST: /.*/`, and `TINYAUTH_APPS_<ID>_OAUTH_GROUPS` to the tinyauth HelmRelease. `ACLS_POLICY: deny` locks out any app without them. See `security.md`.

### zeroscaler — scale-to-zero via native HPA + prometheus-adapter

Generic HPA component driven by Prometheus `probe_success` metric. ([ADR-0010](../adr/0010-zeroscaler-over-keda.md))

```yaml
# ks.yaml — defaults to truenas (job: nfs_probe)
components:
    - ../../../../components/zeroscaler
postBuild:
    substitute:
        APP: *app
```

For clonenas-backed apps (kopiur, rclone), override the probe job:

```yaml
postBuild:
    substitute:
        APP: *app
        ZEROSCALER_JOB_NAME: nfs_bkup_probe
```

No `dependsOn` on observability — the HPA uses the external metrics API served by `prometheus-adapter` (in `observability` namespace). If the API isn't available, HPA shows `TARGETS: <unknown>/1` and holds replicas — no scaling decisions made.

**Substitution variables:**

| Var                         | Default         | Purpose                            |
| --------------------------- | --------------- | ---------------------------------- |
| `${APP}`                    | (required)      | Target Deployment/StatefulSet name |
| `${CONTROLLER}`             | `Deployment`    | Workload kind                      |
| `${ZEROSCALER_METRIC_NAME}` | `probe_success` | External metric name from adapter  |
| `${ZEROSCALER_JOB_NAME}`    | `nfs_probe`     | `job` label selector value         |

**Behavior:** `stabilizationWindowSeconds: 0` on both scaleDown/scaleUp; `periodSeconds: 15`. Workload reacts within ~15 s of probe state change.

**Prerequisites:**

- `prometheus-adapter` deployed in `observability` (kustomization auto-applies on cluster bootstrap)
- A Prometheus `Probe` CR with `spec.jobName` matching `${ZEROSCALER_JOB_NAME}`. Current Probes (in `apps/observability/exporters/blackbox-exporter/app/probes.yaml`):
    - `nfs` → `jobName: nfs_probe` → `truenas.internal:2049`
    - `nfs-bkup` → `jobName: nfs_bkup_probe` → `clonenas.internal:2049`

For a custom HPA targeting a different deployment in the same app (e.g., immich's `immich-server`), don't use the component — add an explicit `horizontalpodautoscaler.yaml` in `app/` with the same `probe_success` + `job: nfs_probe` selector pattern.

### gpu — Intel iGPU ResourceClaimTemplate

Shares one node's Intel iGPU between apps. Creates a `ResourceClaimTemplate` named `${APP}-gpu` requesting one `gpu.intel.com` device with `adminAccess: true`, because the Intel driver (v0.12.x) allocates each device to one normal claim — admin access is the only way two apps share an iGPU. The `intel-gpu-resource-driver` DaemonSet in `kube-system` provides the device class.

```yaml
# ks.yaml
components:
    - ../../../../components/gpu
```

The app's HelmRelease references the same substituted name:

```yaml
# HelmRelease values
defaultPodOptions:
    resourceClaims:
        - name: gpu
          resourceClaimTemplateName: ${APP}-gpu
```

There is no per-app `resourceclaimtemplate.yaml`. The component owns the claim; used by plex, tofa, and immich.

## Namespace components

Declared once per namespace, alongside the `resources:` list of `ks.yaml` paths. They take no substitutions and never appear in a `ks.yaml`.

```yaml
# kubernetes/apps/{namespace}/kustomization.yaml
components:
    - ../../components/alerts
    - ../../components/secrets
```

**Creating a new namespace:** `alerts` and `secrets` are not optional — every namespace has both. Omitting `secrets` is the usual cause of `${SECRET_DOMAIN}` failing to substitute for a new app.

### alerts — Flux failure notifications

Every namespace. Creates a Flux `Provider` pointing at `alertmanager-operated.observability.svc.cluster.local:9093` and an `Alert` at `eventSeverity: error` covering every Flux kind (FluxInstance, GitRepository, HelmRelease, HelmRepository, Kustomization, OCIRepository). Carries an `exclusionList` for known-noisy errors (GitHub lookup failures, TCP dial timeouts, socket waits).

`components/alerts/github-status/` sits beside it but is **not** a component — it is `kind: Kustomization`, commented out of the parent `alerts` component after hitting GitHub secondary rate limits, and pulled in by `flux-system` alone under `resources:`, not `components:`.

### secrets — the cluster-secrets Secret

Every namespace. Creates the `cluster-secrets` ExternalSecret, which is what makes `substituteFrom: cluster-secrets` resolve in that namespace. Keys: `SECRET_DOMAIN`, `CEAPP_DOMAIN`, `TIMEZONE`, `TAILSCALE_MAGICDNS`, `KOPIA_BUCKET`, drawn from three aKeyless paths (`/kubernetes/cluster-secrets`, `/network/tailscale/operator`, `/cloud-providers/b2-creds`). See `secrets.md`.

The same file also declares the `password10` / `password32` / `password64` `Password` generator CRs. Being namespace-scoped, they only exist where this component is applied — which is why an app references one by name rather than declaring its own. See `secrets.md`.

### kopiur repository secret — the Kopia password

The `kopiur-nas-secret` ExternalSecret (`KOPIA_PASSWORD`) sits beside the `ClusterRepository` in `kopiur-system`. Movers run there under `execution.mode: Central`, so no app namespace needs the password. ([ADR-0032](../adr/0032-kopiur-central-execution.md))

⚠️ The aKeyless key it reads is `/kubernetes/volsync`, not `/kubernetes/kopiur` — a leftover from before [ADR-0013](../adr/0013-kopiur-over-volsync.md). Renaming it means updating the secret in aKeyless and the ExternalSecret together.
<!-- verify-ignore: akeyless /kubernetes/kopiur -->  named deliberately above as the path that does *not* exist
