# Security

## ⚠️ Gotchas & Interactions

- **Two distinct auth paths:** apps with native OIDC support get a `PocketIDOIDCClient` CR in `app/` (no component). Apps without it get forward auth via the single `components/auth` component in `ks.yaml` — never just a HTTPRoute annotation. Don't apply both to one app.

## SSO / Authentication (pocket-id + tinyauth)

`pocket-id` (`security` ns, at `id.${SECRET_DOMAIN}`) is the cluster IdP. `tinyauth` (`security` ns, at `auth.${SECRET_DOMAIN}`) is the forward-auth proxy in front of apps that have no OIDC support of their own. Both live in `kubernetes/apps/security/`. ([ADR-0014](../adr/0014-pocket-id-tinyauth-over-authentik.md))

### Native OIDC (preferred when the app supports it)

No component. Add a `PocketIDOIDCClient` CR to the app's `app/` directory — the pocket-id operator registers the client and writes the credentials into a Secret for you:

```yaml
# kubernetes/apps/{ns}/{app}/app/pocketidoidcclient.yaml
apiVersion: pocketid.internal/v1alpha1
kind: PocketIDOIDCClient
metadata:
    name: ${APP}
spec:
    name: MyApp
    callbackUrls:
        - "https://${GATUS_SUBDOMAIN}.${SECRET_DOMAIN}/api/auth/callback"
    launchUrl: "https://${GATUS_SUBDOMAIN}.${SECRET_DOMAIN}/"
    pkceEnabled: false
    allowedUserGroups: # from pocket-id/instance/pocketidusergroup.yaml
        - name: id-admin
          namespace: security
    secret:
        enabled: true
        name: ${APP}-oidc-secret
        keys: # map to whatever env var names the app expects
            clientID: MYAPP_OIDC_CLIENT_ID
            clientSecret: MYAPP_OIDC_CLIENT_SECRET
            issuerUrl: MYAPP_OIDC_ISSUER_URL
```

Requires `dependsOn: {name: pocket-id, namespace: security}` in `ks.yaml`. Available groups: `id-admin`, `id-home`, `id-family`, `id-friends`, `id-users`. See `secrets.md` for the companion `PushSecret` that backs the generated credentials up to aKeyless.

### Forward auth (apps with no OIDC support)

The `auth` app component, one for both gateways — there is no internal/external split. It sends ext-auth to `tinyauth.security:3000` via a `SecurityPolicy`, and it changes how the app is monitored.

Full stanza, substitution vars and the required Gatus annotation swap: `components.md` → `auth`.

### Per-app ACLs (tinyauth)

The tinyauth Pocket-ID client allows all five groups to authenticate. Which app each group may reach is decided by tinyauth's ACLs, in `kubernetes/apps/security/tinyauth/app/helmrelease.yaml`:

```yaml
TINYAUTH_AUTH_ACLS_POLICY: deny
TINYAUTH_OAUTH_WHITELIST: /.*/
TINYAUTH_APPS_<ID>_CONFIG_DOMAIN: <subdomain>.${SECRET_DOMAIN}
TINYAUTH_APPS_<ID>_OAUTH_WHITELIST: /.*/
TINYAUTH_APPS_<ID>_OAUTH_GROUPS: ID-Admin,ID-Home
```

- `ACLS_POLICY: deny` — an app with no ACL entry is denied. Register every forward-auth app here or it locks out.
- `TINYAUTH_OAUTH_WHITELIST: /.*/` — global OAuth login gate. Under `deny` an empty value rejects every login (`Email not whitelisted`) before any per-app ACL runs.
- `TINYAUTH_APPS_<ID>_OAUTH_WHITELIST: /.*/` — per-app user gate; same abstain→deny behavior inside the app ACL. Clears the gate so `OAUTH_GROUPS` decides.
- `OAUTH_GROUPS` — exact OIDC claim values, any-of. The CR names are lowercase (`id-admin`); the claim values are display names (`ID-Admin`). Available: `ID-Admin`, `ID-Home`, `ID-Family`, `ID-Friends`, `ID-Users`.

PairDrop is the only app open to all five; the rest list `ID-Admin,ID-Home`. The HelmRelease env block is the source of truth.
