## CloudNative PG

This component adds two things to an app: `${APP}-pguser-secret` (host/user/password/uri/dsn) and a `${APP}-pg-backups` CronJob. All of it reads the role password from aKeyless `/database/cnpg-users`, field `${APP}_postgres_password`.

`${CNPG_NAME:=pg-main}` and `${CNPG_NAMESPACE:=cnpg-system}` come from each app's `ks.yaml` `postBuild.substitute`.

### Getting the password into aKeyless

**Seeded (preferred, and the only agent-safe path).** ESO generates the password and pushes it. Two objects, both named `${APP}-pgpass`, in the app's **`database/`** directory beside the password ExternalSecret they seed — see `apps/media/tofa/database/`:

```yaml
# database/externalsecret.yaml — a second document alongside ${APP}-pgpass-auth
# yaml-language-server: $schema=https:///k8s-schemas.home-operations.com/external-secrets.io/externalsecret_v1.json
metadata:
    name: &name "${APP}-pgpass"
spec:
    refreshInterval: "0" # the generator is stateless — this is the ONLY thing pinning the value
    target: { name: *name }
    dataFrom:
        - sourceRef:
              generatorRef:
                  apiVersion: generators.external-secrets.io/v1alpha1
                  kind: Password
                  name: password32 # declared in components/secrets, exists in every namespace
```

```yaml
# database/pushsecret.yaml
# yaml-language-server: $schema=https:///k8s-schemas.home-operations.com/external-secrets.io/pushsecret_v1alpha1.json
spec:
    updatePolicy: IfNotExists
    selector: { secret: { name: "${APP}-pgpass" } }
    data:
        - match:
              secretKey: password
              remoteRef:
                  remoteKey: /database/cnpg-users
                  property: ${APP}_postgres_password
```

⚠️ **The pair must live in `database/`, not `app/`.** The `<app>-database` Kustomization health-checks the password ExternalSecret, and the app Kustomization `dependsOn` `<app>-database`. Put the generator + push in `app/` and the first deploy deadlocks: `DatabaseRole` waits for the password secret, the secret waits for the push, the push waits for the app Kustomization, and the app Kustomization waits for the database. In `database/` the pair reconciles in the same Kustomization as its consumer — and that Kustomization must set `postBuild.substitute.APP`, or `${APP}` renders literally and the PushSecret fails name validation.

`updatePolicy: IfNotExists` is load-bearing, and it is checked **per property**, not per key — so it writes `${APP}_postgres_password` even though `/database/cnpg-users` already exists, and after that first write aKeyless is authoritative. A regenerated local password can never overwrite the stored one. The push also merges: only its own property is touched.

⚠️ On a first deploy the component's two app-namespace ExternalSecrets (`${APP}-pguser-secret`, `${APP}-pg-backups`) may report `SecretSyncedError` for a few seconds until the push lands. That is the expected gap, not a fault — ESO templates with `missingkey=error`, so they write nothing rather than an empty password, then retry and succeed.

**Manual seeding is not a CLI one-liner.** `/database/cnpg-users` is a `STATIC_SECRET` whose value is one shared JSON object (`{"<app>_postgres_password": "…", …}`). `dataFrom.extract` reads that JSON; `akeyless update-secret-val --custom-field` writes item metadata the provider never reads, and on a password-type item the CLI demands `--password`. There is no per-property CLI update, so seeding by hand means reading and rewriting the whole JSON value — which exposes every app's password. Agents must use the seeded pair; a human who must do it by hand adds the key to the item's value in the aKeyless UI.
