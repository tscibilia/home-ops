## Immich

---

Liked the immich-config file concept from ant385525 https://github.com/ant385525/home-ops/tree/main/kubernetes/apps/home/immich

- But I wanted to easily pass secrets and variables from the main immich app to the config file, so I followed @ishioni for that part
- The rest of my config followed ant385525 more closely
- Did not setup metrics-api service ports

Inspired by the configs from ishioni https://github.com/ishioni/homelab-ops/tree/master/kubernetes/apps/selfhosted/immich

- Used the immich-config file concept that created a template configMap then used a transformer configuration to create a secret using variables from my external secrets

## TODOs

- Rename server container `app` to `srv` it might look more consistent with `immich-ml` to also have `immich-srv` and update the configs to match
- Consider a local `/cache` pvc instead of using an emptyDir
- Add a loadbalancerIP for local file transfer over wifi, not sure if this improves speed

---

# ImmichFrame on Frameo DP103 — ADB setup

Proven working 2026-12-29/30 on one Frameo frame. Use as a reproduction
checklist for other frames; models differ (check `ro.product.model` first —
DP100 and DP101 frames are different boards).

## Reference device

| Item        | Value                                                                       |
| ----------- | --------------------------------------------------------------------------- |
| Frame       | Frameo, hardware `MQQC AST01`, model `DP103`                                |
| SoC / OS    | Rockchip, Android 6.0.1                                                     |
| ABI         | `armeabi-v7a` (32-bit only)                                                 |
| Serial      | `7E5C1001`                                                                  |
| USB         | `VID_2207&PID_0011` (composite: MTP + ADB interface); `PID_0006` after boot |
| WebView     | `106.0.5249.126` — already new enough, no update needed                     |
| LAN         | `192.168.1.197` (ping OK)                                                   |
| Workstation | Windows 11, `adb` from Google platform-tools                                |

## Prerequisites

- **USB-A → USB-C data cable.** USB-C→USB-C never enumerates: the frame
  does not ask a USB-C source for power, so the host never powers it on.
  USB-A always supplies power.
- **Google USB driver** (rev 13, `android_winusb.inf`) staged on Windows.
  This only binds once the frame presents an ADB interface; staging it
  alone fixes nothing if no USB entry appears.

## Frame settings

1. Settings → About → **Beta Program ON**.
2. Settings → About → **ADB access ON**. Separate toggle, omitted by the
   Immich Kiosk page.
3. Settings → Manage photos → **Transfer from computer ON**. Switches the
   USB port into gadget mode; resets off on restart.

## Windows: stage the driver (elevated shell)

```powershell
pnputil /add-driver "C:\path\to\usb_driver\android_winusb.inf" /install
pnputil /enum-drivers /class AndroidUsbDeviceClass   # expect a Google package
```

## Connect (USB)

1. Plug in (USB-A into workstation, USB-C into frame). Frame boots in
   ~45 s+; the frame is powered by the cable.
2. `adb devices -l` → `7E5C1001 unauthorized`.
3. Tap **Allow** on the frame's "Allow USB debugging?" dialog (check
   "Always allow this computer"). The dialog can hide behind the Frameo
   slideshow UI — unplug/replug re-triggers it; tap the screen to wake
   the UI first.
4. Verify: `adb devices -l` shows `device`.

## Make ADB persistent

Use `-s <device>` on every command while both USB and wireless are attached
(`more than one device/emulator` otherwise).

```sh
adb -s 192.168.1.197:5555 shell "setprop persist.sys.usb.config adb"
adb -s 192.168.1.197:5555 shell "settings put global adb_enabled 1"
adb -s 192.168.1.197:5555 shell "settings put global development_settings_enabled 1"
adb -s 192.168.1.197:5555 shell getprop persist.sys.usb.config   # expect: adb
```

## Wireless ADB

```sh
adb tcpip 5555
# unplug USB
adb connect 192.168.1.197:5555
```

Resets on reboot; re-run `adb tcpip 5555` over USB after a restart.

## Home launcher (no root)

Android 6.0.1 has no `cmd` binary, so `cmd package set-home-activity` fails.
Use the secure setting instead:

```sh
adb shell settings put secure default_launcher com.immichframe.immichframe/.MainActivity
adb shell settings get secure default_launcher   # verify
adb shell am start -a android.intent.action.MAIN -c android.intent.category.HOME
```

## Pitfalls observed

- Wireless `adb connect …:5555` refused (10061) until `adb tcpip 5555` ran
  over USB. Normal.
- PnP shows **no** frame entry at all while plugged in → cable negotiation
  (USB-C→USB-C) or Transfer from computer off — not a driver problem.
  Verify with `Get-PnpDevice -PresentOnly`.
- `adb tcpip 5555` → `device unauthorized` until the Allow tap lands.
- Stale adb server: `adb kill-server`.
- Frameo app was **not** disabled (root method declined; `su` unavailable
  on this build).

## Status

ImmichFrame v52 was installed and running as home. The ImmichFrame server
(`immich-frame/`) has been removed; frames are served by Immich Kiosk in
`immich-kiosk/` instead.
