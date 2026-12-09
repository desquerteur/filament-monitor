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

Physical USB logger -- no verified adapter yet --X
Phone network access -- loopback-only service --X
```

The backend uses Python's standard library and SQLite; the frontend uses browser-native HTML/CSS/JavaScript with no remote assets. Static files are served from the checkout, not a separately maintained build copy. The Windows launcher invokes the same CLI and database convention.

## Measurement semantics

Each reading has UTC time, Celsius temperature, relative humidity percentage, source and an explicit live/demo classification. Validation belongs at the ingestion boundary. CSV import is transactional; incorrect rows do not leave a partially imported dataset. Duplicate imports are retained intentionally in the current implementation; callers must avoid accidental reimports.

Statistics operate over the entire selected dataset. Charts and recent tables intentionally show smaller latest-reading windows. Means are arithmetic sample means, not time-weighted averages. Different sampling rates or duplicate rows therefore affect the result. Stored readings are historical records, not evidence that a sensor is currently online.

## Presentation versus capability

The UI never invents live values. It consumes only `kind=live`, differentiates empty/error/stale states and identifies lack of verified hardware acquisition. Label knowledge does not change transport status: a product photo establishes its marketed model, not MCU identity, HID association or protocol support.

A responsive phone viewport does not expose a server to a physical phone. Network access, authentication and Wi-Fi provisioning are separate future components with separate acceptance gates. Likewise, GitHub release metadata is not an automatic updater.

## Future adapter seam — proposal, not implementation

A hardware adapter should produce the same validated measurement contract without changing dashboard code. It must preserve raw provenance, units, clock interpretation, missing-data semantics and reconnect behavior. Device-reported local timestamps need an explicit timezone policy; they cannot safely be treated as UTC by default. Offline vendor CSV normalization provides a useful bridge while this work is blocked.

The exact USB/photo association, original-software revision match and bounded memory-read framing have now been demonstrated. A general adapter still needs audited initialization/request scope, preserved captures and an explicit timestamp/provenance policy. Do not reuse a weather-station driver merely because a USB ID matches. Firmware work requires the additional electrical/backup/recovery gates in [hardware](hardware.md).

## Repository maintenance

Tests run without hardware access. Keep code, schema examples and documentation in one reviewed change. Changes to static UI sources are served directly without manual export/copy steps. Real databases, exports, binary dumps and credentials stay outside Git. See [verification](verification.md) for what was actually checked and [roadmap](roadmap.md) for what remains.
