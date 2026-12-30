# Secrets

## ⚠️ Gotchas & Interactions

- **Agents never read secrets or credential values — metadata only.** Never decode, decrypt, or print a value from any store, app database, config file, or `.env`. Values never reach output; if one does, say so and rotate at the source. Rules and per-store commands: [Handling Rules](#handling-rules).
- **aKeyless path:** `/{namespace}/{app}` — most secrets are stored as a single static secret with multiple key/value pairs. Wrong path = silent empty secret, no error logged.
- **cluster-secrets scope:** `cluster-secrets` variables are cluster-wide postBuild substitutions. App-specific credentials belong in a dedicated ExternalSecret, not in cluster-secrets.
- **OIDC credentials flow the other way:** pocket-id _generates_ client credentials, so they are pushed **to** aKeyless with a `PushSecret`. Do not write an ExternalSecret that reads them — you would be reading a key nothing has written yet.
- **Seeded CNPG passwords live in `database/`, not `app/`:** the `<app>-database` Kustomization health-checks the password ExternalSecret and the app Kustomization `dependsOn` it, so a `${APP}-pgpass` generator + `PushSecret` pair in `app/` deadlocks the first deploy. `/database/cnpg-users` is a `STATIC_SECRET` holding one shared JSON value, and `akeyless update-secret-val --custom-field` writes metadata the provider never reads — there is no safe CLI one-liner.

## Handling Rules

**Metadata projection first; never retrieve; redact only inside the producing pipe.** Names, keys, lengths, hashes, timestamps, existence only. Truncation (`head`, `cut`, `sed -n '1p'`) is not redaction. If a value reaches output, say so, stop, rotate at the source.

The Paseo agent host enforces this with a hard-deny hook, not a prompt: the safe commands below pass, value reads return an error the agent must route around, and there is no approval to click. In the pod, RBAC also denies Secret reads ([ADR-0021](../adr/0021-paseo-agent-host.md)), so the `kubectl get secret` projections run from a workstation or a temporary elevated kubeconfig. OpenCode denies direct `akeyless get-secret-value`; use `just` or OMP for the value-free akeyless projections.

### Safe commands

Kubernetes — keys, lengths, hashes; never values:

```bash
kubectl -n NS get secret NAME -o json | jq '{keys:(.data|keys), bytes:(.data|map_values(length))}'
kubectl -n NS get secret NAME -o json | jq '.metadata.annotations | keys' # values can hold data via last-applied-configuration
kubectl -n NS get secret NAME -o json | jq -r '.metadata.annotations["reconcile.external-secrets.io/data-hash"]'
kubectl -n NS get externalsecret NAME -o json | jq '{ready:.status.conditions, refreshTime:.status.refreshTime}'
kubectl -n NS get secret NAME -o json | jq -e '.data | has("FIELD")' >/dev/null
kubectl -n NS get secret NAME -o json | jq '.data | map_values("<redacted>")'
```

aKeyless:

```bash
akeyless get-secret-value --name PATH --json | jq -r 'paths(scalars) | map(tostring) | join(".")'
akeyless get-secret-value --name PATH --json | jq -e 'to_entries[] | .value | has("FIELD")' >/dev/null
akeyless get-secret-value --name PATH --json | jq 'walk(if type == "string" then "<redacted>" else . end)'
akeyless describe-item --name PATH --json | jq 'del(.public_value) | del(.custom_fields[]?.value)'
```

SQL — schema and counts, never rows:

```bash
sqlite3 DB '.tables'; sqlite3 DB '.schema TABLE'; sqlite3 DB 'select count(*) from TABLE'
psql -c '\dt'; psql -c '\d TABLE'; psql -c 'select count(*) from TABLE'
```

Fingerprint or compare without printing (hashes are brute-forceable for low-entropy values; prefer `diff >/dev/null`):

```bash
... | jq -r '.FIELD' | sha256sum | cut -c1-12
diff <(...) <(...) >/dev/null && echo same || echo differ
```

Secret-manager metadata: `aws secretsmanager list-secrets`/`describe-secret`, `gcloud secrets versions list`/`describe`, `vault kv list`/`metadata get`, `doppler secrets --only-names`, `op item list`.

### Never use commands

- **Kubernetes:** `kubectl get secret -o yaml`, `-o jsonpath='{.data.X}'`, `-o go-template`, bare `base64 -d`, `kubectl cp` out of a pod, `kubectl exec … -- env`/`printenv`/`cat`, or reading a rendered config Secret (`homepage-config`, `*-secret` mounts) — these embed live keys. `metadata.annotations` values are unsafe when `last-applied-configuration` is present; `kubectl describe secret` is safe only for operator-managed objects.
- **aKeyless:** `get-secret-value` without a value-free projection; `… | head`, `… | cut`, `… | sed -n '1p'`; `describe-item --item-custom-fields-details` (`public_value`); raw `list-items` output.
- **SOPS / ESO / Helm / Flux:** `sops -d`, `sops exec-env`, `sops --extract`; `helm get values`/`helm get manifest` and `kubectl get helmrelease -o yaml` where values embed credentials (Helm release Secrets hold the full rendered manifest).
- **Talos / kubeconfig:** `talosctl read` of kubeconfigs, certs, or `/var/lib/…` secret files; `talosctl etcd snapshot`; `talosctl kubeconfig -o -`; `kubectl config view --raw`/`--flatten`.
- **Cloud / secret managers:** `aws secretsmanager get-secret-value`, `gcloud secrets versions access`, `vault kv get`, `doppler secrets download`/`--plain`, `op item get --reveal`, GitHub Actions secret reads.
- **App data:** `SELECT *`, `sqlite3 … '.dump'`, `pg_dump`, `COPY … TO STDOUT`, or selecting any credential-looking column (`apikey`, `*_token`, `*_secret`, `*_password`, `*_api_key`, `cookie`, `session`, `jwt`, `private_key`, `webhook`, `dsn`) — even when the row also holds config the question needs.
- **Files / PVCs / backups:** `cat` of a whole config, `.env`, or app DB; `tar`/`rsync`/`kubectl cp` of a volume, database, backup, or snapshot out of a pod; mounting a PVC elsewhere to read it.
- **Process / env / shell:** `env`, `printenv`, `export -p`, `ps eww`, `/proc/*/environ`/`cmdline`, shell history, `--value "$SECRET"` in argv (visible in `ps` and history), `set -x`/`bash -x` around secret-bearing commands.
- **Logs / capture:** grepping logs for credential literals or dumping matching lines (app logs, `kubectl logs -p`, VictoriaLogs output); packet captures of authenticated traffic.
- **Failure paths:** unvalidated filters (`grep`, `sed`) that pass input through, `head -c`/`cut` "truncation", `jq -R`, and any projection placed after the raw value already reached the terminal.

**Bulk reads are a gate.** Enumerate schema first, project only the columns the question needs, exclude credential columns explicitly. A row that mixes config and credentials is read column-by-column, never `*`.

**Prove a change without the value.** Prefer metadata that moves: `resourceVersion`, `data-hash`, refresh/rotation timestamps, status conditions, byte lengths. Hashing or `diff >/dev/null` is a fallback, not a licence.

## Secret Store

All secrets come from aKeyless via the `akeyless-secret-store` ClusterSecretStore in `external-secrets` namespace ([ADR-0003](../adr/0003-external-secrets-akeyless-over-sops.md)). Every app's `ks.yaml` includes `substituteFrom: cluster-secrets` — see [ADR-0002](../adr/0002-flux-repository-conventions.md) for the full ks.yaml pattern.

## cluster-secrets Variables

Available to all apps via `substituteFrom`. Key vars:

| Var                  | Source aKeyless path          |
| -------------------- | ----------------------------- |
| `SECRET_DOMAIN`      | `/kubernetes/cluster-secrets` |
| `CEAPP_DOMAIN`       | `/kubernetes/cluster-secrets` |
| `TIMEZONE`           | `/kubernetes/cluster-secrets` |
| `TAILSCALE_MAGICDNS` | `/network/tailscale/operator` |

Local agent configs (`.omp/mcp.json`, `.opencode/opencode.json`) read `SECRET_DOMAIN` from the environment instead: a fresh checkout needs `SECRET_DOMAIN` set in the gitignored `.secrets.env` (loaded by mise via `.mise.toml`'s `_.file`) or the MCP URLs resolve to a broken host.

## ExternalSecret Pattern

Standard app secret (for app-specific credentials):

```yaml
# yaml-language-server: $schema=https://<site>/{group}/{kind}_{version}.json
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
    name: &name ${APP}-secret
spec:
    secretStoreRef:
        kind: ClusterSecretStore
        name: akeyless-secret-store
    target:
        name: *name
        template:
            data:
                MY_KEY: "{{ .MY_FIELD }}"
    dataFrom:
        - extract:
              key: /kubernetes/<app-path>
```

## OIDC credentials (pocket-id)

Apps with native OIDC do **not** hand-template SSO endpoints. The `PocketIDOIDCClient` CR (see `security.md`) makes the operator create the client and write a Secret named in `spec.secret.name`. A `PushSecret` alongside it backs those generated values up to aKeyless:

```yaml
# kubernetes/apps/{ns}/{app}/app/pushsecret.yaml
# yaml-language-server: $schema=https://<site>/{group}/{kind}_{version}.json
apiVersion: external-secrets.io/v1alpha1
kind: PushSecret
metadata:
    name: &name ${APP}-oidc-secret
spec:
    refreshInterval: 1h
    secretStoreRefs:
        - kind: ClusterSecretStore
          name: akeyless-secret-store
    selector:
        secret:
            name: *name # the Secret the operator generated
    data:
        - match:
              secretKey: MYAPP_OIDC_CLIENT_ID # key inside the generated Secret
              remoteRef:
                  remoteKey: /security/pocket-id-clients
                  property: MYAPP_OIDC_CLIENT_ID
```

Only consume `/security/pocket-id-clients` with an ExternalSecret when a _different_ app needs another app's client credentials — e.g. `kite`, whose config template renders them into a config file.

## Password generators

`components/secrets/externalsecret.yaml` also defines three `Password` generator CRs — `password10`, `password32`, `password64`. Because that component is applied in every namespace, all three exist everywhere and are referenced by name, never redeclared per app. All use `symbols: 0`: generated values get interpolated raw into URIs (`postgresql://`, `redis://`) where a symbol would need percent-encoding.

An app seeds a credential by adding a generator entry to its own ExternalSecret's `dataFrom`, with `refreshInterval: "0"` on the spec:

```yaml
spec:
    refreshInterval: "0" # the generator is stateless — this is the ONLY thing pinning the value
    dataFrom:
        - sourceRef:
              generatorRef:
                  apiVersion: generators.external-secrets.io/v1alpha1
                  kind: Password
                  name: password32
```

### Seeded CNPG passwords

To avoid creating a CNPG role password by hand, pair the generator with a `PushSecret` that writes it to aKeyless. Both objects, named `${APP}-pgpass`, live in the app's **`database/`** directory beside the password ExternalSecret they seed (see `media/tofa/database/`): the generating ExternalSecret above, and a `PushSecret` with `updatePolicy: IfNotExists` targeting `/database/cnpg-users`, property `${APP}_postgres_password`. They must not live in `app/`: the `<app>-database` Kustomization health-checks the password secret and the app Kustomization `dependsOn` it, so the first deploy would deadlock (role → secret → push → app → database).

`IfNotExists` is what makes this safe to leave running: after the first write aKeyless is authoritative, and a regenerated local password can never overwrite the stored one. Everything else — `components/cnpg` and the app's own ExternalSecret — keeps reading `/database/cnpg-users` as usual, so on a first deploy those reads fail until the push lands, then recover.

The item is a `STATIC_SECRET` whose value is one shared JSON object; `dataFrom.extract` reads that JSON. `akeyless update-secret-val --custom-field` writes item metadata the provider never reads (and demands `--password` on password-type items), and there is no per-property CLI update — manual seeding means rewriting the whole value, exposing every app's password. Use the seeded pair; a human who must do it by hand adds the key in the aKeyless UI.

## aKeyless Path Conventions

| Path pattern                     | Contents                                                                                                                                                                                                     |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `/kubernetes/cluster-secrets`    | Cluster-wide vars (domain, timezone)                                                                                                                                                                         |
| `/{namespace}/{app-name}`        | App-specific secrets (e.g. `/ai/memini`)                                                                                                                                                                     |
| `/database/cnpg-users`           | CNPG user passwords (one `STATIC_SECRET` whose JSON value holds `{app}_postgres_password` per app). Seeded by a generator + `PushSecret` pair in each app's `database/` — see "Seeded CNPG passwords" above. |
| `/security/pocket-id-clients`    | OIDC client credentials, `{APP}_OIDC_CLIENT_ID` / `{APP}_OIDC_CLIENT_SECRET` per app. **Written by `PushSecret`, not read by hand** — see "OIDC credentials" above.                                          |
| `/cloud-providers/b2-creds`      | Backblaze B2 (Kopiur bucket)                                                                                                                                                                                 |
| `/cloud-providers/ai-apis`       | Third-party AI API keys (e.g. `FIRECRAWL_API_KEY`, used by hermes web_extract)                                                                                                                               |
| `/kubernetes/github`             | GHCR pull credentials: `GHCR_USER`, `GHCR_TOKEN` — used by `ceapp-ghcr-pull` ExternalSecret (type: `kubernetes.io/dockerconfigjson`)                                                                         |
| `/network/tailscale/operator`    | Tailscale operator credentials                                                                                                                                                                               |
| `/network/tailscale/authkey`     | Tailscale node auth key, `TS_NODE_AUTHKEY` — read by the `ts-ai3090-node-authkey` ExternalSecret. Kept apart from the node's state secret on purpose; see `networking.md`.                                   |
| `/observability/gatus`           | Alertmanager: healthchecks.io URL, Pushover tokens                                                                                                                                                           |
| `/observability/remote`          | Prometheus remote_write basic auth: `password_sha1_b64` (SHA1 base64 for Envoy SecurityPolicy — compute: `echo -n "PASS" \| openssl dgst -sha1 -binary \| base64`), `REMOTE_WRITE_URL`                       |
| `docker/vps-prometheus/username` | Prometheus basic_auth username — canonical source; used by VPS docker prometheus-agent AND K8s `prometheus-web-config` ExternalSecret                                                                        |
| `docker/vps-prometheus/password` | Prometheus basic_auth password — canonical source; used by VPS docker prometheus-agent                                                                                                                       |
