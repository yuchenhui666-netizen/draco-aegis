import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import reliability as dg


CLI = Path(__file__).with_name("dg.py")
OLD = b"first\r\nprevious\r\n"
NEW = b"first\r\nnext\r\n"
EXTERNAL = b"external change\n"


class StatComparisonTest(unittest.TestCase):
    def snapshots(self):
        path = SimpleNamespace(st_dev=7, st_ino=11, st_size=9, st_mtime_ns=100,
                               st_ctime_ns=90, st_mode=stat.S_IFREG | 0o600,
                               st_birthtime_ns=90)
        opened = SimpleNamespace(**vars(path))
        opened.st_ctime_ns = 130
        return path, opened

    def test_windows_mixed_views_accept_only_the_creation_change_time_mismatch(self):
        name = Path("fixture.txt")
        path, opened = self.snapshots()
        with patch.object(dg.os, "name", "nt"):
            dg._check_stats(name, path, opened, "conflict", comparison="path_to_fd")
            for field in ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_mode", "st_birthtime_ns"):
                with self.subTest(field=field):
                    changed = SimpleNamespace(**vars(opened))
                    setattr(changed, field, getattr(changed, field) + 1)
                    with self.assertRaises(dg.GuardError) as caught:
                        dg._check_stats(name, path, changed, "conflict", comparison="path_to_fd")
                    self.assertEqual(caught.exception.code, "conflict")
                    self.assertIn(field, caught.exception.details["stat_differences"])

    def test_other_comparisons_do_not_discard_ctime(self):
        name = Path("fixture.txt")
        path, opened = self.snapshots()
        for platform, comparison in (("nt", "fd_before_after"), ("nt", "path_before_after"),
                                     ("posix", "path_to_fd")):
            with self.subTest(platform=platform, comparison=comparison):
                with patch.object(dg.os, "name", platform), self.assertRaises(dg.GuardError) as caught:
                    dg._check_stats(name, path, opened, "conflict", comparison=comparison)
                self.assertEqual(caught.exception.details["stat_differences"],
                                 {"st_ctime_ns": {"before": 90, "after": 130}})

    def test_windows_mixed_views_require_creation_time_evidence(self):
        name = Path("fixture.txt")
        path, opened = self.snapshots()
        with patch.object(dg.os, "name", "nt"):
            path.st_ctime_ns = 110
            with self.assertRaises(dg.GuardError) as caught:
                dg._check_stats(name, path, opened, "conflict", comparison="path_to_fd")
            self.assertEqual(set(caught.exception.details["stat_differences"]), {"st_ctime_ns"})
            del path.st_birthtime_ns, opened.st_birthtime_ns
            with self.assertRaises(dg.GuardError) as caught:
                dg._check_stats(name, path, opened, "conflict", comparison="path_to_fd")
            self.assertIn("st_ctime_ns", caught.exception.details["stat_differences"])


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dg-tests-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "workspace"
        self.root.mkdir()
        (self.root / "config").mkdir()
        self.name = "config/CORE.txt"
        self.target = self.root / self.name
        self.target.write_bytes(OLD)
        self.other = self.root / "artifact.txt"
        self.other.write_bytes(OLD)
        self.guard = dg.Reliability(self.root)
        self.initial = self.guard.initialize([self.name, self.other.name])
        self.old_sha, self.new_sha = dg.sha256(OLD), dg.sha256(NEW)

    def assert_error(self, code, action, *args):
        with self.assertRaises(dg.GuardError) as caught:
            action(*args)
        self.assertEqual(caught.exception.code, code)
        return caught.exception.details

    def record_path(self, operation):
        return self.guard.records / (operation["id"] + ".json")

    def run_tool(self, *args, payload=None):
        command = [sys.executable, "-B", str(CLI), "--root", str(self.root), *args]
        result = subprocess.run(command, input=payload, capture_output=True, timeout=15)
        self.assertEqual(result.stderr, b"", result.stderr)
        return result.returncode, json.loads(result.stdout)

    def test_check_exact_original_bytes(self):
        self.assertEqual(self.guard.check("config\\CORE.txt", self.old_sha), {
            "path": self.name, "size": len(OLD), "sha256": self.old_sha,
        })
        self.assert_error("conflict", self.guard.check, self.name, dg.sha256(OLD.replace(b"\r\n", b"\n")))

    def test_init_does_not_modify_existing_config(self):
        cfg = self.guard.store / "config.json"
        snapshot = cfg.read_bytes()
        self.assert_error("already_initialized", self.guard.initialize, [self.other.name])
        self.assertEqual(cfg.read_bytes(), snapshot)

    def test_invalid_init_does_not_create_state(self):
        fresh = self.base / "fresh"
        fresh.mkdir()
        with self.assertRaises(FileNotFoundError):
            dg.Reliability(fresh).initialize(["missing.txt"])
        self.assertFalse((fresh / dg.STORE_NAME).exists())

    def test_archive_deduplicates_bytes_but_keeps_file_records(self):
        first = self.guard.archive(self.name, self.old_sha)
        second = self.guard.archive(self.other.name, self.old_sha)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(list(self.guard.blobs.iterdir()), [self.guard.blobs / self.old_sha])
        verified = self.guard.verify_archive()
        self.assertEqual((verified["records"], verified["blobs"]), (2, 1))
        self.assertEqual(self.guard.history(self.name), [first])

    def test_preview_is_read_only_and_renders_diff(self):
        result = self.guard.preview(self.name, self.old_sha, NEW)
        self.assertTrue(result["changed"])
        self.assertIn("-previous\r\n", result["diff"])
        self.assertIn("+next\r\n", result["diff"])
        self.assertEqual(self.guard.history(), [])
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_preview_handles_binary_and_noop(self):
        self.assertEqual(self.guard.preview(self.name, self.old_sha, b"\xff")["diff_reason"], "non_utf8")
        self.assertEqual(self.guard.preview(self.name, self.old_sha, OLD)["diff"], [])
        self.assertEqual(self.guard.write(self.name, self.old_sha, OLD)["status"], "unchanged")
        self.assertEqual(self.guard.history(), [])
        self.assertEqual(list(self.guard.blobs.iterdir()), [])

    def test_cli_rejects_candidate_changed_since_preview(self):
        candidate = self.root / "candidate.txt"
        candidate.write_bytes(NEW)
        code, preview = self.run_tool("preview", self.name, "--expect", self.old_sha, "--from", str(candidate))
        self.assertEqual(code, 0)
        candidate.write_bytes(EXTERNAL)
        code, reply = self.run_tool("write", self.name, "--expect", self.old_sha, "--from", str(candidate),
                                    "--expect-new", preview["result"]["after"]["sha256"])
        self.assertEqual((code, reply["error"]["code"]), (3, "conflict"))
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(self.guard.history(), [])

    def test_write_then_restore_and_reverse_restore(self):
        write = self.guard.write(self.name, self.old_sha, NEW)
        self.assertEqual(write["status"], "applied")
        self.assertEqual(self.target.read_bytes(), NEW)
        self.assertEqual(self.guard.inspect(write["id"])["observed"], "matches_after")
        self.assertEqual((self.guard.blobs / self.old_sha).read_bytes(), OLD)
        preview = self.guard.restore(self.name, write["id"], self.new_sha, preview=True)
        self.assertIn("+previous\r\n", preview["diff"])
        self.assertEqual(self.target.read_bytes(), NEW)
        restore = self.guard.restore(self.name, write["id"], self.new_sha)
        self.assertEqual(restore["restored_from"], write["id"])
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(self.guard.inspect(write["id"])["observed"], "matches_before")
        self.guard.restore(self.name, restore["id"], self.old_sha)
        self.assertEqual(self.target.read_bytes(), NEW)
        self.assertTrue(self.guard.verify_archive(restore["id"])["verified"])
        self.assertTrue(self.guard.verify_archive()["verified"])

    def test_stale_sha_refuses_write_and_restore(self):
        archived = self.guard.archive(self.name, self.old_sha)
        self.target.write_bytes(EXTERNAL)
        self.assert_error("conflict", self.guard.write, self.name, self.old_sha, NEW)
        self.assert_error("conflict", self.guard.restore, self.name, archived["id"], self.old_sha)
        self.assertEqual(self.guard.history(), [archived])
        self.assertEqual(self.target.read_bytes(), EXTERNAL)

    def test_external_write_after_prepare_rejects_and_keeps_external_bytes(self):
        original_save = self.guard._save_record

        def change_after_prepare(record):
            original_save(record)
            if record["status"] == "prepared":
                self.target.write_bytes(EXTERNAL)

        with patch.object(self.guard, "_save_record", side_effect=change_after_prepare):
            details = self.assert_error("conflict", self.guard.write, self.name, self.old_sha, NEW)
        self.assertEqual(self.target.read_bytes(), EXTERNAL)
        self.assertEqual(self.guard.history()[0]["status"], "rejected")
        self.assertEqual(self.guard.inspect(details["operation_id"])["observed"], "matches_neither")

    def test_external_identical_replacement_during_operation_is_rejected(self):
        original_save = self.guard._save_record

        def replace_after_prepare(record):
            original_save(record)
            if record["status"] == "prepared":
                replacement = self.root / "external.tmp"
                replacement.write_bytes(OLD)
                os.replace(replacement, self.target)

        with patch.object(self.guard, "_save_record", side_effect=replace_after_prepare):
            self.assert_error("conflict", self.guard.write, self.name, self.old_sha, NEW)
        self.assertEqual(self.guard.history()[0]["status"], "rejected")
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_read_rejects_descriptor_ctime_change_during_read(self):
        fstat = os.fstat
        calls = 0

        def change_second_snapshot(fd):
            nonlocal calls
            calls += 1
            info = fstat(fd)
            if calls == 2:
                info = SimpleNamespace(**{name: getattr(info, name)
                                          for name in dir(info) if name.startswith("st_")})
                info.st_ctime_ns += 100
            return info

        with patch.object(dg.os, "fstat", side_effect=change_second_snapshot):
            details = self.assert_error("conflict", dg.read_regular, self.target)
        self.assertEqual(details["stat_comparison"], "fd_before_after")
        self.assertEqual(set(details["stat_differences"]), {"st_ctime_ns"})
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_read_rejects_same_content_file_swapped_between_path_and_open(self):
        replacement = self.root / "external.tmp"
        replacement.write_bytes(OLD)
        original = self.target.lstat()
        os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
        open_file = os.open

        def replace_before_open(path, flags):
            os.replace(replacement, path)
            return open_file(path, flags)

        with patch.object(dg.os, "open", side_effect=replace_before_open):
            details = self.assert_error("conflict", dg.read_regular, self.target)
        self.assertEqual(details["stat_comparison"], "path_to_fd")
        self.assertIn("st_ino", details["stat_differences"])
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_restore_rejects_same_size_external_edit_with_original_mtime(self):
        write = self.guard.write(self.name, self.old_sha, NEW)
        original_save = self.guard._save_record
        external = NEW.upper()

        def edit_after_prepare(record):
            original_save(record)
            if record["status"] == "prepared":
                original = self.target.lstat()
                self.target.write_bytes(external)
                os.utime(self.target, ns=(original.st_atime_ns, original.st_mtime_ns))
                self.assertEqual(self.target.lstat().st_mtime_ns, original.st_mtime_ns)

        with patch.object(self.guard, "_save_record", side_effect=edit_after_prepare):
            details = self.assert_error("conflict", self.guard.restore, self.name, write["id"], self.new_sha)
        self.assertEqual(self.target.read_bytes(), external)
        inspection = self.guard.inspect(details["operation_id"])
        self.assertEqual(inspection["observed"], "matches_neither")
        self.assertTrue(self.guard.verify_archive()["verified"])

    def test_archiving_failure_leaves_target_untouched(self):
        with patch.object(self.guard, "_put_blob", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.guard.write(self.name, self.old_sha, NEW)
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(self.guard.history(), [])

    def test_initial_audit_failure_does_not_write_target(self):
        with patch.object(self.guard, "_save_record", side_effect=OSError("record failed")):
            details = self.assert_error("audit_pending", self.guard.write, self.name, self.old_sha, NEW)
        self.assertEqual(details["observed_state"], "not_attempted")
        self.assertEqual(self.guard.verify_archive()["unreferenced_blobs"], [self.old_sha])
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_failure_after_replace_keeps_file_and_unresolved_record(self):
        real_replace = os.replace

        def replace_then_fail(source, target):
            real_replace(source, target)
            if target == self.target:
                raise OSError("reply lost")

        with patch.object(dg.os, "replace", side_effect=replace_then_fail):
            details = self.assert_error("outcome_unknown", self.guard.write, self.name, self.old_sha, NEW)
        check = self.guard.inspect(details["operation_id"])
        self.assertEqual(check["record"]["status"], "unknown")
        self.assertEqual(check["observed"], "matches_after")
        self.assertEqual(self.guard.verify_archive()["unresolved_operations"], [details["operation_id"]])

    def test_post_replace_external_content_is_not_rolled_back(self):
        real_replace = os.replace

        def replace_then_modify(source, target):
            real_replace(source, target)
            if target == self.target:
                self.target.write_bytes(EXTERNAL)

        with patch.object(dg.os, "replace", side_effect=replace_then_modify):
            details = self.assert_error("outcome_unknown", self.guard.write, self.name, self.old_sha, NEW)
        self.assertEqual(self.target.read_bytes(), EXTERNAL)
        self.assertEqual(self.guard.inspect(details["operation_id"])["observed"], "matches_neither")

    def test_final_audit_failure_preserves_prepared_state(self):
        original_save = self.guard._save_record

        def save(record):
            if record["status"] == "applied":
                raise OSError("final audit failed")
            original_save(record)

        with patch.object(self.guard, "_save_record", side_effect=save):
            details = self.assert_error("audit_pending", self.guard.write, self.name, self.old_sha, NEW)
        state = self.guard.inspect(details["operation_id"])
        self.assertEqual(state["record"]["status"], "prepared")
        self.assertEqual(state["observed"], "matches_after")
        self.assertEqual(self.target.read_bytes(), NEW)
        self.guard.restore(self.name, details["operation_id"], self.new_sha)
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_interruption_before_replace_leaves_prepared_record(self):
        real_replace = os.replace

        def interrupted_replace(source, target):
            if target == self.target:
                raise KeyboardInterrupt
            real_replace(source, target)

        with patch.object(dg.os, "replace", side_effect=interrupted_replace):
            with self.assertRaises(KeyboardInterrupt):
                self.guard.write(self.name, self.old_sha, NEW)
        operation = self.guard.history()[0]
        self.assertEqual(operation["status"], "prepared")
        self.assertEqual(self.guard.inspect(operation["id"])["observed"], "matches_before")

    def test_corrupt_blob_blocks_restore_and_reuse(self):
        record = self.guard.archive(self.name, self.old_sha)
        (self.guard.blobs / self.old_sha).write_bytes(b"x" * len(OLD))
        self.assert_error("integrity_error", self.guard.verify_archive)
        self.assert_error("integrity_error", self.guard.verify_archive, record["id"])
        self.assert_error("integrity_error", self.guard.restore, self.name, record["id"], self.old_sha)
        self.assert_error("integrity_error", self.guard.write, self.name, self.old_sha, NEW)
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_metadata_tampering_or_deletion_is_detected(self):
        record = self.guard.archive(self.name, self.old_sha)
        path = self.record_path(record)
        path.write_bytes(path.read_bytes().replace(b'"archived"', b'"rejected"'))
        self.assert_error("integrity_error", self.guard.verify_archive)
        path.unlink()
        self.assert_error("integrity_error", self.guard.verify_archive, record["id"])

    def test_config_corruption_blocks_operations(self):
        (self.guard.store / "config.json").write_bytes(b"{}")
        self.assert_error("integrity_error", self.guard.check, self.name)
        self.assert_error("integrity_error", self.guard.verify_archive)

    def test_archive_cannot_be_restored_into_another_tracked_file(self):
        record = self.guard.archive(self.name, self.old_sha)
        self.assert_error("wrong_target", self.guard.restore, self.other.name, record["id"], self.old_sha)
        self.assertEqual(self.other.read_bytes(), OLD)

    def test_missing_target_is_not_recreated_on_restore(self):
        record = self.guard.archive(self.name, self.old_sha)
        self.target.unlink()
        with self.assertRaises(FileNotFoundError):
            self.guard.restore(self.name, record["id"], self.old_sha)
        self.assertEqual(self.guard.inspect(record["id"])["observed"], "missing")
        self.assertFalse(self.target.exists())

    def test_untracked_and_unsafe_paths(self):
        untracked = self.root / "untracked.txt"
        untracked.write_bytes(OLD)
        self.assert_error("untracked", self.guard.write, "untracked.txt", self.old_sha, NEW)
        for name in ("../outside", "config/../artifact.txt", "/tmp/a", "C:\\a",
                     r"\\host\share\a", "config/CORE.txt:stream", "config/CORE.txt.",
                     "config//CORE.txt", "config/NUL.txt", "config/LPT¹.log", dg.STORE_NAME + "/config.json"):
            with self.subTest(name=name):
                self.assert_error("unsafe_path", self.guard.check, name)
        self.assertEqual(untracked.read_bytes(), OLD)

    def test_hard_link_is_rejected(self):
        outside = self.base / "outside.txt"
        try:
            os.link(self.target, outside)
        except OSError as exc:
            self.skipTest(f"Hard links unavailable: {exc}")
        self.assert_error("unsafe_path", self.guard.write, self.name, self.old_sha, NEW)
        self.assertEqual(outside.read_bytes(), OLD)

    def test_directory_link_is_rejected(self):
        outside = self.base / "outside-config"
        outside.mkdir()
        (outside / "CORE.txt").write_bytes(EXTERNAL)
        self.target.unlink()
        self.target.parent.rmdir()
        if os.name == "nt":
            cmd = ["cmd.exe", "/d", "/c", "mklink", "/J", str(self.target.parent), str(outside)]
            result = subprocess.run(cmd, capture_output=True, timeout=15)
            if result.returncode:
                self.skipTest("Windows directory junction unavailable.")
        else:
            self.target.parent.symlink_to(outside, target_is_directory=True)
        self.assert_error("unsafe_path", self.guard.check, self.name)
        self.assertEqual((outside / "CORE.txt").read_bytes(), EXTERNAL)

    def test_read_only_file_is_preserved(self):
        self.target.chmod(stat.S_IREAD)
        try:
            self.assert_error("unsafe_target_mode", self.guard.write, self.name, self.old_sha, NEW)
            self.assertEqual(self.target.read_bytes(), OLD)
        finally:
            self.target.chmod(stat.S_IREAD | stat.S_IWRITE)

    def test_named_data_stream_is_never_removed_by_a_mutating_command(self):
        if os.name != "nt":
            self.skipTest("Windows named stream check.")
        record = self.guard.archive(self.name, self.old_sha)
        self.target.write_bytes(NEW)
        stream = Path(str(self.target) + ":fixture")
        try:
            stream.write_bytes(b"retain this stream")
        except OSError as exc:
            self.skipTest(f"Named streams are unavailable: {exc}")
        self.assert_error("unsupported_metadata", self.guard.archive, self.name, self.new_sha)
        self.assert_error("unsupported_metadata", self.guard.write, self.name, self.new_sha, OLD)
        self.assert_error("unsupported_metadata", self.guard.restore, self.name, record["id"], self.new_sha)
        self.assertEqual(self.target.read_bytes(), NEW)
        self.assertEqual(stream.read_bytes(), b"retain this stream")
        self.assertEqual(self.guard.history(), [record])

    def test_named_stream_added_during_prepare_prevents_replace(self):
        if os.name != "nt":
            self.skipTest("Windows named stream check.")
        stream = Path(str(self.target) + ":fixture")
        try:
            stream.write_bytes(b"")
            stream.unlink()
        except OSError as exc:
            self.skipTest(f"Named streams are unavailable: {exc}")
        save = self.guard._save_record

        def attach_stream(record):
            save(record)
            if record["status"] == "prepared":
                stream.write_bytes(b"added by another program")

        with patch.object(self.guard, "_save_record", side_effect=attach_stream):
            self.assert_error("conflict", self.guard.write, self.name, self.old_sha, NEW)
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(stream.read_bytes(), b"added by another program")
        self.assertEqual(self.guard.history()[0]["status"], "rejected")

    def test_encrypted_target_is_rejected_without_creating_plaintext_archive(self):
        if os.name != "nt":
            self.skipTest("Windows EFS metadata check.")
        from types import SimpleNamespace

        info = self.target.lstat()
        simulated = SimpleNamespace(st_mode=info.st_mode, st_nlink=info.st_nlink,
                                    st_file_attributes=stat.FILE_ATTRIBUTE_ENCRYPTED)
        with patch.object(Path, "lstat", return_value=simulated):
            self.assert_error("unsupported_metadata", dg._check_archive_metadata, self.target)
        self.assertEqual(self.guard.history(), [])
        self.assertEqual(list(self.guard.blobs.iterdir()), [])

    def test_maximum_payload_is_bounded_before_creating_state(self):
        with patch.object(dg, "MAX_FILE_BYTES", 4):
            self.assert_error("too_large", self.guard.write, self.name, self.old_sha, NEW)
            self.assert_error("too_large", self.guard.preview, self.name, self.old_sha, NEW)
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(self.guard.history(), [])

    def test_tool_process_returns_busy_under_workspace_lock(self):
        with self.guard._lock():
            code, reply = self.run_tool("write", self.name, "--expect", self.old_sha, "--from", "-", payload=NEW)
        self.assertEqual(code, 3)
        self.assertEqual(reply["error"]["code"], "busy")
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(self.run_tool("check", self.name)[0], 0)

    def test_two_tool_processes_cannot_both_write_the_same_expected_version(self):
        payloads = [NEW, EXTERNAL]
        commands = []
        for index, payload in enumerate(payloads):
            candidate = self.base / f"candidate-{index}"
            candidate.write_bytes(payload)
            commands.append([sys.executable, "-B", str(CLI), "--root", str(self.root), "write",
                             self.name, "--expect", self.old_sha, "--from", str(candidate)])
        with subprocess.Popen(commands[0], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first:
            with subprocess.Popen(commands[1], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as second:
                outcomes = [process.communicate(timeout=15) for process in (first, second)]
                self.assertEqual(sorted([first.returncode, second.returncode]), [0, 3])
        for _, errors in outcomes:
            self.assertEqual(errors, b"")
        entries = self.guard.history()
        self.assertEqual(len(entries), 1)
        self.assertIn(self.target.read_bytes(), payloads)
        self.assertEqual(entries[0]["after"]["sha256"], dg.sha256(self.target.read_bytes()))

    def test_cli_tool_adapter_checks_payload_exit_and_restore(self):
        code, observed = self.run_tool("check", self.name)
        self.assertEqual(code, 0)
        expected = observed["result"]["sha256"]
        code, response = self.run_tool("write", self.name, "--expect", expected, "--from", "-", payload=NEW)
        self.assertEqual(code, 0)
        receipt = response["result"]
        code, denied = self.run_tool("write", self.name, "--expect", expected, "--from", "-", payload=b"oops")
        self.assertEqual((code, denied["error"]["code"]), (3, "conflict"))
        self.assertEqual(self.target.read_bytes(), NEW)
        code, receipt = self.run_tool("restore", self.name, "--id", receipt["id"], "--expect", self.new_sha)
        self.assertEqual((code, receipt["result"]["status"]), (0, "applied"))
        self.assertEqual(self.target.read_bytes(), OLD)


if __name__ == "__main__":
    unittest.main()
