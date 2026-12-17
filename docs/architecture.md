# Architecture and data boundaries

## Implemented foundation

```text
Existing export -> offline normalization -> validated CLI import
                                             |
                                             v
                                     local SQLite database
                                             |
                                     read-only HTTP API
                                             |
                                  static responsive dashboard

Original FreeTec -> opt-in bounded collector -> separate USB snapshot table
Phone -> temporary USB/PC bridge -> loopback service (tested); wireless not configured
```

The backend uses Python's standard library and SQLite; the frontend uses browser-native HTML/CSS/JavaScript with no remote assets. Static files are served from the checkout, not a separately maintained build copy. The Windows launcher invokes the same CLI and database convention.

## Measurement semantics

Each reading has UTC time, Celsius temperature, relative humidity percentage, source and an explicit live/demo classification. Validation belongs at the ingestion boundary. CSV import is transactional; incorrect rows do not leave a partially imported dataset. The legacy CLI retains duplicates. The local desktop stages records in a temporary SQLite table, removes exact matches and binds preview to confirmation. Neither path modifies USB history.

Statistics operate over the entire selected dataset. Charts and recent tables intentionally show smaller latest-reading windows. Means are arithmetic sample means, not time-weighted averages. Different sampling rates or duplicate rows therefore affect the result. Stored readings are historical records, not evidence that a sensor is currently online.

## Presentation versus capability

The UI never invents live values. It consumes only `kind=live`, differentiates empty/error/stale states and identifies lack of verified hardware acquisition. Label knowledge does not change transport status: a product photo establishes its marketed model, not MCU identity, HID association or protocol support.

A responsive phone viewport does not expose a server to a physical phone. Network access, authentication and Wi-Fi provisioning are separate future components with separate acceptance gates. The installed Windows app has a separate [signed update path](installer.md#app-updates).

## Future adapter seam — proposal, not implementation

A hardware adapter should produce the same validated measurement contract without changing dashboard code. It must preserve raw provenance, units, clock interpretation, missing-data semantics and reconnect behavior. Device-reported local timestamps need an explicit timezone policy; they cannot safely be treated as UTC by default. Offline vendor CSV normalization provides a useful bridge while this work is blocked.

The exact USB/photo association, original-software revision match and bounded memory-read framing have now been demonstrated. A general adapter still needs audited initialization/request scope, preserved captures and an explicit timestamp/provenance policy. Do not reuse a weather-station driver merely because a USB ID matches. Firmware work requires the additional electrical/backup/recovery gates in [hardware](hardware.md).

## Repository maintenance

Tests run without hardware access. Keep code, schema examples and documentation in one reviewed change. Changes to static UI sources are served directly without manual export/copy steps. Real databases, exports, binary dumps and credentials stay outside Git. See [verification](verification.md) for what was actually checked and [roadmap](roadmap.md) for what remains.

## Dedicated USB captures

The explicitly invoked collector calls the bounded probe, validates the selected page, and stores an allowlisted document in a separate `usb_snapshots` table. Original sample times remain unknown; host capture time is separate. Offline imports and actual native transport reads retain distinct provenance.

The dashboard polls USB and CSV endpoints independently. A USB endpoint failure does not invalidate the archive, or vice versa. USB metrics describe one selected-page population; history export retains captures without treating overlapping polls as independent samples. The HTTP server never starts collection.

Only the opt-in CLI/combined launcher owns a transport. Process stop/restart is not a sensor reset. No autostart or networking changes are part of deployment.
