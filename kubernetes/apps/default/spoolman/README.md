## Spoolman

---

This is currently running as root, migrate to postgres so typical nonRoot securityContexts can be added
https://github.com/jfroy/flatops/blob/main/kubernetes/apps/default/spoolman/app/helmrelease.yaml

## `base_url` and QR payloads

`base_url` is a Spoolman database setting (default empty), not an environment
variable: v0.27.1 has no `SPOOLMAN_BASE_URL`. It is set in Settings > General >
Base URL or via `POST /api/v1/setting/base_url` with a JSON string body, and
persists in SQLite on the PVC.

A label designer QR element has a **QR code link** setting with three options:

- **Default**: `WEB+SPOOLMAN:S-<id>` for spools, `WEB+SPOOLMAN:F-<id>` for
  filaments. HelixScreen's scanner reads the spool form (`S-`), not the
  filament form (`F-`).
- **URL**: `<base_url>/spool/show/<id>` (or `/filament/show/<id>`), falling back
  to the page origin when `base_url` is empty. This is a normal web link, so a
  phone camera opens the page. HelixScreen's scanner matches only the spool
  form (`/spool/show/<id>` or `/spool/<id>`), not filament URLs.
- **Custom URL**: a user template, e.g. `<base_url>/spool/show/{id}`.

## HelixScreen

HelixScreen's label renderer writes `web+spoolman:s-<id>`. Its scanner accepts
that payload case-insensitively, `SM:SPOOL=<id>`, and URLs containing
`/spool/show/<id>` or `/spool/<id>`. Spools are looked up by ID through the
Moonraker Spoolman connection; HelixScreen does not read Spoolman's `base_url`.
Scanning only acts while the scan screen is open (Scan QR Code in a filament
slot's menu, Scan Label in a spool editor, or the external spool's menu).
