"""Bounded Windows HID probe for audited FreeTec memory reads."""

from __future__ import annotations

import argparse
import ctypes as c
import hashlib
import math
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from ctypes import wintypes as w
from pathlib import Path
from time import monotonic
from typing import Protocol

from .freetec import inspect_config_prefix

# VID, PID, revision, usage page, usage, input/output/feature report lengths.
_PROFILE = (0x1941, 0x8021, 0x0100, 0xFFA0, 1, 9, 9, 0)
_PATH_ID = re.compile(r"^\\\\\?\\hid#vid_1941&pid_8021(?=[&#])", re.IGNORECASE)
_CONFIG_REQUEST = bytes.fromhex("00 A1 00 00 20 A1 00 00 20")
_REPORT_BYTES = 9
_REPORTS = 4
_CONFIG_BYTES = 32
_IO_TIMEOUT = 6
_WORKER_TIMEOUT = 10
_LATEST_IO_TIMEOUT = 12
_LATEST_WORKER_TIMEOUT = 16
_CATCHUP_IO_TIMEOUT = 120
_CATCHUP_WORKER_TIMEOUT = _CATCHUP_IO_TIMEOUT + 4
_PAGE_BYTES = 256
_SNAPSHOT_BYTES = 3 * _CONFIG_BYTES + _PAGE_BYTES
_ANCHOR_ADDRESS = 0x0080
_OPS_ROOT = Path(__file__).resolve().parents[1] / "ops"
_STAGE_PREFIX = ".hid-probe-"
_STAGE_NAME = "capture.bin"

_INVALID_HANDLE_VALUE = c.c_void_p(-1).value
_ERROR_INSUFFICIENT_BUFFER = 122
_ERROR_NO_MORE_ITEMS = 259
_ERROR_IO_PENDING = 997
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 258
_HIDP_STATUS_SUCCESS = 0x00110000


class ProbeError(RuntimeError):
    """The probe could not produce a validated transport response."""


class ProfileError(ProbeError):
    """The HID identity or collection capabilities did not match uniquely."""


class ProbeTimeout(ProbeError):
    """The one-shot transaction or its worker exceeded its deadline."""


class ConfigTransport(Protocol):
    """Minimal injectable transport for the bounded read transactions."""

    profile: tuple[int, ...]

    def write_report(self, report: bytes, deadline: float) -> None: ...

    def read_report(self, deadline: float) -> bytes: ...


def _remaining_ms(deadline: float) -> int:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise ProbeTimeout("HID report deadline expired")
    return math.ceil(remaining * 1000)


def read_config32(transport: ConfigTransport) -> bytes:
    """Issue an address-zero A1 read; accept exactly four unnumbered reports."""
    if transport.profile != _PROFILE:
        raise ProfileError("HID profile does not match the audited FreeTec device")
    return _read_block32(transport, _CONFIG_REQUEST, monotonic() + _IO_TIMEOUT)


def _read_block32(transport: ConfigTransport, request: bytes, deadline: float) -> bytes:
    transport.write_report(request, deadline)

    payload = bytearray()
    for _ in range(_REPORTS):
        _remaining_ms(deadline)
        report = transport.read_report(deadline)
        _remaining_ms(deadline)
        if len(report) != _REPORT_BYTES or report[0] != 0:
            raise ProbeError("Unexpected HID input report framing")
        payload.extend(report[1:])
    return bytes(payload)


def _read_request(address: int) -> bytes:
    if not 0 <= address <= 0xFFFF or address % _CONFIG_BYTES:
        raise ProbeError("Expected a 32-byte-aligned, 16-bit memory address")
    # The second opcode is repeated, but those two argument bytes stay zero.
    return b"\x00\xA1" + address.to_bytes(2, "big") + b"\x20\xA1\x00\x00\x20"


def _validate_cursor(since_page: int | None, *, latest_page: bool) -> None:
    if since_page is not None and (
        not latest_page or type(since_page) is not int or not 1 <= since_page <= 255
    ):
        raise ProbeError("Invalid native resume page")


def _latest_tail_addresses(prefix: bytes, since_page: int | None = None) -> tuple[int, ...]:
    _validate_cursor(since_page, latest_page=True)
    try:
        page = inspect_config_prefix(prefix).active_page
    except ValueError as exc:
        raise ProbeError("Invalid configuration prefix; no data page selected") from exc
    # A decrease could be a reset rather than rollover. Never walk around it.
    first = min(page, since_page) if since_page is not None else page
    return (_ANCHOR_ADDRESS, *range(first * _PAGE_BYTES, (page + 1) * _PAGE_BYTES, _CONFIG_BYTES), 0)


def read_latest_page(transport: ConfigTransport, *, since_page: int | None = None) -> bytes:
    """Read through the active page, optionally starting at a previous native page."""
    _validate_cursor(since_page, latest_page=True)
    if transport.profile != _PROFILE:
        raise ProfileError("HID profile does not match the audited FreeTec device")
    started = monotonic()
    deadline = started + _LATEST_IO_TIMEOUT
    prefix = _read_block32(transport, _CONFIG_REQUEST, deadline)
    blocks = [prefix]
    addresses = _latest_tail_addresses(prefix, since_page)
    extra_pages = (len(addresses) - 2) // (_PAGE_BYTES // _CONFIG_BYTES) - 1
    if extra_pages:
        deadline = started + min(_CATCHUP_IO_TIMEOUT, _LATEST_IO_TIMEOUT + extra_pages)
    for address in addresses:
        _remaining_ms(deadline)
        block_deadline = min(deadline, monotonic() + _LATEST_IO_TIMEOUT) if extra_pages else deadline
        blocks.append(_read_block32(transport, _read_request(address), block_deadline))
    if prefix[:8] != blocks[-1][:8]:
        raise ProbeError("Configuration header changed during the snapshot")
    return b"".join(blocks)


class _GUID(c.Structure):
    _fields_ = [
        ("Data1", w.DWORD), ("Data2", w.WORD), ("Data3", w.WORD), ("Data4", c.c_ubyte * 8)
    ]


class _DeviceInterface(c.Structure):
    _fields_ = [
        ("cbSize", w.DWORD), ("Guid", _GUID), ("Flags", w.DWORD), ("Reserved", c.c_size_t)
    ]


class _HidAttributes(c.Structure):
    _fields_ = [
        ("Size", w.ULONG), ("VendorID", w.USHORT),
        ("ProductID", w.USHORT), ("VersionNumber", w.USHORT),
    ]


class _HidCaps(c.Structure):
    _fields_ = [
        ("Usage", w.USHORT), ("UsagePage", w.USHORT),
        ("InputReportByteLength", w.USHORT), ("OutputReportByteLength", w.USHORT),
        ("FeatureReportByteLength", w.USHORT), ("Reserved", w.USHORT * 17),
        ("NumberLinkCollectionNodes", w.USHORT),
        ("NumberInputButtonCaps", w.USHORT), ("NumberInputValueCaps", w.USHORT),
        ("NumberInputDataIndices", w.USHORT), ("NumberOutputButtonCaps", w.USHORT),
        ("NumberOutputValueCaps", w.USHORT), ("NumberOutputDataIndices", w.USHORT),
        ("NumberFeatureButtonCaps", w.USHORT), ("NumberFeatureValueCaps", w.USHORT),
        ("NumberFeatureDataIndices", w.USHORT),
    ]


class _Overlapped(c.Structure):
    # The Offset/OffsetHigh pair gives the same layout as the pointer union.
    _fields_ = [
        ("Internal", c.c_size_t), ("InternalHigh", c.c_size_t), ("Offset", w.DWORD),
        ("OffsetHigh", w.DWORD), ("hEvent", w.HANDLE),
    ]


class _HidTransport:
    def __init__(
        self, windows: _WindowsHid, handle: int, profile: tuple[int, ...],
        *, latest_page: bool = False, since_page: int | None = None,
    ) -> None:
        _validate_cursor(since_page, latest_page=latest_page)
        self.windows = windows
        self.handle = handle
        self.profile = profile
        self._latest_page = latest_page
        self._since_page = since_page
        self._addresses = (0,)
        self._sent = 0
        self._pending = 0
        self._prefix = bytearray()

    def write_report(self, report: bytes, deadline: float) -> None:
        if (
            self.profile != _PROFILE or self._pending or self._sent >= len(self._addresses)
            or report != _read_request(self._addresses[self._sent])
        ):
            raise ProbeError("HID command is outside the audited read sequence")
        # A negative pending count seals the handle if a transfer fails.
        self._sent += 1
        self._pending = -1
        buffer = c.create_string_buffer(report, _REPORT_BYTES)
        self.windows.transfer(self.handle, self.windows.kernel.WriteFile, buffer, deadline)
        self._pending = _REPORTS

    def read_report(self, deadline: float) -> bytes:
        if self._pending <= 0:
            raise ProbeError("No outstanding audited HID response")
        remaining = self._pending - 1
        self._pending = -1
        buffer = c.create_string_buffer(_REPORT_BYTES)
        self.windows.transfer(self.handle, self.windows.kernel.ReadFile, buffer, deadline)
        report = buffer.raw
        if report[0] != 0:
            raise ProbeError("Unexpected HID input report framing")
        # Even a caller handing us a valid-looking A1 request cannot select a
        # different range: the handle also checks its own reply and cursor.
        if self._latest_page and self._sent == 1:
            self._prefix.extend(report[1:])
            if not remaining:
                self._addresses += _latest_tail_addresses(bytes(self._prefix), self._since_page)
                self._prefix.clear()
        self._pending = remaining
        return report


class _WindowsHid:
    """The worker alone constructs this object and owns all native handles."""

    def __init__(self) -> None:
        self.hid = c.WinDLL("hid", use_last_error=True)
        self.setup = c.WinDLL("setupapi", use_last_error=True)
        self.kernel = c.WinDLL("kernel32", use_last_error=True)

        def bind(library, name, result, *args):
            function = getattr(library, name)
            function.restype = result
            function.argtypes = args

        p_guid = c.POINTER(_GUID)
        p_interface = c.POINTER(_DeviceInterface)
        p_dword = c.POINTER(w.DWORD)
        p_overlapped = c.POINTER(_Overlapped)
        bind(self.hid, "HidD_GetHidGuid", None, p_guid)
        bind(self.hid, "HidD_GetAttributes", w.BOOLEAN, w.HANDLE, c.POINTER(_HidAttributes))
        bind(self.hid, "HidD_GetPreparsedData", w.BOOLEAN, w.HANDLE, c.POINTER(c.c_void_p))
        bind(self.hid, "HidD_FreePreparsedData", w.BOOLEAN, c.c_void_p)
        bind(self.hid, "HidP_GetCaps", w.LONG, c.c_void_p, c.POINTER(_HidCaps))
        bind(self.setup, "SetupDiGetClassDevsW", w.HANDLE, p_guid, w.LPCWSTR, w.HWND, w.DWORD)
        bind(self.setup, "SetupDiDestroyDeviceInfoList", w.BOOL, w.HANDLE)
        bind(
            self.setup, "SetupDiEnumDeviceInterfaces", w.BOOL,
            w.HANDLE, c.c_void_p, p_guid, w.DWORD, p_interface,
        )
        bind(
            self.setup, "SetupDiGetDeviceInterfaceDetailW", w.BOOL,
            w.HANDLE, p_interface, c.c_void_p, w.DWORD, p_dword, c.c_void_p,
        )
        bind(
            self.kernel, "CreateFileW", w.HANDLE,
            w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE,
        )
        bind(self.kernel, "CreateEventW", w.HANDLE, c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR)
        bind(self.kernel, "CloseHandle", w.BOOL, w.HANDLE)
        bind(self.kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
        for name in ("ReadFile", "WriteFile"):
            bind(self.kernel, name, w.BOOL, w.HANDLE, c.c_void_p, w.DWORD, p_dword, p_overlapped)
        bind(self.kernel, "CancelIoEx", w.BOOL, w.HANDLE, p_overlapped)
        bind(self.kernel, "GetOverlappedResult", w.BOOL, w.HANDLE, p_overlapped, p_dword, w.BOOL)

    def candidate_paths(self) -> Iterator[str]:
        guid = _GUID()
        self.hid.HidD_GetHidGuid(c.byref(guid))
        # DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
        info = self.setup.SetupDiGetClassDevsW(c.byref(guid), None, None, 0x12)
        if info == _INVALID_HANDLE_VALUE:
            raise c.WinError(c.get_last_error())
        try:
            index = 0
            while True:
                interface = _DeviceInterface()
                interface.cbSize = c.sizeof(interface)
                if not self.setup.SetupDiEnumDeviceInterfaces(
                    info, None, c.byref(guid), index, c.byref(interface)
                ):
                    error = c.get_last_error()
                    if error == _ERROR_NO_MORE_ITEMS:
                        return
                    raise c.WinError(error)
                index += 1
                path = self._device_path(info, interface)
                # The path is only a prefilter, never the authorization to send.
                if _PATH_ID.match(path):
                    yield path
        finally:
            self.setup.SetupDiDestroyDeviceInfoList(info)

    def _device_path(self, info: int, interface: _DeviceInterface) -> str:
        size = w.DWORD()
        detail = self.setup.SetupDiGetDeviceInterfaceDetailW
        ok = detail(info, c.byref(interface), None, 0, c.byref(size), None)
        error = c.get_last_error()
        if ok or error != _ERROR_INSUFFICIENT_BUFFER:
            raise c.WinError(error)
        # SP_DEVICE_INTERFACE_DETAIL_DATA_W: cbSize is architecture-dependent,
        # but DevicePath begins after the DWORD on both x86 and x64.
        cb_size = 8 if c.sizeof(c.c_void_p) == 8 else 6
        if not cb_size <= size.value <= 65536:
            raise ProbeError("Unexpected Windows HID interface detail size")
        buffer = c.create_string_buffer(size.value)
        w.DWORD.from_buffer(buffer).value = cb_size
        if not detail(info, c.byref(interface), buffer, size.value, None, None):
            raise c.WinError(c.get_last_error())
        return bytes(buffer)[4:].decode("utf-16-le").split("\x00", maxsplit=1)[0]

    @contextmanager
    def _open(self, path: str, *, read_write: bool) -> Iterator[int]:
        # Metadata-only first. An exclusive overlapped handle prevents sharing
        # the request/response exchange with another reader when probing.
        access, share, flags = (0xC0000000, 0, 0x40000000) if read_write else (0, 3, 0)
        handle = self.kernel.CreateFileW(path, access, share, None, 3, flags, None)
        if handle == _INVALID_HANDLE_VALUE:
            raise c.WinError(c.get_last_error())
        try:
            yield handle
        finally:
            self.kernel.CloseHandle(handle)

    def _profile(self, handle: int) -> tuple[int, ...]:
        attributes = _HidAttributes()
        attributes.Size = c.sizeof(attributes)
        if not self.hid.HidD_GetAttributes(handle, c.byref(attributes)):
            raise c.WinError(c.get_last_error())
        identity = (attributes.VendorID, attributes.ProductID, attributes.VersionNumber)
        if identity != _PROFILE[:3]:
            raise ProfileError("HID VID, PID or revision does not match")
        preparsed = c.c_void_p()
        if not self.hid.HidD_GetPreparsedData(handle, c.byref(preparsed)):
            raise c.WinError(c.get_last_error())
        try:
            caps = _HidCaps()
            if self.hid.HidP_GetCaps(preparsed, c.byref(caps)) != _HIDP_STATUS_SUCCESS:
                raise ProbeError("Windows could not read HID collection capabilities")
        finally:
            self.hid.HidD_FreePreparsedData(preparsed)
        return identity + (
            caps.UsagePage, caps.Usage, caps.InputReportByteLength,
            caps.OutputReportByteLength, caps.FeatureReportByteLength,
        )

    def profile_by_path(self, path: str) -> tuple[int, ...]:
        with self._open(path, read_write=False) as handle:
            return self._profile(handle)

    @contextmanager
    def open_transport(
        self, path: str, *, latest_page: bool = False, since_page: int | None = None,
    ) -> Iterator[_HidTransport]:
        with self._open(path, read_write=True) as handle:
            yield _HidTransport(self, handle, self._profile(handle),
                                latest_page=latest_page, since_page=since_page)

    def transfer(self, handle: int, operation, buffer, deadline: float) -> None:
        """Run one report I/O, keeping all buffers alive through cancellation."""
        kernel = self.kernel
        overlapped = _Overlapped()
        transferred = w.DWORD()
        event = kernel.CreateEventW(None, True, False, None)
        if not event:
            raise c.WinError(c.get_last_error())
        overlapped.hEvent = event
        state = c.byref(overlapped)
        pending = False
        try:
            _remaining_ms(deadline)
            if not operation(handle, buffer, _REPORT_BYTES, None, state):
                error = c.get_last_error()
                if error != _ERROR_IO_PENDING:
                    raise c.WinError(error)
                pending = True
                status = kernel.WaitForSingleObject(event, _remaining_ms(deadline))
                if status == _WAIT_TIMEOUT:
                    raise ProbeTimeout("HID report did not complete before its deadline")
                if status != _WAIT_OBJECT_0:
                    raise c.WinError(c.get_last_error())

            if not kernel.GetOverlappedResult(handle, state, c.byref(transferred), False):
                raise c.WinError(c.get_last_error())
            pending = False
            if transferred.value != _REPORT_BYTES:
                raise ProbeError("HID report transfer was not exactly nine bytes")
            _remaining_ms(deadline)
        finally:
            if pending:
                # A cancel request does not complete the I/O. Drain it before
                # releasing the OVERLAPPED, event or buffer. The process-level
                # watchdog bounds a blocked driver even during cancellation.
                kernel.CancelIoEx(handle, state)
                kernel.GetOverlappedResult(handle, state, c.byref(transferred), True)
            kernel.CloseHandle(event)


def _collect_config(
    api: _WindowsHid, *, latest_page: bool = False, since_page: int | None = None,
) -> bytes:
    _validate_cursor(since_page, latest_page=latest_page)
    paths = list(api.candidate_paths())
    if len(paths) != 1:
        raise ProfileError("Expected exactly one matching FreeTec HID interface")
    path = paths[0]
    if api.profile_by_path(path) != _PROFILE:
        raise ProfileError("HID collection capabilities do not match")
    with api.open_transport(path, latest_page=latest_page, since_page=since_page) as transport:
        return read_latest_page(transport, since_page=since_page) if latest_page else read_config32(transport)


def _safe_output(path: Path) -> Path:
    directory = path.parent.resolve(strict=True)
    if not directory.is_relative_to(_OPS_ROOT) or not directory.is_dir():
        raise ProbeError("Output must be inside an existing directory under the project's ops/")
    # Restricted basename prevents Win32 device aliases and alternate data
    # streams. The final component is deliberately not resolved or followed.
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*\.bin", path.name, re.IGNORECASE | re.ASCII):
        raise ProbeError("Output must have a simple .bin filename")
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", path.name.split(".")[0], re.IGNORECASE):
        raise ProbeError("Output cannot use a reserved Windows device name")
    return directory / path.name


def _worker(output: Path, *, latest_page: bool = False, since_page: int | None = None) -> int:
    try:
        stage = _safe_output(output)
        if stage.name != _STAGE_NAME or not stage.parent.name.startswith(_STAGE_PREFIX):
            raise ProbeError("Worker requires a private staging file")
        if os.path.lexists(stage):
            raise FileExistsError
        payload = _collect_config(_WindowsHid(), latest_page=latest_page, since_page=since_page)
        with stage.open("xb") as file:
            file.write(payload)
        return 0
    except ProfileError:
        return 3
    except ProbeTimeout:
        return 4
    except ProbeError:
        return 5
    except OSError:
        return 6


def _capture(output: Path, *, latest_page: bool = False, since_page: int | None = None) -> bytes:
    _validate_cursor(since_page, latest_page=latest_page)
    output = _safe_output(output)
    if os.path.lexists(output):
        raise FileExistsError
    with tempfile.TemporaryDirectory(prefix=_STAGE_PREFIX, dir=output.parent) as temp:
        stage = Path(temp) / _STAGE_NAME
        command = [
            sys.executable, "-E", "-S", "-m", "filament_monitor.usb_probe", "--_worker",
            "--confirm-read-config", "--output", os.fspath(stage),
        ]
        if latest_page:
            command.append("--latest-page")
        timeout = _LATEST_WORKER_TIMEOUT if latest_page else _WORKER_TIMEOUT
        expected_bytes = _SNAPSHOT_BYTES if latest_page else _CONFIG_BYTES
        if since_page is not None:
            command.extend(["--_since-page", str(since_page)])
            timeout = _CATCHUP_WORKER_TIMEOUT
            expected_bytes += (255 - since_page) * _PAGE_BYTES
        child = subprocess.Popen(
            command, cwd=_OPS_ROOT.parent, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        try:
            returncode = child.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            # The worker spawns no descendants. Windows can defer actual
            # termination while kernel I/O drains; never wait without a bound.
            child.kill()
            try:
                child.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                pass
            if isinstance(exc, KeyboardInterrupt):
                raise
            raise ProbeTimeout(f"HID worker exceeded {timeout} seconds; termination requested") from exc
        if returncode == 3:
            raise ProfileError("No unique matching FreeTec HID profile")
        if returncode == 4:
            raise ProbeTimeout("HID report transaction timed out")
        if returncode == 5:
            raise ProbeError("HID report transaction failed validation")
        if returncode != 0:
            raise ProbeError("HID worker failed; check that the logger is present and not in use")
        with stage.open("rb") as file:
            payload = file.read(expected_bytes + 1)
        if since_page is not None:
            addresses = _latest_tail_addresses(payload[:_CONFIG_BYTES], since_page)
            expected_bytes = (1 + len(addresses)) * _CONFIG_BYTES
            if payload[:8] != payload[-32:-24]:
                raise ProbeError("Configuration header changed during the snapshot")
        if len(payload) != expected_bytes:
            raise ProbeError(f"HID worker did not produce exactly {expected_bytes} bytes")
        # No copying into the final path: a hard link on the same volume is
        # atomic and fails if another process claimed the destination.
        os.link(stage, output)
        return payload


def main(argv: Sequence[str] | None = None) -> int:
    """Run the explicitly acknowledged read and print only status and a checksum."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True, help="New .bin file under local ops/")
    parser.add_argument("--confirm-read-config", action="store_true", required=True)
    parser.add_argument(
        "--latest-page", action="store_true",
        help="Also read the logger anchor and one active measurement page (352-byte snapshot)",
    )
    parser.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--_since-page", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args._since_page is not None and not (args._worker and args.latest_page):
        parser.error("A resume page is valid only for a native snapshot worker.")
    if sys.platform != "win32":
        print("Probe failed: Windows is required", file=sys.stderr)
        return 1
    if args._worker:
        return _worker(args.output, latest_page=args.latest_page, since_page=args._since_page)
    try:
        payload = _capture(args.output, latest_page=args.latest_page)
    except FileExistsError:
        print("Probe failed: output already exists", file=sys.stderr)
        return 1
    except ProbeError as exc:
        print(f"Probe failed: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError):
        print("Probe failed: could not safely create local output", file=sys.stderr)
        return 1
    print(f"Captured {len(payload)} bytes; SHA-256 {hashlib.sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
