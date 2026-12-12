"""Tests for the bounded read-only USB probe; no real HID calls."""
import ctypes
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from filament_monitor import usb_probe


class FakeTransport:
    def __init__(self, reports, profile=(0x1941, 0x8021, 0x0100, 0xFFA0, 1, 9, 9, 0)):
        self.reports = iter(reports)
        self.profile = profile
        self.calls = []

    def write_report(self, report, deadline):
        self.calls.append(("write", report, deadline))

    def read_report(self, deadline):
        self.calls.append(("read", deadline))
        return next(self.reports)


def config_prefix(page=0x52, mirror=0xFF):
    return bytes((0xFF, 1, page, mirror, 0, 0xFF, 1, 5)) + b"\x00" * 24


def input_reports(data):
    return [b"\x00" + data[i:i + 8] for i in range(0, len(data), 8)]


class ProtocolTests(unittest.TestCase):
    def test_exactly_one_fixed_command_and_four_reports(self):
        chunks = [bytes(range(begin, begin + 8)) for begin in range(0, 32, 8)]
        transport = FakeTransport([b"\x00" + chunk for chunk in chunks])

        self.assertEqual(usb_probe.read_config32(transport), bytes(range(32)))
        self.assertEqual(
            [call[0] for call in transport.calls], ["write", "read", "read", "read", "read"]
        )
        self.assertEqual(transport.calls[0][1], bytes.fromhex("00 A1 00 00 20 A1 00 00 20"))
        self.assertEqual(len({call[-1] for call in transport.calls}), 1)

    def test_wrong_profile_never_sends(self):
        expected = [0x1941, 0x8021, 0x0100, 0xFFA0, 1, 9, 9, 0]
        for field in range(len(expected)):
            with self.subTest(field=field):
                profile = expected.copy()
                profile[field] ^= 1
                transport = FakeTransport([], tuple(profile))
                with self.assertRaises(usb_probe.ProfileError):
                    usb_probe.read_config32(transport)
                self.assertEqual(transport.calls, [])

    def test_malformed_input_report_aborts_without_retry(self):
        for bad in (b"", b"\x00" * 8, b"\x00" * 10, b"\x01" + b"\x00" * 8):
            with self.subTest(report=bad):
                transport = FakeTransport([b"\x00" * 9, bad])
                with self.assertRaises(usb_probe.ProbeError):
                    usb_probe.read_config32(transport)
                self.assertEqual([call[0] for call in transport.calls], ["write", "read", "read"])

    def test_expired_deadline_stops_before_read(self):
        transport = FakeTransport([])
        with patch.object(usb_probe, "monotonic", side_effect=[100.0, 111.0]):
            with self.assertRaises(usb_probe.ProbeTimeout):
                usb_probe.read_config32(transport)
        self.assertEqual([call[0] for call in transport.calls], ["write"])


class LatestPageTests(unittest.TestCase):
    def test_resume_reads_only_forward_contiguous_pages_with_a1(self):
        for start, active in ((1, 3), (253, 255), (1, 255), (255, 1), (75, 75)):
            with self.subTest(start=start, active=active):
                prefix = config_prefix(active)
                first = min(start, active)
                payload = prefix + bytes(32 + (active - first + 1) * 256) + prefix
                transport = FakeTransport(input_reports(payload))
                with patch.object(usb_probe, "monotonic", return_value=100):
                    self.assertEqual(usb_probe.read_latest_page(transport, since_page=start), payload)
                expected = [0, 128, *range(first * 256, (active + 1) * 256, 32), 0]
                self.assertEqual([call[1] for call in transport.calls if call[0] == "write"], [
                    bytes.fromhex(f"00 A1 {address:04x} 20 A1 00 00 20") for address in expected
                ])
                self.assertLessEqual(max(call[-1] for call in transport.calls), 220)
                if first == active:
                    self.assertEqual({call[-1] for call in transport.calls}, {112})

    def test_bad_cursor_never_sends(self):
        for page in (False, 0, 256, "1", 2.5):
            transport = FakeTransport([])
            with self.subTest(page=page), self.assertRaises(usb_probe.ProbeError):
                usb_probe.read_latest_page(transport, since_page=page)
            self.assertEqual(transport.calls, [])

    def test_nonzero_requests_match_literal_audited_framing(self):
        for address, expected in (
            (0x0080, "00 A1 00 80 20 A1 00 00 20"),
            (0x5200, "00 A1 52 00 20 A1 00 00 20"),
            (0x52E0, "00 A1 52 E0 20 A1 00 00 20"),
        ):
            with self.subTest(address=hex(address)):
                self.assertEqual(usb_probe._read_request(address), bytes.fromhex(expected))

    def test_exact_snapshot_layout_and_requests_in_one_deadline(self):
        for page in (1, 0x52, 0xFF):
            with self.subTest(page=page):
                prefix = config_prefix(page)
                end = prefix[:8] + bytes(range(24))
                anchor = bytes(reversed(range(32)))
                data = bytes(range(256))
                payload = prefix + anchor + data + end
                transport = FakeTransport(input_reports(payload))
                with patch.object(usb_probe, "monotonic", return_value=100):
                    self.assertEqual(usb_probe.read_latest_page(transport), payload)
                expected = [bytes.fromhex("00 A1 00 00 20 A1 00 00 20"),
                            bytes.fromhex("00 A1 00 80 20 A1 00 00 20")]
                for low in range(0, 256, 32):
                    expected.append(bytes.fromhex(f"00 A1 {page:02x} {low:02x} 20 A1 00 00 20"))
                expected.append(expected[0])
                self.assertEqual(len(payload), 352)
                self.assertEqual(
                    transport.calls,
                    [call for report in expected
                     for call in [("write", report, 112)] + [("read", 112)] * 4],
                )

    def test_initial_malformed_prefix_stops_before_anchor(self):
        for prefix in (config_prefix(0), config_prefix(mirror=0x53), b"\x01" * 32):
            with self.subTest(prefix=prefix):
                transport = FakeTransport(input_reports(prefix))
                with self.assertRaisesRegex(usb_probe.ProbeError, "Invalid configuration prefix"):
                    usb_probe.read_latest_page(transport)
                self.assertEqual(
                    [call[0] for call in transport.calls], ["write"] + ["read"] * 4,
                )

    def test_wrong_profile_never_sends_latest_page(self):
        transport = FakeTransport([], profile=())
        with self.assertRaises(usb_probe.ProfileError):
            usb_probe.read_latest_page(transport)
        self.assertEqual(transport.calls, [])

    def test_changed_final_header_fails_after_one_pass(self):
        prefix = config_prefix()
        transport = FakeTransport(input_reports(prefix + bytes(288) + config_prefix(0x53)))
        with self.assertRaisesRegex(usb_probe.ProbeError, "header changed"):
            usb_probe.read_latest_page(transport)
        self.assertEqual(len(transport.calls), 55)

    def test_shared_deadline_expiring_between_requests_stops_next_write(self):
        transport = FakeTransport(input_reports(config_prefix()))
        with (
            patch.object(usb_probe, "monotonic", side_effect=[100] * 9 + [112]),
            self.assertRaises(usb_probe.ProbeTimeout),
        ):
            usb_probe.read_latest_page(transport)
        self.assertEqual([call[0] for call in transport.calls], ["write"] + ["read"] * 4)


class WorkerBoundaryTests(unittest.TestCase):
    def test_ambiguous_descriptor_paths_never_open_read_write(self):
        api = SimpleNamespace(
            candidate_paths=lambda: iter(["first", "second"]),
            profile_by_path=lambda path: self.fail("ambiguous device should not be opened"),
        )
        with self.assertRaises(usb_probe.ProfileError):
            usb_probe._collect_config(api)

    def test_preflight_bad_profile_never_opens_read_write(self):
        api = SimpleNamespace(
            candidate_paths=lambda: iter(["first"]),
            profile_by_path=lambda path: (0x1941, 0x8021, 0x0101, 0xFFA0, 1, 9, 9, 0),
        )
        with self.assertRaises(usb_probe.ProfileError):
            usb_probe._collect_config(api)

    def test_wrong_read_write_handle_profile_never_sends(self):
        profile = (0x1941, 0x8021, 0x0100, 0xFFA0, 1, 9, 9, 0)
        from contextlib import nullcontext

        transport = FakeTransport([], profile[:-1] + (1,))
        api = SimpleNamespace(
            candidate_paths=lambda: iter(["first"]),
            profile_by_path=lambda path: profile,
            open_transport=lambda path, *, latest_page, since_page: nullcontext(transport),
        )
        with self.assertRaises(usb_probe.ProfileError):
            usb_probe._collect_config(api)
        self.assertEqual(transport.calls, [])

    def test_native_scope_uses_its_own_prefix_and_caps_requests_and_reads(self):
        prefix = config_prefix()
        payload = prefix + bytes(288) + prefix
        reports = iter(input_reports(payload))
        transfers = []

        def transfer(handle, operation, buffer, deadline):
            if operation == "read":
                buffer.raw = next(reports)
            transfers.append((operation, buffer.raw))

        api = SimpleNamespace(
            kernel=SimpleNamespace(WriteFile="write", ReadFile="read"), transfer=transfer,
        )
        transport = usb_probe._HidTransport(api, 42, usb_probe._PROFILE, latest_page=True)
        with self.assertRaises(usb_probe.ProbeError):
            transport.read_report(999)
        with self.assertRaises(usb_probe.ProbeError):
            transport.write_report(b"\x00" + b"\xA0\x00\x00\x20" * 2, 999)
        transport.write_report(usb_probe._CONFIG_REQUEST, 999)
        with self.assertRaises(usb_probe.ProbeError):
            transport.write_report(usb_probe._read_request(0x80), 999)
        for _ in range(4):
            transport.read_report(999)
        transport.write_report(usb_probe._read_request(0x80), 999)
        for _ in range(4):
            transport.read_report(999)
        with self.assertRaises(usb_probe.ProbeError):
            transport.write_report(usb_probe._read_request(0x5300), 999)
        for address in [*range(0x5200, 0x5300, 32), 0]:
            transport.write_report(usb_probe._read_request(address), 999)
            for _ in range(4):
                transport.read_report(999)
        with self.assertRaises(usb_probe.ProbeError):
            transport.write_report(usb_probe._CONFIG_REQUEST, 999)
        with self.assertRaises(usb_probe.ProbeError):
            transport.read_report(999)
        self.assertEqual([operation for operation, _ in transfers], (["write"] + ["read"] * 4) * 11)

    def test_native_default_mode_never_accepts_another_request(self):
        transfers = []
        api = SimpleNamespace(
            kernel=SimpleNamespace(WriteFile="write", ReadFile="read"),
            transfer=lambda handle, op, buffer, deadline: transfers.append(op),
        )
        transport = usb_probe._HidTransport(api, 42, usb_probe._PROFILE)
        self.assertEqual(usb_probe.read_config32(transport), bytes(32))
        with self.assertRaises(usb_probe.ProbeError):
            transport.write_report(usb_probe._read_request(0x80), 999)
        self.assertEqual(transfers, ["write"] + ["read"] * 4)


class OverlappedTests(unittest.TestCase):
    def test_pending_timeout_cancels_and_drains_before_closing_event(self):
        api = usb_probe._WindowsHid.__new__(usb_probe._WindowsHid)
        calls = []

        def wait(event, millis):
            calls.append(("wait", event, millis))
            return 258

        def read(handle, buffer, length, count, overlapped):
            calls.append(("read", handle, length, count))
            return False

        def cancel(handle, overlapped):
            calls.append(("cancel", handle, overlapped._obj.hEvent))
            return True

        def drain(handle, overlapped, transferred, block):
            calls.append(("drain", handle, overlapped._obj.hEvent, block))
            return False

        api.kernel = SimpleNamespace(
            CreateEventW=lambda *args: 77,
            WaitForSingleObject=wait,
            GetOverlappedResult=drain,
            CancelIoEx=cancel,
            CloseHandle=lambda handle: calls.append(("close", handle)),
        )
        with (
            patch.object(ctypes, "get_last_error", return_value=997, create=True),
            patch.object(usb_probe, "monotonic", return_value=1.0),
            self.assertRaises(usb_probe.ProbeTimeout),
        ):
            api.transfer(42, read, ctypes.create_string_buffer(9), 2.0)

        self.assertEqual(
            calls,
            [
                ("read", 42, 9, None),
                ("wait", 77, 1000),
                ("cancel", 42, 77),
                ("drain", 42, 77, True),
                ("close", 77),
            ],
        )


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.ops = self.root / "ops"
        self.ops.mkdir()
        self.output = self.ops / "readback.bin"
        patcher = patch.object(usb_probe, "_OPS_ROOT", self.ops)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_existing_output_fails_before_launch(self):
        self.output.write_bytes(b"retain me")
        with patch.object(subprocess, "Popen") as worker:
            with self.assertRaises(FileExistsError):
                usb_probe._capture(self.output)
        worker.assert_not_called()
        self.assertEqual(self.output.read_bytes(), b"retain me")

    def test_resume_worker_publishes_only_the_range_selected_by_its_prefix(self):
        prefix = config_prefix(4)
        expected = prefix + bytes(32 + 3 * 256) + prefix
        for payload in (expected[:-256], expected + bytes(256), expected[:-32] + config_prefix(5), expected):
            def worker(command, **kwargs):
                self.assertEqual(command[command.index("--_since-page") + 1], "2")
                self.assertIn("--latest-page", command)
                Path(command[command.index("--output") + 1]).write_bytes(payload)
                return SimpleNamespace(wait=lambda timeout: 0)

            with self.subTest(size=len(payload)), patch.object(subprocess, "Popen", side_effect=worker):
                if payload == expected:
                    self.assertEqual(usb_probe._capture(self.output, latest_page=True, since_page=2), expected)
                else:
                    with self.assertRaises(usb_probe.ProbeError):
                        usb_probe._capture(self.output, latest_page=True, since_page=2)
                    self.assertFalse(self.output.exists())

    def test_refuses_unignored_location_before_launch(self):
        with patch.object(subprocess, "Popen") as worker:
            with self.assertRaises(usb_probe.ProbeError):
                usb_probe._capture(self.root / "readback.bin")
        worker.assert_not_called()

    def test_bound_worker_publishes_only_complete_capture(self):
        payload = bytes(range(32))

        def worker(command, **kwargs):
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
            self.assertIn("--confirm-read-config", command)
            self.assertNotIn("--latest-page", command)
            stage = Path(command[command.index("--output") + 1])
            self.assertEqual(stage.parent.parent, self.ops)
            stage.write_bytes(payload)
            return SimpleNamespace(wait=lambda timeout: 0)

        with patch.object(subprocess, "Popen", side_effect=worker):
            self.assertEqual(usb_probe._capture(self.output), payload)
        self.assertEqual(self.output.read_bytes(), payload)
        self.assertEqual(list(self.ops.iterdir()), [self.output])

    def test_timeout_removes_staging_and_keeps_final_absent(self):
        calls = []

        def worker(command, **kwargs):
            Path(command[command.index("--output") + 1]).write_bytes(b"partial")

            def wait(timeout):
                calls.append(("wait", timeout))
                # A misbehaving driver may delay termination after kill().
                raise subprocess.TimeoutExpired(command, timeout)

            return SimpleNamespace(wait=wait, kill=lambda: calls.append(("kill",)))

        with patch.object(subprocess, "Popen", side_effect=worker):
            with self.assertRaises(usb_probe.ProbeTimeout):
                usb_probe._capture(self.output)
        self.assertEqual(calls, [("wait", 10), ("kill",), ("wait", 0.25)])
        self.assertEqual(list(self.ops.iterdir()), [])

    def test_latest_worker_selects_mode_and_publishes_only_exact_size(self):
        for length in (32, 351, 353, 352):
            def worker(command, **kwargs):
                self.assertIn("--confirm-read-config", command)
                self.assertIn("--latest-page", command)
                Path(command[command.index("--output") + 1]).write_bytes(bytes(length))

                def wait(timeout):
                    self.assertEqual(timeout, 16)
                    return 0

                return SimpleNamespace(wait=wait)

            with self.subTest(length=length), patch.object(subprocess, "Popen", side_effect=worker):
                if length == 352:
                    self.assertEqual(usb_probe._capture(self.output, latest_page=True), bytes(length))
                    self.assertEqual(self.output.read_bytes(), bytes(length))
                else:
                    with self.assertRaises(usb_probe.ProbeError):
                        usb_probe._capture(self.output, latest_page=True)
                    self.assertEqual(list(self.ops.iterdir()), [])

    def test_latest_worker_rejects_header_drift_and_keeps_final_absent(self):
        from contextlib import nullcontext

        prefix = config_prefix()
        transport = FakeTransport(input_reports(prefix + bytes(288) + config_prefix(0x53)))
        api = SimpleNamespace(
            candidate_paths=lambda: iter(["first"]),
            profile_by_path=lambda path: transport.profile,
            open_transport=lambda path, *, latest_page, since_page: nullcontext(transport),
        )

        def worker(command, **kwargs):
            stage = Path(command[command.index("--output") + 1])
            with patch.object(usb_probe, "_WindowsHid", return_value=api):
                code = usb_probe._worker(stage, latest_page="--latest-page" in command)
            self.assertFalse(stage.exists())
            self.assertEqual(code, 5)
            return SimpleNamespace(wait=lambda timeout: code)

        with patch.object(subprocess, "Popen", side_effect=worker):
            with self.assertRaises(usb_probe.ProbeError):
                usb_probe._capture(self.output, latest_page=True)
        self.assertEqual(list(self.ops.iterdir()), [])

    def test_short_or_oversized_worker_capture_cannot_publish(self):
        for length in (31, 33):
            def worker(command, **kwargs):
                Path(command[command.index("--output") + 1]).write_bytes(bytes(length))
                return SimpleNamespace(wait=lambda timeout: 0)

            with self.subTest(length=length), patch.object(subprocess, "Popen", side_effect=worker):
                with self.assertRaises(usb_probe.ProbeError):
                    usb_probe._capture(self.output)
            self.assertEqual(list(self.ops.iterdir()), [])

    def test_worker_failure_cannot_publish_even_if_stage_is_complete(self):
        def worker(command, **kwargs):
            Path(command[command.index("--output") + 1]).write_bytes(b"\x00" * 32)
            return SimpleNamespace(wait=lambda timeout: 1)

        with patch.object(subprocess, "Popen", side_effect=worker):
            with self.assertRaises(usb_probe.ProbeError):
                usb_probe._capture(self.output)
        self.assertEqual(list(self.ops.iterdir()), [])

    def test_output_race_does_not_replace_other_file(self):
        def worker(command, **kwargs):
            Path(command[command.index("--output") + 1]).write_bytes(b"\x00" * 32)
            self.output.write_bytes(b"racing file")
            return SimpleNamespace(wait=lambda timeout: 0)

        with patch.object(subprocess, "Popen", side_effect=worker):
            with self.assertRaises(FileExistsError):
                usb_probe._capture(self.output)
        self.assertEqual(self.output.read_bytes(), b"racing file")
        self.assertEqual(list(self.ops.iterdir()), [self.output])

    def test_missing_acknowledgment_never_launches(self):
        from contextlib import redirect_stderr
        from io import StringIO

        for options in ([], ["--latest-page"]):
            with (
                self.subTest(options=options),
                patch.object(subprocess, "Popen") as worker,
                redirect_stderr(StringIO()),
                self.assertRaises(SystemExit) as error,
            ):
                usb_probe.main(["--output", os.fspath(self.output), *options])
            self.assertEqual(error.exception.code, 2)
            worker.assert_not_called()
