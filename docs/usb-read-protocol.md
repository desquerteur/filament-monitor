# Original FreeTec USB read protocol audit

Status: 15 December 2026. **Physical USB correlation and two independent protocol implementations agree. Configuration and selected-page reads have succeeded on the actual device. Multi-page catch-up has been verified after a real USB disconnect. Original measurement times remain unknown.** This is not a firmware extraction or flashing interface.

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

## Reconnecting after offline logging

The collector uses the previous native page (or the retained PC clear cursor), not
an operator-imported file, as its resume position. It reads the same prefix and
anchor, then consecutive complete 256-byte banks from that page through the
current active page, and finally the prefix again. The native handle independently
limits requests to that sequence based on its own first response. Only the same
32-byte `A1` requests are used. The public `--latest-page` diagnostic and manual
file import still use a single 352-byte snapshot.

For **N** pages, the raw native file contains **96 + 256N** bytes. The read uses
**3 + 8N** requests, with four input reports per request. At the maximum of 255
pages this is 65,376 bytes, 2,043 requests and 8,172 reports. The initial prefix
and ordinary one-page read retain a 12-second I/O deadline. Each additional page
adds one second to the transaction budget up to 120 seconds total; any single
block is limited to 12 seconds. The resume worker has a 124-second process
watchdog because the page count is unknown before opening USB. The collector
can finish an in-flight read when the window closes. There is no immediate retry.

- No cursor or a lower active page means **active page only**. A reset and a
  rollover can look alike. The reader does not walk across page 255 to page 1,
  recover overwritten slots, or assume a full memory cycle can be detected.
- Each earlier page must have 64 valid records. An incomplete earlier page,
  invalid record, changing configuration header, or inconsistent saved prefix
  prevents importing a partial continuation. The next poll starts from the
  last successful cursor.
- The last page remains the current snapshot. Additional older slots can appear
  in `catchup_records`. A group first seen after reconnection shares one PC
  observation time. The chart may separately estimate individual times as
  described below. This is retrieval, not a command to start logging.
- While waiting for a physical reset, the collector first checks the active page.
  If its pointer is mirrored, greater than one and not full, a second bounded
  read checks continuity from page one to handle a delayed reconnect. Only
  a non-full matching pointer below the prior page with a complete read from
  page one releases this hold.
  The collector removes the newly rejected raw file on a reset hold, not existing
  backups. A page and mirror of 1 are the expected immediate signal,
  not proof that every memory cell has been erased. The Android reader treats
  mirror `FF` as “memory full”; its [NC7004 simulator fixture](https://codeberg.org/kollo/USBDataloggerreader-Android/src/commit/ff7c853e688796ff6ea80dd35b702aba9dc8b204/app/src/main/java/com/drhoffmannstoolsdataloggerreader/Simulator.java)
  uses page/mirror `01 01`. Neither is a measured post-reset result on this unit.

### Verification

The software regression test simulates a disconnect after two slots on page 82,
then supplies complete pages 82 and 83 and two slots on page 84. The guarded
transport, worker, decoder and SQLite path recover exactly 128 new addresses.
A repeat capture adds none. Separate protocol tests exercise the full forward
range and a page decrease. No physical device is opened by these tests.

For a physical check, establish a native baseline, disconnect only the logger
with its battery in place, wait several configured logging intervals, then
reconnect and compare stored addresses. To test a page transition, allow enough
intervals to cross the current page's remaining slots. A successful read alone
does not prove battery-backed logging: check for newly occupied slots and verify
they are not counted again on the next poll.

## Interval-based time estimates

The four-byte slot has no wall-clock field. In the checked reconnect captures
the start address at `0x0080` was erased (`FF FF`), so the local start anchor
was absent. Even a populated local date would need a verified time zone and
clock alignment. No clock latch, write or new USB request is used.

For adjacent native captures at UTC times **A** and **B**, let **n ≥ 2** be the
number of new consecutive four-byte slots and **I** their common interval.
Require a matching prefix or validated forward continuation, a previous slot
immediately before the new run, and the same interval on that slot and in the
current configuration. Exclude the first read after a clear. Assuming continuous
logging, the first new slot must fall in both windows:

- after A and no later than A + I;
- after B − nI and no later than B − (n − 1)I.

Use the midpoint of a positive-width intersection, then add I per subsequent slot.
For a late read only, when **nI >= 24 hours** and **I <= B - A - nI <= I + 60 seconds**,
use A + I/2 as the first estimate instead. This bounded fallback assumes continuity
from A, not timing confirmation from B. It keeps every address and interval check.
Reject all other empty or zero-width intersections. Never stretch the interval.
Compute before applying the response limit so pagination cannot move a point.
Only the observation response receives estimate fields. PC capture timestamps,
sensor timestamp nulls, original bytes and saved rows do not change.

The intersection bounds the phase to at most one interval **under the model**.
Clock jumps, drift, pauses, undetectable overwrites or read latency can violate
the model. A matching count is not an independent timestamp for each sample.
