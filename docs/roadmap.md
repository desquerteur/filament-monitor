# Roadmap and acceptance gates

This is a hardware-independent foundation, not completed device firmware. Capabilities are promoted only after the relevant checks pass.

| Stage | State | Acceptance gate |
|---|---|---|
| Local CSV statistics and responsive dashboard | Implemented and tested | Import/export, validation, dataset isolation, aggregate correctness and empty/error UI tests |
| Product identification | Physical USB correlation verified | FreeTec NC7004-675 label and read-only HID descriptors recorded without unique identifiers |
| Exact USB protocol | Bounded original-protocol reads demonstrated | Audit commands and initialization; acquire preserved real sample; compare decoded readings to known values without destructive operations |
| Automatic local collection | Explicit foreground watcher implemented | Verified adapter, bounded polling, UTC/provenance handling, reconnect and malformed-data tests |
| Phone access over network | Wireless not configured; wired USB/PC bridge tested | Explicit authenticated/private transport; actual phone test; no public exposure |
| Native Wi-Fi provisioning | Blocked | Prove this unit has suitable radio hardware and a supported provisioning interface; otherwise document a PC bridge instead |
| Firmware backup/replacement | Blocked | Exact MCU/board/electrical limits, trusted image, original backup where possible and verified recovery route |
| GitHub release checking | Read-only helper | Correct intended repository, safe handling of missing/draft/prerelease metadata |
| Automatic software/firmware updates | Not implemented | Trusted provenance, checksums, compatibility checks, rollback/recovery and explicit approval boundary |

## Next useful integration

Preserve an existing vendor export, if available, and map it to the [normalized CSV schema](usage.md). The official FreeTec support page documents CSV export from the vendor application's table view; its graph view is not that export. Do not assume a vendor CSV already matches our columns, units, delimiters or UTC requirements.

The open-source V2 reader remains a different protocol. Original-vendor and pinned Android audits instead supported the tested bounded `A1` read path; see [USB protocol details](usb-read-protocol.md). No purchase, paid service or paid CI job is needed for the foundation. Tests should run locally without hardware access. Release/publish approval and actual tests remain separate from this roadmap.
