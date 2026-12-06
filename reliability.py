"""DracoAegis. Standalone, standard-library-only file reliability tools."""

from __future__ import annotations

import difflib
import errno
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.2.0-alpha"
STORE_NAME = ".dragonguard-reliability"
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_METADATA_BYTES = 64 * 1024
STAGE_PREFIX = ".dg-stage-"
SHA256 = re.compile(r"[0-9a-f]{64}")
OPERATION_ID = re.compile(r"[0-9a-f]{32}")
INVALID_NAME = re.compile(r'[\x00-\x1f<>:"|?*]')
DEVICE_NAME = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", re.I)


class GuardError(Exception):
    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code = code
        self.details = details


def sha256(contents: bytes) -> str:
    return hashlib.sha256(contents).hexdigest()


def relative_path(value: str) -> str:
    if not isinstance(value, str):
        raise GuardError("unsafe_path", "The target must be a relative path string.")
    parts = value.replace("\\", "/").split("/")
    for part in parts:
        stem = part.split(".", 1)[0].rstrip(" ")
        if (not part or part in (".", "..") or part.endswith((" ", "."))
                or INVALID_NAME.search(part) or DEVICE_NAME.fullmatch(stem)
                or part.casefold() == STORE_NAME or part.casefold().startswith(STAGE_PREFIX)):
            raise GuardError("unsafe_path", "Path contains a disallowed component.", path=value)
    return "/".join(parts)


def _checked_name(value: str, pattern: re.Pattern, label: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise GuardError("invalid_argument", f"Invalid {label}.")
    return value


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _directory(path: Path) -> tuple[int, int]:
    info = path.lstat()
    if _is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise GuardError("unsafe_path", "Expected a directory without a link or reparse point.", path=str(path))
    return info.st_dev, info.st_ino


def _regular(path: Path, info: os.stat_result) -> None:
    if _is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise GuardError("unsafe_path", "Expected a regular file with exactly one link.", path=str(path))


def _check_archive_metadata(path: Path) -> None:
    """Reject Windows metadata whose loss or plaintext export would affect the user."""
    if os.name != "nt":
        return

    import ctypes
    from ctypes import wintypes

    info = path.lstat()
    _regular(path, info)
    if info.st_file_attributes & stat.FILE_ATTRIBUTE_ENCRYPTED:
        raise GuardError("unsupported_metadata", "EFS-encrypted files cannot be archived as plaintext.")

    class StreamData(ctypes.Structure):
        _fields_ = [("size", ctypes.c_longlong), ("name", wintypes.WCHAR * (260 + 36))]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    first = kernel.FindFirstStreamW
    first.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(StreamData), wintypes.DWORD]
    first.restype = wintypes.HANDLE
    following = kernel.FindNextStreamW
    following.argtypes = [wintypes.HANDLE, ctypes.POINTER(StreamData)]
    following.restype = wintypes.BOOL
    close = kernel.FindClose
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    stream = StreamData()
    handle = first(str(path), 0, ctypes.byref(stream), 0)
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.get_last_error()
        if error == 87:  # The filesystem does not support data streams.
            return
        raise ctypes.WinError(error)
    try:
        if stream.name != "::$DATA" or following(handle, ctypes.byref(stream)):
            raise GuardError("unsupported_metadata", "Named Windows data streams are present.")
        error = ctypes.get_last_error()
        if error != 38:  # End of stream enumeration.
            raise ctypes.WinError(error)
    finally:
        close(handle)


_STAT_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns",
                "st_mode", "st_birthtime_ns")


def _signature(info: os.stat_result) -> tuple:
    return tuple(getattr(info, name, None) for name in _STAT_FIELDS)


def _check_stats(path: Path, before: os.stat_result, after: os.stat_result,
                 message: str, *, comparison: str) -> None:
    differences = {name: {"before": left, "after": right}
                   for name, left, right in zip(_STAT_FIELDS, _signature(before), _signature(after))
                   if left != right}
    if os.name == "nt" and comparison == "path_to_fd":
        # CPython's Windows path view can report creation time in st_ctime_ns
        # while the descriptor view reports NTFS change time. Match creation
        # time separately and keep full ctime checks within each view.
        birth = getattr(before, "st_birthtime_ns", None)
        if (birth is not None and before.st_ctime_ns == birth
                and getattr(after, "st_birthtime_ns", None) == birth):
            differences.pop("st_ctime_ns", None)
    if differences:
        raise GuardError("conflict", message, path=str(path), stat_comparison=comparison,
                         stat_differences=differences)


@dataclass(frozen=True)
class FileState:
    contents: bytes
    digest: str
    signature: tuple
    mode: int

    def metadata(self) -> dict:
        return {"sha256": self.digest, "size": len(self.contents)}


def read_regular(path: Path, limit: int = MAX_FILE_BYTES) -> FileState:
    path_info = path.lstat()
    _regular(path, path_info)
    if path_info.st_size > limit:
        raise GuardError("too_large", "File exceeds the configured byte limit.", path=str(path), limit=limit)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        _regular(path, opened)
        _check_stats(path, path_info, opened, "The file changed while being opened.",
                     comparison="path_to_fd")
        contents = stream.read(limit + 1)
        finished = os.fstat(stream.fileno())
    final = path.lstat()
    _regular(path, final)
    if len(contents) > limit:
        raise GuardError("too_large", "File exceeds the configured byte limit.", path=str(path), limit=limit)
    _regular(path, finished)
    message = "The file changed while being read."
    _check_stats(path, opened, finished, message, comparison="fd_before_after")
    _check_stats(path, path_info, final, message, comparison="path_before_after")
    if len(contents) != path_info.st_size:
        raise GuardError("conflict", message, path=str(path),
                         expected_size=path_info.st_size, bytes_read=len(contents))
    # Compare successive observations using the descriptor view as well.
    return FileState(contents, sha256(contents), _signature(finished), final.st_mode)


def _sync_directory(path: Path) -> None:
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


@contextmanager
def _staged(parent: Path, contents: bytes, mode: int | None = None):
    fd, name = tempfile.mkstemp(prefix=STAGE_PREFIX, dir=parent)
    path = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(contents)
            if mode is not None and os.name != "nt":
                os.fchmod(stream.fileno(), stat.S_IMODE(mode))
            stream.flush()
            os.fsync(stream.fileno())
        yield path
    finally:
        failed = sys.exc_info()[0] is not None
        try:
            path.unlink(missing_ok=True)
        except OSError:
            if not failed:
                raise


def _atomic(path: Path, contents: bytes) -> None:
    with _staged(path.parent, contents) as stage:
        os.replace(stage, path)
        _sync_directory(path.parent)


def _canonical_json(value) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")


def _envelope(value: dict) -> bytes:
    return _canonical_json({"payload": value, "sha256": sha256(_canonical_json(value))}) + b"\n"


def _read_envelope(path: Path) -> dict:
    raw = read_regular(path, MAX_METADATA_BYTES).contents
    try:
        wrapper = json.loads(raw)
        payload = wrapper["payload"]
        if not isinstance(payload, dict) or _envelope(payload) != raw:
            raise ValueError("noncanonical metadata or mismatched checksum")
        return payload
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise GuardError("integrity_error", "Metadata failed canonical format or SHA-256 verification.",
                         path=str(path)) from exc


def _expected(state: FileState, digest: str) -> None:
    expected = _checked_name(digest, SHA256, "expected SHA-256")
    actual = state.digest
    if actual != expected:
        raise GuardError("conflict", "Expected SHA-256 does not match current contents.",
                         expected=expected, actual=actual)


def _check_payload(contents: bytes) -> None:
    if not isinstance(contents, bytes):
        raise GuardError("invalid_argument", "Replacement contents must be bytes.")
    if len(contents) > MAX_FILE_BYTES:
        raise GuardError("too_large", "Replacement exceeds the byte limit.", limit=MAX_FILE_BYTES)


class Reliability:
    """Open a trusted workspace and operate on its explicitly configured targets."""

    def __init__(self, root: str | Path):
        raw = Path(root).absolute()
        self.root = raw.resolve(strict=True)
        if raw != self.root:
            raise GuardError("unsafe_path", "Use the resolved, absolute workspace directory.", path=str(raw))
        self.root_identity = _directory(self.root)
        self.store = self.root / STORE_NAME
        self.blobs = self.store / "blobs"
        self.records = self.store / "records"

    def initialize(self, files: list[str]) -> dict:
        allowed = [relative_path(name) for name in files]
        if not allowed or len(set(map(os.path.normcase, allowed))) != len(allowed):
            raise GuardError("invalid_argument", "Supply at least one distinct tracked path.")
        data = _envelope({"format": 1, "paths": sorted(allowed)})
        if len(data) > MAX_METADATA_BYTES:
            raise GuardError("too_large", "Tracked paths exceed the metadata byte limit.")
        for name in allowed:
            # Read each existing file before creating any state.
            self._observe(self.root / name)
        try:
            self.store.mkdir(mode=0o700)
        except FileExistsError as exc:
            raise GuardError("already_initialized", "State already exists. Inspect it before reusing it.") from exc
        self.blobs.mkdir(mode=0o700)
        self.records.mkdir(mode=0o700)
        with (self.store / "lock").open("xb"):
            pass
        _atomic(self.store / "config.json", data)
        _sync_directory(self.root)
        return {"tracked": sorted(allowed), "state": STORE_NAME}

    def _parents(self, path: Path) -> tuple:
        relative = path.relative_to(self.root)
        current = self.root
        identities = [_directory(current)]
        if identities[0] != self.root_identity:
            raise GuardError("conflict", "The workspace directory was replaced.")
        for part in relative.parts[:-1]:
            current = current / part
            identity = _directory(current)
            if identity[0] != self.root_identity[0]:
                raise GuardError("unsafe_path", "Mounted child filesystems are outside this tool's scope.",
                                 path=str(current))
            identities.append(identity)
        return tuple(identities)

    def _observe(self, path: Path) -> tuple[FileState, tuple]:
        parents = self._parents(path)
        state = read_regular(path)
        if path.resolve(strict=True) != path:
            raise GuardError("unsafe_path", "The path uses an alias or an unexpected link.", path=str(path))
        if state.signature[0] != self.root_identity[0] or self._parents(path) != parents:
            raise GuardError("conflict", "The file or its parent directory was replaced.", path=str(path))
        return state, parents

    @contextmanager
    def _lock(self):
        path = self.store / "lock"
        try:
            parents = self._parents(path)
            info = path.lstat()
        except FileNotFoundError as exc:
            raise GuardError("not_initialized", "Initialize the workspace before using the tool.") from exc
        _regular(path, info)
        with path.open("r+b") as stream:
            opened = os.fstat(stream.fileno())
            _regular(path, opened)
            message = "The workspace lock was replaced."
            _check_stats(path, info, opened, message, comparison="path_to_fd")
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise GuardError("busy", "Another DracoAegis operation holds the workspace lock.") from exc
                raise
            # Closing the file releases the OS lock even when the body fails.
            if self._parents(path) != parents:
                raise GuardError("conflict", message, path=str(path))
            finished = os.fstat(stream.fileno())
            final = path.lstat()
            _regular(path, finished)
            _regular(path, final)
            _check_stats(path, opened, finished, message, comparison="fd_before_after")
            _check_stats(path, info, final, message, comparison="path_before_after")
            yield

    def _config(self) -> dict[str, str]:
        config = self.store / "config.json"
        self._parents(config)
        try:
            value = _read_envelope(config)
        except FileNotFoundError as exc:
            raise GuardError("integrity_error", "Workspace configuration is missing.") from exc
        if value.get("format") != 1 or not isinstance(value.get("paths"), list):
            raise GuardError("integrity_error", "Invalid workspace configuration.")
        try:
            entries = {os.path.normcase(item): item for item in map(relative_path, value["paths"])}
        except GuardError as exc:
            raise GuardError("integrity_error", "Invalid tracked paths in workspace configuration.") from exc
        if not entries or len(entries) != len(value["paths"]):
            raise GuardError("integrity_error", "Duplicate or empty tracked path configuration.")
        return entries

    def _target(self, name: str) -> tuple[str, Path]:
        name = relative_path(name)
        entries = self._config()
        key = os.path.normcase(name)
        if key not in entries:
            raise GuardError("untracked", "The target is outside the configured allowlist.", path=name)
        selected = entries[key]
        return selected, self.root / selected

    def check(self, name: str, expected: str | None = None) -> dict:
        with self._lock():
            name, path = self._target(name)
            state, _ = self._observe(path)
            if expected is not None:
                _expected(state, expected)
            return {"path": name, **state.metadata()}

    def preview(self, name: str, expected: str, contents: bytes) -> dict:
        _check_payload(contents)
        with self._lock():
            name, path = self._target(name)
            before, _ = self._observe(path)
            _expected(before, expected)
            return _preview(name, before, contents)

    def archive(self, name: str, expected: str) -> dict:
        with self._lock():
            name, path = self._target(name)
            before, _ = self._observe(path)
            _expected(before, expected)
            _check_archive_metadata(path)
            self._put_blob(before)
            record = self._new_record(name, before, "archive", "archived")
            self._persist_initial(record)
            return record

    def write(self, name: str, expected: str, contents: bytes, *, expected_new: str | None = None) -> dict:
        _check_payload(contents)
        if expected_new is not None:
            proposed = _checked_name(expected_new, SHA256, "proposed SHA-256")
            actual = sha256(contents)
            if actual != proposed:
                raise GuardError("conflict", "Replacement bytes do not match the reviewed SHA-256.",
                                 expected=proposed, actual=actual)
        with self._lock():
            name, path = self._target(name)
            return self._replace(name, path, expected, contents, "write")

    def restore(self, name: str, source_id: str, expected: str, *, preview: bool = False) -> dict:
        with self._lock():
            name, path = self._target(name)
            record = self._load_record(source_id)
            if record["path"] != name:
                raise GuardError("wrong_target", "The archive record belongs to a different tracked file.",
                                 operation_id=source_id)
            contents = self._get_blob(record["before"]).contents
            if preview:
                before, _ = self._observe(path)
                _expected(before, expected)
                return _preview(name, before, contents)
            return self._replace(name, path, expected, contents, "restore", source_id)

    def _replace(self, name: str, path: Path, expected: str, contents: bytes,
                 action: str, source_id: str | None = None) -> dict:
        before, parents = self._observe(path)
        _expected(before, expected)
        after = {"sha256": sha256(contents), "size": len(contents)}
        if before.contents == contents:
            return {"status": "unchanged", "path": name, "before": before.metadata(), "after": after}
        if (not before.mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
                or before.mode & (stat.S_ISUID | stat.S_ISGID | stat.S_ISVTX)):
            raise GuardError("unsafe_target_mode", "The target has no write bits or has special mode bits.")
        _check_archive_metadata(path)
        self._put_blob(before)
        record = self._new_record(name, before, action, "prepared", after=after, restored_from=source_id)
        with _staged(path.parent, contents, before.mode) as stage:
            staged, stage_parents = self._observe(stage)
            if staged.metadata() != after or stage_parents != parents:
                raise GuardError("integrity_error", "Replacement staging failed verification.")
            self._persist_initial(record)
            try:
                _check_archive_metadata(path)
                current, current_parents = self._observe(path)
                if (current_parents != parents or current.signature != before.signature
                        or current.contents != before.contents):
                    raise GuardError("conflict", "Target changed before replacement. Read it again.",
                                     expected=expected, actual=current.digest)
            except (GuardError, OSError) as exc:
                self._finish(record, "rejected", str(exc))
                details = exc.details if isinstance(exc, GuardError) else {}
                raise GuardError("conflict", "Target could not be revalidated. No replacement was attempted.",
                                 **details, operation_id=record["id"]) from exc
            try:
                os.replace(stage, path)
                _sync_directory(path.parent)
                result, result_parents = self._observe(path)
                if result.metadata() != after or result_parents != parents:
                    raise GuardError("conflict", "Post-replacement verification did not match the staged content.")
            except (GuardError, OSError) as exc:
                self._finish(record, "unknown", str(exc))
                raise GuardError("outcome_unknown", "Inspect the operation before retrying.",
                                 operation_id=record["id"]) from exc
            return self._finish(record, "applied")

    def _new_record(self, name: str, before: FileState, action: str, status: str, *,
                    after: dict | None = None, restored_from: str | None = None) -> dict:
        return {
            "format": 1,
            "id": uuid.uuid4().hex,
            "time_utc": _timestamp(),
            "path": name,
            "action": action,
            "status": status,
            "before": before.metadata(),
            "after": after,
            "restored_from": restored_from,
        }

    def _save_record(self, record: dict) -> None:
        path = self.records / f'{record["id"]}.json'
        self._parents(path)
        _atomic(path, _envelope(record))

    def _persist_initial(self, record: dict) -> None:
        try:
            self._save_record(record)
        except (GuardError, OSError) as exc:
            raise GuardError("audit_pending", "Initial audit state could not be confirmed. Target was not replaced.",
                             operation_id=record["id"], observed_state="not_attempted") from exc

    def _finish(self, record: dict, status: str, detail: str | None = None) -> dict:
        result = {**record, "status": status, "finished_at_utc": _timestamp()}
        if detail is not None:
            result["detail"] = detail[:1000]
        try:
            self._save_record(result)
        except (GuardError, OSError) as exc:
            raise GuardError("audit_pending", "Final audit state could not be confirmed. Inspect the operation.",
                             operation_id=record["id"], observed_state=status) from exc
        return result

    def _load_record(self, operation_id: str) -> dict:
        operation_id = _checked_name(operation_id, OPERATION_ID, "operation ID")
        path = self.records / f"{operation_id}.json"
        self._parents(path)
        try:
            value = _read_envelope(path)
        except FileNotFoundError as exc:
            raise GuardError("integrity_error", "Operation record is missing.", operation_id=operation_id) from exc
        try:
            action, status = value["action"], value["status"]
            valid_common = (
                value["format"] == 1 and value["id"] == operation_id and isinstance(value["time_utc"], str)
                and relative_path(value["path"]) == value["path"] and _valid_metadata(value["before"])
            )
            if action == "archive":
                valid_action = status == "archived" and value["after"] is None and value["restored_from"] is None
            else:
                source = value["restored_from"]
                valid_source = source is None if action == "write" else (
                    isinstance(source, str) and OPERATION_ID.fullmatch(source) and source != operation_id
                )
                valid_action = (action in ("write", "restore") and valid_source
                                and status in ("prepared", "applied", "rejected", "unknown")
                                and _valid_metadata(value["after"]))
            if not valid_common or not valid_action:
                raise ValueError("record fields")
            return value
        except (GuardError, ValueError, KeyError, TypeError) as exc:
            raise GuardError("integrity_error", "Operation record has invalid fields.",
                             operation_id=operation_id) from exc

    def _put_blob(self, state: FileState) -> None:
        metadata = state.metadata()
        path = self.blobs / metadata["sha256"]
        self._parents(path)
        try:
            path.lstat()
        except FileNotFoundError:
            _atomic(path, state.contents)
        self._get_blob(metadata)

    def _get_blob(self, metadata: dict) -> FileState:
        return self._checked_blob(metadata["sha256"], metadata["size"])

    def _checked_blob(self, digest: str, size: int | None = None) -> FileState:
        path = self.blobs / digest
        try:
            state, _ = self._observe(path)
        except (GuardError, FileNotFoundError) as exc:
            raise GuardError("integrity_error", "Archived object is missing or unsafe.", sha256=digest) from exc
        if state.digest != digest or size is not None and len(state.contents) != size:
            raise GuardError("integrity_error", "Archived bytes do not match the stored SHA-256 or size.", sha256=digest)
        return state

    def _inventory(self, directory: Path, pattern: re.Pattern) -> tuple[list[str], list[str]]:
        self._parents(directory / "_")
        names, stages = [], []
        for entry in sorted(directory.iterdir()):
            if entry.name.startswith(STAGE_PREFIX):
                _regular(entry, entry.lstat())
                stages.append(entry.name)
            elif pattern.fullmatch(entry.name):
                names.append(entry.name)
            else:
                raise GuardError("integrity_error", "Unexpected archive entry.", path=str(entry))
        return names, stages

    def history(self, name: str | None = None) -> list[dict]:
        with self._lock():
            if name is not None:
                name, _ = self._target(name)
            else:
                self._config()
            records, _ = self._inventory(self.records, re.compile(r"[0-9a-f]{32}\.json"))
            entries = [self._load_record(file[:-5]) for file in records]
            return sorted((entry for entry in entries if name is None or entry["path"] == name),
                          key=lambda entry: (entry["time_utc"], entry["id"]))

    def inspect(self, operation_id: str) -> dict:
        with self._lock():
            record = self._load_record(operation_id)
            self._get_blob(record["before"])
            _, path = self._target(record["path"])
            try:
                current, _ = self._observe(path)
            except FileNotFoundError:
                return {"record": record, "observed": "missing", "current": None}
            now = current.metadata()
            if now == record["before"]:
                observed = "matches_before"
            elif now == record["after"]:
                observed = "matches_after"
            else:
                observed = "matches_neither"
            return {"record": record, "observed": observed, "current": now}

    def verify_archive(self, operation_id: str | None = None) -> dict:
        with self._lock():
            allowed = self._config()
            if operation_id is not None:
                record = self._load_record(operation_id)
                source = self._verify_record(record, allowed)
                self._get_blob(record["before"])
                if source is not None:
                    self._get_blob(source["before"])
                return {"verified": True, "operation_id": operation_id, "record_status": record["status"]}
            files, staged_records = self._inventory(self.records, re.compile(r"[0-9a-f]{32}\.json"))
            blobs, staged_blobs = self._inventory(self.blobs, SHA256)
            verified_sizes = {digest: len(self._checked_blob(digest).contents) for digest in blobs}
            referenced, unresolved = set(), []
            for file in files:
                record = self._load_record(file[:-5])
                self._verify_record(record, allowed)
                before = record["before"]
                digest = before["sha256"]
                if verified_sizes.get(digest) != before["size"]:
                    raise GuardError("integrity_error", "Operation points to a missing or incorrectly sized object.",
                                     operation_id=record["id"], sha256=digest)
                referenced.add(digest)
                if record["status"] in ("prepared", "unknown"):
                    unresolved.append(record["id"])
            return {
                "verified": True, "records": len(files), "blobs": len(blobs),
                "unreferenced_blobs": sorted(verified_sizes.keys() - referenced),
                "unresolved_operations": unresolved,
                "staged_archive_files": {"blobs": staged_blobs, "records": staged_records},
            }

    def _verify_record(self, record: dict, allowed: dict[str, str]) -> dict | None:
        if allowed.get(os.path.normcase(record["path"])) != record["path"]:
            raise GuardError("integrity_error", "Record path is outside the tracked configuration.",
                             operation_id=record["id"])
        source_id = record["restored_from"]
        if source_id is None:
            return None
        source = self._load_record(source_id)
        if source["path"] != record["path"] or source["before"] != record["after"]:
            raise GuardError("integrity_error", "Restore record does not match the source operation.",
                             operation_id=record["id"])
        return source


def _valid_metadata(value) -> bool:
    return (isinstance(value, dict) and set(value) == {"sha256", "size"}
            and isinstance(value["sha256"], str) and bool(SHA256.fullmatch(value["sha256"]))
            and type(value["size"]) is int and 0 <= value["size"] <= MAX_FILE_BYTES)


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _preview(name: str, before: FileState, contents: bytes) -> dict:
    result = {"path": name, "before": before.metadata(),
              "after": {"sha256": sha256(contents), "size": len(contents)},
              "changed": before.contents != contents}
    if not result["changed"]:
        return {**result, "diff": []}
    if max(len(before.contents), len(contents)) > 64 * 1024:
        return {**result, "diff": None, "diff_reason": "preview_size_limit"}
    try:
        old = before.contents.decode("utf-8")
        new = contents.decode("utf-8")
    except UnicodeDecodeError:
        return {**result, "diff": None, "diff_reason": "non_utf8"}
    old_lines, new_lines = old.splitlines(keepends=True), new.splitlines(keepends=True)
    if "\0" in old or "\0" in new or max(len(old_lines), len(new_lines)) > 2000:
        return {**result, "diff": None, "diff_reason": "binary_or_line_limit"}
    diff = list(difflib.unified_diff(old_lines, new_lines, f"before/{name}", f"after/{name}"))
    return {**result, "diff": diff[:200], "diff_truncated": len(diff) > 200}
