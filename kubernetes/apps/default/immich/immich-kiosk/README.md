## Immich Kiosk

One Kiosk instance (`kiosk.${SECRET_DOMAIN}`) serves every frame; per-frame albums/people
are selected by URL, keys stay server-side.

Frame developer-mode/ADB access: see [`../README.md`](../README.md)
(ImmichFrame on Frameo DP103 — ADB setup).

### aKeyless `/default/immich-kiosk`

Fail-closed: the schema-required top-level `immich_api_key` in `config.yaml`
is a literal placeholder (`disabled-no-fallback-key`), not a secret.
Upstream requires a non-empty key and auto-promotes it to
`immich_users_api_keys["default"]`, so there is no way to have no fallback
at all — instead the fallback identity fails Immich auth. Do **not** add a
`default:` entry: it would be overwritten by the placeholder anyway.
Every request must carry `@username` (`?album=<id>@<user>`,
`?person=<id>@<user>`); a bare URL shows nothing.

- `KIOSK_IMMICH_USERS_API_KEYS` — YAML mapping, one key per Immich username, indented two spaces, e.g.:

    ```yaml
    alice: "immich-key-alice"
    bob: "immich-key-bob"
    ```

    Keys are inserted verbatim under `immich_users_api_keys:` in `config.yaml`.
    Per-user keys are read-only: `asset.read`, `asset.view`, `asset.download`,
    `album.read`, `album.statistics`, `person.read`, `person.statistics`,
    `user.read`; no `update`/`create`/`delete`.

### Frame URLs

```text
https://kiosk.${SECRET_DOMAIN}/?album=<album-uuid>@<immich-username>
https://kiosk.${SECRET_DOMAIN}/?person=<person-uuid>@<immich-username>
```
