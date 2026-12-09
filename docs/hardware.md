# Hardware evidence and compatibility

Status: 9 December 2026. **Product label identified; board revision, protocol and recovery are not verified.** No device I/O, driver replacement, reset or firmware modification is part of this foundation.

## Observed evidence

The supplied label identifies **FreeTec NC7004-675**, powered by a **3 V CR2032**. The enclosure has an LCD, minus/SET/plus controls and a USB connection. The display was blank in the supplied photograph; this does not establish a hardware fault. Unique label identifiers and original photographs are deliberately excluded from this repository.

Read-only Windows PnP inspection reported USB **VID 1941 / PID 8021 / REV 0100**, working HID interfaces and the standard `HidUsb` / `input.inf` driver. **Association of that USB device with the photographed FreeTec has not been proven.** It could be a different peripheral or a different logger revision. The V2 candidate ID 10c4:8468 was absent. These are descriptors, not proof of a particular MCU or wire protocol. No serial adapter was identified. The application does not open the device; its disconnected/unverified status is intentional, even while Windows lists a USB peripheral.

## Official product references and revision trap

The [official FreeTec support page](https://www.free-tec.de/USB-Temperatur-REF-70043-919.shtml) describes the older family with 16,320 records and a 60-second minimum interval. It links an [older FreeTec manual](https://www.pearl.de/pdocs/NC7004_11_93776.pdf), a [V2 manual](https://www.pearl.de/pdocs/NC7004_11_191031.pdf), and an [official executable download](https://www.pearl.de/treiber/NC7004_12_88918.exe). These are research references, not installation instructions. The executable was not run.

The [PEARL-hosted NC-7004-675 manual](https://microsites.pearl.de/storage/rel/52/237919.pdf) is branded inFactory and describes a newer revision: 20,736 records and an eight-second minimum interval. It describes a display sleep mode that preserves logging (page 11). The model string alone therefore does not select a memory map or firmware image. Its USB power specification is not a debug-pin or MCU voltage specification.

**Do not reset to diagnose the blank display.** The official FreeTec FAQ describes a battery/SET reset that erases stored measurements. Preserve data first. Button holds, battery removal, clock changes, calibration and logging-mode changes remain outside the current work.

## Protocol candidates: inspect source, do not execute

| Candidate | Primary evidence | Assessment |
|---|---|---|
| pywws | [Getting started](https://pywws.readthedocs.io/en/latest/guides/getstarted.html) associates 1941:8021 with weather stations | Shared IDs are a lead, not compatibility proof |
| pywws USB transport | [weatherstation.py](https://github.com/jim-easterbrook/pywws/blob/master/src/pywws/weatherstation.py) sends an outbound command before reading; [device_pyusb1.py](https://github.com/jim-easterbrook/pywws/blob/master/src/pywws/device_pyusb1.py) resets/configures the device on opening | Its test/read utilities are not passive descriptor inspection |
| freetecreader V2 | [Author README](https://github.com/hoehermann/freetecreader) explicitly distinguishes NC7004 from WH1080; [source](https://github.com/hoehermann/freetecreader/blob/master/freetecreader.py) targets 10c4:8468 and sends HID requests | Different USB ID from the observed device; Linux-tested candidate, not an approved Windows reader |

No protocol commands from either project have been sent. Changing freetecreader's USB IDs would not resolve the incompatible memory-map risk. Its data dump is not demonstrated to contain executable firmware.

## Gates for any future hardware work

1. Correlate this exact physical unit, USB descriptors and revision-specific manual/software. Marketing identity is already known; another identical label photo is unnecessary. A user-controlled USB-only unplug/replug with before/after PnP comparison can resolve the association; leave battery and buttons untouched.
2. Audit initialization and every request for resets, configuration changes and data deletion. Identify the OS transport without replacing a working driver speculatively.
3. Prefer an existing, backed-up vendor CSV export before a new hardware reader. Compare timestamps and units against the display and a known reference; keep raw exports unchanged.
4. Before electrical/debug work: identify board/MCU, pinout, logic levels, power domains and back-powering risks. The CR2032 label is insufficient.
5. Before firmware replacement: establish a supported bootloader/debug interface, read protection and a documented recovery path. Back up firmware and calibration/configuration where supported; verify hashes and a restoration procedure. If backup is impossible, document that explicitly and do not assume recovery.

There is **no verified Wi-Fi/radio capability, firmware extraction method, flashable image or recovery procedure**. Firmware binaries generally do not recover their original source code. Reflashing is blocked; reliable USB ingestion may be achievable without reflashing once the protocol is verified.
