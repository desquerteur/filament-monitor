# Security, data preservation and recovery

## Current boundary

The monitor runs on loopback only. The standalone server and WLAN bridge are read-only. Only the desktop poller enables local POST /api/clear-usb: exact loopback Host and matching Origin, JSON confirmation, a rotating per-process token and a serialized capture/clear operation are required. The WLAN bridge does not receive that token. The desktop-only POST /api/retry-usb uses the same local origin and token checks with a separate retry action. It queues a read and never clears history. Only the clear action deletes database USB history; desktop CSV imports go exclusively to the separate readings archive. The preview and import endpoints require the desktop session token, loopback origin and an explicit file selection. The save request must match the preview digest, timezone and missing records. The app does not open Excel, evaluate formulas or send the file to GitHub. No replacement driver, USB configuration change, firmware write, Wi-Fi provisioning, firewall exception, cloud account or autostart is required. Do not expose this development server through a reverse proxy or router port forwarding. A mobile-shaped page is not remote phone access.

Live and demo datasets remain separate. `live` means user-labelled measurement provenance, not proof that the application read or verified a physical sensor. Preserve the original export, source timezone and conversion decisions. Synthetic values must stay `demo`; never relabel them to make hardware appear operational.

Localhost is not an authorization boundary against other users/processes on the PC. Keep databases, exports and raw inventories private. The current service is not a multi-user authenticated deployment. GitHub must not contain sensor identifiers, serials, Wi-Fi credentials, access tokens, raw label photographs, databases or personal measurement histories.

## Back up and restore local measurements

1. Stop both server and collector with **Ctrl+C** in the combined foreground launcher (or the ownership-checked stop helper for its tracked background instance) before copying SQLite. Keep the copy outside the checkout, under the same access protections as the original. Do not copy only the main file while an active writer may have SQLite journal/WAL data.
2. Export each CSV kind and the separate USB capture history (JSONL) with the CLI documented in [usage](usage.md). Preserve these exports independently. HTTP export also returns all selected-kind rows by default; an explicit `limit` makes it partial. Neither CSV export includes both kinds automatically or replaces a full database backup.
3. Restore a database copy while the server is stopped. Alternatively, import a normalized CSV into a new database, selecting its correct kind explicitly. Verify counts, earliest/latest timestamps and sample values before replacing your working copy.

A local CSV/database backup does not restore device firmware or erase protection. Never reset a device as a substitute for backing up its data. Hardware prerequisites are in [hardware evidence](hardware.md).

## Installed Windows updates

Only the installed desktop exposes the update controls. `POST /api/updates/on`
and `POST /api/updates/off` toggle background notifications, not installation.
The background check reads release metadata only. The update button sends
`POST /api/updates/install` with `{"action":"install"}` to check and, if a newer
stable version exists, download and install it. All three endpoints require
the same loopback Host, matching Origin, action validation and per-process
token as Retry. They accept no download location, program name, version or arguments.
The updater uses fixed GitHub API and release URL patterns, HTTPS, bounded
downloads and numeric stable versions. It does not trust a release checksum
alone. The detached 64-byte ECDSA P-256 signature authenticates the ASCII setup
basename (including product, version and architecture), LF and lowercase SHA-256
hex digest using SHA-256 and a public key pinned in Update.cs. The helper
checks the downloaded setup and verifies it again at handoff, holding the
installer open read-only through execution. It also checks the registered
installed version before launch. Setup runs as the current user without a shell.
This does not defend against an already compromised user account, modified
local installation or compromised signing machine. It is not Authenticode.
See [installation and recovery](installer.md#app-updates).

## Standalone metadata checker

`tools/windows/Check-Updates.ps1` reads GitHub release metadata for the intended repository. It does **not** download, install, execute or flash anything. No release may exist yet; missing metadata is not evidence that the current checkout is up to date. Follow the tool's error output rather than guessing a download URL.

## Future firmware updater requirements — not implemented

An eventual firmware updater must fail closed if identity, board revision, MCU, electrical limits, memory layout, image size, trusted provenance, checksum or recovery support is absent or mismatched. A checksum detects corruption; it does not authenticate an untrusted image. A signed or independently trusted manifest must bind the image to compatible hardware. An HTTPS URL or matching USB ID alone is insufficient.

Before a supported update: preserve available original firmware/configuration, verify the backup, record the compatibility decision, ensure reliable power and prove the documented recovery route. Never erase first and investigate later. A failed or interrupted update needs a device-specific recovery procedure; none is currently available for the attached unit.

Phone/LAN access also needs its own design: explicit interface binding, access control, private-network policy, transport protection and documented shutdown/recovery. The present loopback restriction is deliberate, not a missing firewall toggle.


## Explicit USB capture boundary

The separate bounded probe is an opt-in device I/O path, not an HTTP endpoint. Only audited memory-read requests are permitted; configuration/register/clock/latch writes and resets remain excluded. Exact profile checks, exclusive transport ownership, overlapped I/O deadlines, a bounded worker watchdog and no-overwrite local output limit failure impact. No software check can turn an unknown firmware image into a supported update.

Raw captures include identifying configuration fields and must remain in ignored `ops/`; published diagnostics omit them. Capture retention is local and is not a firmware backup. Keep personal measurement values out of Git even when test results are documented.
