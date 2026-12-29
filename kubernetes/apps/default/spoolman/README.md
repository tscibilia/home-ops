# Spoolman

---

This is currently running as root, migrate to postgres so typical nonRoot securityContexts can be added
https://github.com/jfroy/flatops/blob/main/kubernetes/apps/default/spoolman/app/helmrelease.yaml

## QR payloads

`base_url` is a Spoolman database setting, not an environment variable; set it in
Settings > General > Base URL (persists in SQLite on the PVC).

Label-designer QR elements have three link options: **Default** `WEB+SPOOLMAN:S-<id>`
(spools) / `F-<id>` (filaments); **URL** `<base_url>/spool/show/<id>`; **Custom URL**
(user template). HelixScreen and LaneTag accept the spool forms only — `web+spoolman:s-<id>`
(case-insensitive), `SM:SPOOL=<id>`, or `/spool/show/<id>` / `/spool/<id>` — never filament
forms. Phone cameras only act on the URL form (opens Safari via tinyauth).

## Binding: a scan identifies a spool, never a slot

A 2D scan carries only a spool ID. Spoolman's `Spool` has no extruder, tool, lane or
printer field (`location` is free text). Which input gets the spool comes from the
**slot whose menu opened the scan screen** (`Scan QR Code` / `Scan Label` in HelixScreen),
not from the barcode, physical position, or a tool number
([Barcode Scanner](https://helixscreen.org/guide/barcode-scanner/)). The scan then
looks the spool up by ID via Moonraker and binds it to that slot; Spoolman charges
the active spool. On AD5X IFS, HelixScreen never changes the active spool on its own
([Filament Tracking & Spoolman](https://helixscreen.org/guide/filament-tracking/)).

## AD5X / Z-Mod

The AD5X is 4 IFS lanes feeding a single toolhead, with no spool-tag reader.
Z-Mod's Spoolman + AFC path binds spools to IFS slots: enable AFC
(`SAVE_ZMOD_DATA AFC=1`), add `[spoolman]` to `mod_data/user.moonraker.conf`, then
assign a spool per slot in Fluidd's AFC card or GuppyScreen. Z-Mod then switches
the active spool on tool change and tracks usage — but the spool→slot assignment
itself is still a hand pick (pick spool, or type its ID)
([Spoolman](https://wiki.zmod.link/Spoolman/)).

## LaneTag: QR/camera first, NFC reader second

[projects.die-hard.net/lanetag#which](https://projects.die-hard.net/lanetag#which)
maps this rig to **LaneTag for Klipper** in both stages — only the input device
changes. The HelixScreen built-in camera scan was tried on this AD5X and was
unreliable (lag, focus), so it is not the camera path.

**First — no reader:** print compact spool QR labels (`WEB+SPOOLMAN:S-<id>`, large;
each module needs ~2–3 camera pixels) and run `NFC_QR_SCAN` in LaneTag for Klipper.
It decodes via the printer camera, then prompts: tap a slot, or insert the filament
into an empty slot (the insert answers the prompt). With Z-Mod AFC on, assignment
goes through `SET_SPOOL_ID` per lane. Failing frames are kept in
`/tmp/lanetag_klipper_qr/`; `NFC_DUMP` shows what was decoded. Lay the label flat on
the bed (camera focus plane), still, well lit.

**Gate:** LaneTag looks spools up through Moonraker's `[spoolman]` — verify the
printer can reach this cluster's Spoolman over HTTP and sync, from the printer.

**Goal — NFC:** same LaneTag for Klipper + a USB PN532 or ACR122U, plus LaneTag for
HelixScreen for the touch picker. A scan then looks the spool up by tag UID
(`card_uids` / tag list) or filament data. LaneTag Station Wi-Fi (one fixed reader
per slot) is the shelf-reader alternative, not needed here.

## SpoolSense

SpoolSense is NFC-only (ESP32 + PN532/PN5180, optional middleware, iOS NFC app) with
no QR/camera path and no AD5X entry in its compatibility matrix — not a fit for
this rig ([What is SpoolSense?](https://spoolsense.org/intro/)).

## Gaps / unverified

- LaneTag is early-release, single-author; AD5X behaviour is tested by its author,
  not by the Z-Mod/HelixScreen maintainers.
- Whether Z-Mod AFC slot assignments and HelixScreen slot links share one state on
  this rig is unverified from docs.
