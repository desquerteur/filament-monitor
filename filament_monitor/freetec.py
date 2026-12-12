"""Pure, conservative diagnostics for the original FreeTec black logger.

Protocol facts are documented in docs/hardware.md; no transport is opened here.
A plausible configuration is not a cryptographically authenticated identity.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ConfigPrefix:
    temperature_display_unit: str
    interval_minutes: int
    active_page: int
    page_mirror: int
    date_order: str
    config_version: str


def inspect_config_prefix(payload: bytes) -> ConfigPrefix:
    """Inspect only non-identifying fields; never return name/serial bytes 8..15."""
    if len(payload) != 32:
        raise ValueError("configuration prefix must be exactly 32 bytes")
    if payload[0] not in (0, 255) or payload[5] not in (0, 255):
        raise ValueError("unrecognized unit/date flags")
    if not 1 <= payload[1] <= 240:
        raise ValueError("sampling interval outside documented 1..240 minutes")
    if not 1 <= payload[2] <= 255:
        raise ValueError("invalid active data page")
    if payload[3] not in (payload[2], 255):
        raise ValueError("active page mirrors disagree")
    return ConfigPrefix(
        "C" if payload[0] else "F", payload[1], payload[2], payload[3],
        "DM" if payload[5] else "MD", payload[6:8].hex(),
    )


def decode_record(payload: bytes) -> tuple[float, int, int] | None:
    """Return Celsius, RH percent and interval minutes; no timestamp inference.

    An erased slot starts with 0xFF. This function alone never promotes a sample
    into the live dataset or claims current measurement time.
    """
    if len(payload) != 4:
        raise ValueError("log record must be exactly four bytes")
    if payload[0] == 255:
        return None
    magnitude = ((payload[0] & 3) * 256 + payload[1] - 400) / 10
    temperature = -magnitude if payload[0] & 128 else magnitude
    humidity, interval = payload[2], payload[3]
    if not -40 <= temperature <= 60 or not 0 <= humidity <= 100:
        raise ValueError("measurement outside original logger's plausible range")
    if not 1 <= interval <= 240:
        raise ValueError("invalid record interval")
    return temperature, humidity, interval

@dataclass(frozen=True)
class StoredRecord:
    address: int
    temperature_c: float
    humidity_pct: int
    interval_minutes: int


@dataclass(frozen=True)
class LatestSnapshot:
    config: ConfigPrefix
    start_address: int | None
    logger_start_local: str | None
    records: tuple[StoredRecord, ...]
    measurement_timestamps_verified: bool = False


def inspect_latest_snapshot(payload: bytes) -> LatestSnapshot:
    """Decode a bounded prefix/anchor/page/prefix bundle without clock guesses."""
    if len(payload) != 352:
        raise ValueError("latest-page snapshot must contain exactly 352 bytes")
    return inspect_native_snapshot(payload)[0]


def inspect_native_snapshot(payload: bytes) -> tuple[LatestSnapshot, ...]:
    """Decode consecutive pages ending at the reported active page, without wrapping.

    All pages share the actual device configuration. Page numbers come from the
    records' physical addresses; only the last page may be empty or partial.
    """
    from datetime import datetime

    count, remainder = divmod(len(payload) - 96, 256)
    if remainder or not 1 <= count <= 255:
        raise ValueError("invalid native snapshot length")
    prefix, anchor, final_prefix = payload[:32], payload[32:64], payload[-32:]
    config = inspect_config_prefix(prefix)
    inspect_config_prefix(final_prefix)
    if prefix[:8] != final_prefix[:8]:
        raise ValueError("logger state changed during the bounded snapshot")
    first_page = config.active_page - count + 1
    if first_page < 1:
        raise ValueError("native page range crosses the configuration block")
    start_address = int.from_bytes(anchor[:2], "big")
    logger_start_local = None
    if start_address == 65535:
        start_address = None
    else:
        if not 256 <= start_address <= 65532 or start_address % 4:
            raise ValueError("unrecognized logger start address")
        try:
            logger_start_local = datetime(
                2000 + anchor[2], *anchor[3:8],
            ).isoformat()
        except ValueError as exc:
            raise ValueError("invalid logger-local start time") from exc
    pages = []
    for index in range(count):
        begin = 64 + index * 256
        records = _decode_page(payload[begin:begin + 256], first_page + index)
        if index < count - 1 and len(records) != 64:
            raise ValueError("incomplete page before the active page")
        pages.append(LatestSnapshot(config, start_address, logger_start_local, records))
    return tuple(pages)


def _decode_page(page: bytes, number: int) -> tuple[StoredRecord, ...]:
    records = []
    for offset in range(0, 256, 4):
        decoded = decode_record(page[offset:offset+4])
        if decoded is None:
            break
        temperature, humidity, interval = decoded
        records.append(StoredRecord(
            number * 256 + offset, temperature, humidity, interval,
        ))
    return tuple(records)
