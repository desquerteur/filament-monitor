# Original FreeTec USB read protocol audit

Status: 9 December 2026. **Physical USB correlation and two independent protocol implementations agree. A configuration read and two bounded selected-page snapshots have succeeded on the actual device. Original measurement times remain unknown.** This is not a firmware extraction or flashing interface.

## Evidence chain

1. Noriel's USB-only unplug/replug correlated the photographed FreeTec NC7004-675 to `1941:8021 / REV 0100`.
2. Standard Windows HID descriptor inquiry (access zero) found usage page `0xFFA0`, usage `1`, 9-byte input/output reports, no feature reports. These inquiries sent no measurement/control reports.
3. The [official original software download](https://srv-sftp.pearl.de/treiber/NC7004_12_88918.exe), linked from [official support](https://www.pearl.de/support/product.jsp?pdid=REF70043), was extracted **offline**, never installed, run or loaded. The embedded native x86 application explicitly checks VID `1941`, PID `8021` and version `0100`. Its block-read helper at virtual address `0x40D580` uses the framing below. Vendor binaries and extracted code stay local and are not redistributed.
4. The independent [Android USB Dataloggerreader](https://codeberg.org/kollo/USBDataloggerreader-Android/src/commit/ff7c853e688796ff6ea80dd35b702aba9dc8b204/app/src/main/java/com/drhoffmannstoolsdataloggerreader/Logger.java) routes the exact USB ID to its original black FreeTec implementation. [Freetec.java](https://codeberg.org/kollo/USBDataloggerreader-Android/src/commit/ff7c853e688796ff6ea80dd35b702aba9dc8b204/app/src/main/java/com/drhoffmannstoolsdataloggerreader/Freetec.java) distinguishes memory reads from configuration/register writes. This audit used protocol facts; no vendor application code is incorporated into this project.

The V2 `10c4:8468` reader is a different implementation and remains unsuitable as a drop-in driver.

## Narrow first inquiry

Read only the first 32 configuration bytes, address zero:

```text
Windows output report:
00 A1 00 00 20 A1 00 00 20
^  ^----- eight-byte device payload -----^
report ID zero

Expected response:
4 consecutive input reports, exactly 9 bytes each;
each starts with report ID zero and contains 8 payload bytes.
Concatenate the 4 payloads to obtain 32 bytes.
```

The original Windows application uses `WriteFile` / `ReadFile` for these reports. The default probe is limited to this one constant command, with profile checks, overlapped I/O timeouts, an outer process watchdog and no retries or fallback. A host output report is required to request a read; this is **not passive sniffing**, but its audited command is a memory-read request, not a configuration write.

No reply signature authenticates the model. Plausible response flags and intervals are corroboration, not proof. Raw configuration contains name/serial fields at offsets 8–15 and must remain in ignored local storage; diagnostic output must exclude those fields.

## Explicitly excluded operations

- `A0` memory writes; `A2` register writes, clock/latch updates and counter resets.
- The vendor application's full workflow, which reads then writes `FF` at address `0x20`, and may synchronize the clock through addresses `0x10–0x16`.
- Android `read_clock`, which despite its name writes a latch.
- HID feature requests, buffer flush/reset, guessed drivers, firmware erase/programming and electrical debug access.

Opening the vendor application is therefore not a substitute for the isolated inquiry.

## Interpretation boundaries

The initial 32 bytes are configuration, **not temperature/humidity readings**. A sanitized configuration diagnostic can inspect unit/date flags, interval, page state and configuration version while omitting name/serial fields. The configuration version is distinct from the USB version number.

The original logger stores four-byte records in data memory beginning at `0x0100`: packed temperature, whole-percent RH and interval minutes. The pure decoder is tested with synthetic records; it does not open a device, establish timestamp provenance, import records or prove calibration. A record's sampling time must not be invented from the host read time. Further acquisition requires a separately bounded, reviewed read path and timestamp policy.

No Wi-Fi capability, MCU identity, firmware backup or safe reflash/recovery path follows from this USB protocol.


## Bounded selected-page mode

`--latest-page` reads configuration prefix (32 bytes), start anchor at `0x0080` (32 bytes), the one active data page selected by the validated prefix (256 bytes), and the prefix again (32 bytes). It requires matching first-eight-byte headers before/after. Total: 352 bytes, 11 `A1` requests and 44 input reports, a 12-second transaction deadline and 16-second worker watchdog. It does not expose arbitrary read addresses or write opcodes.

For a nonzero address, only the first opcode's address fields change:

```text
00 A1 addr_hi addr_lo 20 A1 00 00 20
```

The second pair remains zero. Literal, independent nonzero-address regression tests cover this requirement.

Actual capture progression preserved all prior decoded records and added a stored record between two host observations. This demonstrates that logging advances; it does not recover the samples' original clock timestamps, establish calibration, or make every record on a circular-memory page part of the current session. Raw captures, personal measurement values and identifiers remain outside Git.

The pure decoder stops at the first erased record, checks plausible original-sensor ranges, omits identifying fields and never assigns a measurement timestamp. Configuration version is not a firmware binary or a recovery method.
