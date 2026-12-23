"""Hash-linked local transaction journal, with immutable content-addressed blobs.

The operating-system lock is nonblocking and released when its handle/process
closes. POSIX uses flock and fsyncs containing directories after publication.
Windows uses msvcrt byte-range locking and FlushFileBuffers via os.fsync; Python
does not expose a portable directory fsync there. Filesystem/device guarantees
still apply: this is not a distributed lock or protection against an attacker
who can replace the journal and its validation code.

Lock acquisition across processes or threads retries for a bounded window
(lock_timeout, default 10 seconds) and then reports LOCK_BUSY; a live holder is
never displaced. A thread re-entering a lock it already holds fails immediately.

state.json is a rebuildable projection. transactions.jsonl is authoritative.
A write/fsync error after append begins has an unknown result: read/lookup before
retrying with the SAME request. Torn tails are never automatically truncated.
When the append and its directory sync succeeded and only the projection write
fails, apply/rebind_assets return the committed result with projection.ok=false;
initialize keeps reporting COMMIT_UNKNOWN.

Checkpoint reads: after each successful commit state.json also carries a
_journal_checkpoint record (prefix byte count and raw-byte SHA-256, line spans,
request index, asset requirements, format floor, identity, head hash and the
object order, checker rules floor) plus digests over itself and the stored state. A later ordinary
read hashes the raw log prefix once and JSON-parses, validates and replays only
the transactions after it, using the same per-transaction checks as a full
replay. Any mismatch (absent/invalid record, digest, checker_version, prefix
bytes, a log shorter than the checkpoint) silently falls back to full replay and
is reported in last_verification. Reads never write a checkpoint. The prefix is
trusted as validated by the checker_version that wrote it: tightening any replay
rule must increment _CHECKER_VERSION so older checkpoints are replayed again.
Like the chain itself this guards against accidents, not a same-privilege
adversary who can rewrite both files. validate() and rebind_assets() always
replay the complete history.

Routine replay checks the chain, asset-reference identities, existence, sizes
and committed stat signatures. Changed signatures trigger content revalidation.
It does not detect same-size corruption whose stat signature is unchanged; every
actual blob consumption and full validate hashes content. last_verification
reports this boundary and never promotes metadata checks to full asset health.
New commits hash their own referenced assets before publication. Rules6 batches
also retain assets from actual intermediate step effects, even when a later put
replaces their referring fields. Only the trusted active planner can collect
these references; ordinary requests do not supply asset manifests. Legacy entries
without committed metadata remain readable with their reduced scope disclosed.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
from functools import wraps
import hashlib
import json
import operator
import os
from pathlib import Path
import re
import stat
import threading
import time
import uuid

from t2ag_next import action_registry
from t2ag_next.core.model import DomainError, key, require
from t2ag_next.core.instance_layout import resolve, effect_stream, protect_rules10_layout, request_stream

_SHA = re.compile(r"[0-9a-f]{64}\Z")
_FORMAT = "t2ag.journal.v4"
_LEGACY_FORMAT = "t2ag.journal.v1"
_FORMAT_ORDER = {_LEGACY_FORMAT: 1, "t2ag.journal.v2": 2, "t2ag.journal.v3": 3, "t2ag.journal.v4": 4}
# Member sets are decided per format (REL-030 §2.1): v1–v3 keep their original
# set (assets optional); v4 always carries assets and the top-level checker.
_ENTRY_FIELDS = {"format", "instance_id", "sequence", "timestamp", "prev_hash", "request", "request_sha256", "effects", "hash"}
_CHECKED_FORMAT_RANK = 4
_CHECKED_ENTRY_FIELDS = _ENTRY_FIELDS | {"assets", "checker"}
_CHECKPOINT_FORMAT = "t2ag.journal-checkpoint.v1"
# Increment whenever any per-transaction replay rule changes (request/effect
# validation, schema, format order, asset metadata rules): older checkpoints
# then fall back to one complete replay under the new rules.
# 2: format v4, checker rules floor and v4 action registration (REL-030 W-2).
# The unreleased rules6 batch action adds retained-step assets within v4; no
# released checker2 checkpoint can contain that previously unknown action.
_CHECKER_VERSION = 2
_CHECKPOINT_PREFIX = b'{"_journal_checkpoint":'
_CHECKPOINT_FIELDS = {"format", "checker_version", "instance_id", "revision", "head_hash", "log_bytes", "log_sha256",
                      "format_floor", "rules_floor", "lines", "requests", "assets", "object_order", "state_sha256"}
_DEFAULT_LOCK_TIMEOUT = 10.0
_HELD_LOCKS = threading.local()
_DECODER = json.JSONDecoder()
# Only the offline importer binds this to its newly created private temporary root.
_LEGACY_IMPORT_ROOT = ContextVar("t2ag_legacy_import_root", default=None)
_UNKNOWN_STREAM = object()  # Checkpoints written before stream metadata was retained.


def _canonical(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise DomainError("INVALID_JSON", "Only finite UTF-8 JSON data is supported.") from exc


def _sha(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def _unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("duplicate JSON key")
        result[name] = value
    return result


def _reject_constant(value):
    raise ValueError("nonfinite JSON constant")


def _parse_line(line, sequence):
    """Parse one journal line (bytes-like, terminator removed); the only line parser."""
    try:
        return json.loads(str(line, "utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except (ValueError, UnicodeError) as exc:
        raise DomainError("JOURNAL_CORRUPT", "Invalid UTF-8 JSON transaction.", {"sequence": sequence}) from exc


def _ordered_json(value):
    """Same encoding as _canonical but preserving key order (projection only)."""
    try:
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise DomainError("INVALID_JSON", "Only finite UTF-8 JSON data is supported.") from exc


def _line_spans(raw, offset=0):
    """(start, stop) per line, stop excluding the terminator; bytes.splitlines() semantics."""
    spans = []
    position = offset
    for part in raw.splitlines(keepends=True):
        end = position + len(part)
        if part.endswith(b"\r\n"):
            stop = end - 2
        elif part.endswith((b"\n", b"\r")):
            stop = end - 1
        else:
            stop = end
        spans.append((position, stop))
        position = end
    return spans


def _held_locks():
    held = getattr(_HELD_LOCKS, "keys", None)
    if held is None:
        held = _HELD_LOCKS.keys = set()
    return held


class _Replay:
    """Mutable replay context shared by the full and the checkpoint+tail paths."""
    __slots__ = ("state", "index", "previous", "identity", "requirements", "format_floor", "rules_floor", "genesis_stream")

    def __init__(self, state, index, previous, identity, requirements, format_floor, rules_floor,
                 genesis_stream=_UNKNOWN_STREAM):
        self.state, self.index, self.previous = state, index, previous
        self.identity, self.requirements, self.format_floor = identity, requirements, format_floor
        # Highest checker.rules seen so far; 0 until the first v4 record.
        self.rules_floor = rules_floor
        self.genesis_stream = genesis_stream


def _require_registered(action):
    """Write-side gate (REL-030 §2.3 B1): refuse before anything is appended."""
    if action not in action_registry.ALLOWED[action_registry.CURRENT]:
        raise DomainError("UNKNOWN_ACTION", "This action is not registered for journal writes.", {"action": action})


def _checker():
    from t2ag_next import __version__
    return {"rules": action_registry.CURRENT, "runtime": __version__}


def _checker_rules(checker):
    require(isinstance(checker, dict) and set(checker) == {"rules", "runtime"}
            and type(checker["rules"]) is int and checker["rules"] > 0
            and isinstance(checker["runtime"], str) and bool(checker["runtime"]),
            "JOURNAL_CORRUPT", "Invalid checker record.")
    return checker["rules"]


class _Entries(Sequence):
    """Transactions of one locked read; prefix lines parse lazily from that read's bytes.

    Parsed entries live only in this object (one _read_locked return value).
    """
    __slots__ = ("_raw", "_spans", "_parsed", "head_hash", "instance_id")

    def __init__(self, raw, spans, parsed, head_hash, instance_id):
        self._raw, self._spans, self._parsed = raw, spans, parsed
        self.head_hash, self.instance_id = head_hash, instance_id

    def __len__(self):
        return len(self._spans)

    def __bool__(self):
        return bool(self._spans)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[number] for number in range(*index.indices(len(self._spans)))]
        index = operator.index(index)
        if index < 0:
            index += len(self._spans)
        if not 0 <= index < len(self._spans):
            raise IndexError("transaction index out of range")
        entry = self._parsed.get(index)
        if entry is None:
            start, stop = self._spans[index]
            entry = self._parsed[index] = _parse_line(memoryview(self._raw)[start:stop], index)
        return entry

    def __iter__(self):
        for index in range(len(self._spans)):
            yield self[index]

    def __eq__(self, other):
        if isinstance(other, (list, tuple, _Entries)):
            return list(self) == list(other)
        return NotImplemented

    __hash__ = None

    def __repr__(self):
        return f"<journal entries: {len(self._spans)} transactions>"


class _Requests(Mapping):
    """request_id -> committed entry, iterated in sequence order."""
    __slots__ = ("_index", "_entries")

    def __init__(self, index, entries):
        self._index, self._entries = index, entries

    def __getitem__(self, request_id):
        return self._entries[self._index[request_id][0]]

    def __contains__(self, request_id):
        try:
            return request_id in self._index
        except TypeError:
            return False

    def __iter__(self):
        return iter(self._index)

    def __len__(self):
        return len(self._index)

    def __repr__(self):
        return f"<journal requests: {len(self._index)} committed>"


def _storage_errors(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except OSError as exc:
            raise DomainError("STORAGE_IO_ERROR", "Local persistence I/O failed; inspect state before retrying a write.",
                              {"operation": function.__name__, "errno": exc.errno}) from exc
    return wrapped


class _ReadObjects(dict):
    """Named get/[] reads require versions; collection checks run under lock.

    Iteration/items/values intentionally do not bind every unrelated object.
    Domain planners must explicitly get named mutable decision dependencies.
    """
    def __init__(self, objects):
        super().__init__(objects)
        self.read_keys = set()

    def __getitem__(self, name):
        result = super().__getitem__(name)
        self.read_keys.add(name)
        return result

    def get(self, name, default=None):
        result = super().get(name, default)
        if super().__contains__(name):
            self.read_keys.add(name)
        return result


class _Snapshot(dict):
    """JSON state plus a private lookup bound to this read, never to the live file."""
    __slots__ = ("_append_lookup",)


def _snapshot(state, raw, spans, *, batch_expected=None):
    """Share only immutable read bytes and offsets across deep copies, not parsed history.

    Complete puts carry their previous version in expected. Follow just that
    object's chain, matching append positions even when equal items repeat.
    Report only first-write versions with independently verified dependencies.
    """
    def origins(read, name, version, items, dependencies):
        if version == len(spans) and batch_expected is not None:
            # Earlier steps of this planner have not yet produced a journal line.
            expected = batch_expected
        elif 0 < version < len(spans):
            saved, expected = read(name, version)
            if saved != items:
                return {}
        else:
            return {}
        result = {}
        first = min(dependencies)
        while len(items) > first:
            prior = expected.get(name)
            previous, earlier = read(name, prior) if prior is not None else ([], {})
            if not isinstance(previous, list) or items[:len(previous)] != previous:
                break
            for index in range(len(previous), len(items)):
                refs = dependencies.get(index)
                if refs and all(expected.get(k) == v for k, v in refs.items()):
                    result[index] = version
            items, version, expected = previous, prior, earlier
        return result

    def lookup(field):
        # Different object chains can meet at a multi-put transaction. Keep
        # only its requested field and versions, for this traversal alone.
        shared = {}

        def read(name, number):
            if number in shared:
                values, expected = shared[number]
            else:
                start, stop = spans[number]
                entry = _parse_line(memoryview(raw)[start:stop], number)
                values = {key(e["kind"], e["id"]): e["data"].get(field, []) for e in entry["effects"]}
                expected = entry["request"]["expected"]
                if len(values) > 1:
                    shared[number] = values, expected
            return values.get(name), expected

        return lambda name, version, items, refs: origins(read, name, version, items, refs)

    snapshot = _Snapshot(state)
    snapshot._append_lookup = lookup
    return snapshot


class Journal:
    def __init__(self, path, lock_timeout=None, *, stream="transactions"):
        require(stream in {"transactions", "governance"}, "STREAM_MISMATCH", "Select a state journal stream.")
        self.stream = stream
        self.root = Path(path).absolute()
        self._resolve_layout()
        self.last_verification = None
        # Bounded wait for a lock held by another process/thread (seconds).
        self.lock_timeout = _DEFAULT_LOCK_TIMEOUT if lock_timeout is None else float(lock_timeout)
        # Private: False forces ordinary reads onto the full replay path.
        self._checkpoint_reads = True
        # Bytes and replay context of the current locked read; used only by a
        # commit inside the same lock and cleared on release.
        self._commit_basis = None
        self._active_lock_identity = None
        self._step_assets = None

    def _resolve_layout(self):
        self.layout = resolve(self.root)
        self.path = self.layout.storage_path
        self.log_path = self.path / (self.stream + ".jsonl")
        self.blob_path = self.path / "blobs"
        self.projection_path = self.path / ("state.json" if self.stream == "transactions" else self.stream + ".state.json")

    def _legacy_import_build(self):
        root = _LEGACY_IMPORT_ROOT.get()
        return (root is not None and self.stream == "transactions"
                and self.root != root and self.root.is_relative_to(root)
                and not (self.path / "streams.json").exists())

    def _check_write_stream(self, entries, request, effects=None):
        if self._legacy_import_build():
            require(len(entries) == 1 and "stream" not in entries[0]["request"]["payload"]
                    and request["action"] == "migration.install.verified",
                    "STREAM_MISMATCH", "Offline construction permits exactly one legacy import.")
            return
        # Old runtimes' fixtures remain meaningful until the central rules6 switch.
        if action_registry.CURRENT < 6:
            return
        basis = self._commit_basis
        genesis_stream = basis.get("genesis_stream", _UNKNOWN_STREAM) if basis is not None else _UNKNOWN_STREAM
        if genesis_stream is _UNKNOWN_STREAM:
            # Old checkpoints remain readable; only their first write needs
            # this single prefix lookup. New checkpoints retain verified metadata.
            genesis_stream = entries[0]["request"]["payload"].get("stream")
            if basis is not None:
                basis["genesis_stream"] = genesis_stream
        require(genesis_stream == self.stream,
                "LEGACY_READ_ONLY", "Explicitly split this legacy journal before new writes.")
        require(request_stream(request) == self.stream, "STREAM_MISMATCH",
                "The action belongs to another journal stream.")
        if effects is not None:
            require(all(effect_stream(effect) == self.stream for effect in effects),
                    "STREAM_MISMATCH", "A transaction cannot write another stream's entities.")

    def _fault(self, point):
        """Private fault-injection seam; production requests cannot select it."""

    @contextmanager
    def _lock(self):
        new_root = not self.root.exists()
        self.root.mkdir(parents=True, exist_ok=True)
        if new_root:
            self._directory_sync(self.root.parent)
        lock_path = self.root / ".writer.lock"
        require(not lock_path.is_symlink(), "UNSAFE_STORE", "Lock path must not be a symlink.")
        stream = lock_path.open("a+b")
        locked = False
        held = _held_locks()
        identity = None
        try:
            if stream.seek(0, os.SEEK_END) == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            status = os.fstat(stream.fileno())
            identity = (status.st_dev, status.st_ino)
            require(identity not in held, "LOCK_BUSY",
                    "This thread already holds the instance lock; nested acquisition is refused.")
            self._acquire(stream)
            locked = True
            held.add(identity)
            self._active_lock_identity = identity
            self._commit_basis = None
            self._resolve_layout()
            yield
        finally:
            try:
                if locked:
                    held.discard(identity)
                    self._active_lock_identity = None
                    self._commit_basis = None
                    stream.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            finally:
                # An unlock error still propagates, but never leaks the handle
                # (closing it also releases any OS lock it holds).
                stream.close()

    def _try_lock_once(self, stream):
        """One nonblocking attempt from offset 0; raises OSError while held elsewhere."""
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _acquire(self, stream):
        """Retry within lock_timeout; never breaks or replaces another holder's lock."""
        deadline = time.monotonic() + max(0.0, self.lock_timeout)
        delay = 0.005
        while True:
            stream.seek(0)  # msvcrt locks from the current position
            try:
                self._try_lock_once(stream)
                return
            except OSError as exc:
                failure = exc
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise DomainError("LOCK_BUSY", "Another writer/reader holds the instance lock; retry later.") from failure
            time.sleep(min(delay, remaining))
            delay = min(delay * 2, 0.1)

    def _directory_sync(self, path):
        if os.name != "nt":
            descriptor = os.open(path, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

    def _validate_request(self, request, initialization=False):
        require(isinstance(request, dict), "INVALID_REQUEST", "Request must be an object.")
        require(isinstance(request.get("request_id"), str) and bool(request["request_id"].strip()),
                "INVALID_REQUEST", "A stable request_id is required.")
        require(isinstance(request.get("action"), str) and bool(request["action"].strip()),
                "INVALID_REQUEST", "An action is required.")
        require(initialization or not request["request_id"].startswith("__journal_"),
                "RESERVED_REQUEST", "The journal initialization identity is reserved.")
        require(isinstance(request.get("payload"), dict), "INVALID_REQUEST", "Payload must be an object.")
        actor = request.get("actor")
        require(isinstance(actor, dict) and actor.get("role") in {"student", "teacher", "system", "external"},
                "INVALID_ACTOR", "An attributed actor role is required.")
        require(all(isinstance(actor.get(field), str) for field in ("source", "text")),
                "INVALID_ACTOR", "Actor source and text must be strings.")
        expected = request.get("expected")
        require(isinstance(expected, dict), "INVALID_EXPECTED", "Object version expectations are required.")
        for name, value in expected.items():
            require(isinstance(name, str) and "/" in name and type(value) is int and value >= 0,
                    "INVALID_EXPECTED", "Expected versions use kind/id keys and nonnegative integers.")
        _canonical(request)

    def _validate_effects(self, effects):
        require(isinstance(effects, list), "INVALID_EFFECTS", "Planner must return a list of put effects.")
        names = set()
        for effect in effects:
            require(isinstance(effect, dict) and set(effect) == {"op", "kind", "id", "data"}
                    and effect["op"] == "put" and isinstance(effect["data"], dict),
                    "INVALID_EFFECTS", "Only complete put effects are supported.")
            name = key(effect["kind"], effect["id"])
            require(name not in names, "DUPLICATE_EFFECT", "A transaction cannot put the same object twice.")
            names.add(name)
        _canonical(effects)
        return names

    def _check_expected(self, state, request, required_keys=()):
        expected = request["expected"]
        for name, number in expected.items():
            entity = state["objects"].get(name)
            require(entity is not None and entity["version"] == number,
                    "STALE_VERSION", f"Object version no longer matches: {name}")
        for name in required_keys:
            if name in state["objects"]:
                require(name in expected, "VERSION_REQUIRED", f"Expected version is required for: {name}")

    def _blob_refs(self, value):
        if isinstance(value, dict):
            if "blob_sha256" in value:
                digest = value["blob_sha256"]
                require(isinstance(digest, str) and _SHA.fullmatch(digest),
                        "INVALID_BLOB_REF", "blob_sha256 must be a lowercase SHA-256 digest.")
                ref = {"sha256": digest}
                if "bytes" in value:
                    require(type(value["bytes"]) is int and value["bytes"] >= 0,
                            "INVALID_BLOB_REF", "Asset byte count must be a nonnegative integer.")
                    ref["bytes"] = value["bytes"]
                yield ref
            if "blob_refs" in value:
                refs = value["blob_refs"]
                require(isinstance(refs, list), "INVALID_BLOB_REF", "blob_refs must be a list.")
                for ref in refs:
                    require(isinstance(ref, dict) and isinstance(ref.get("sha256"), str)
                            and _SHA.fullmatch(ref["sha256"]) and type(ref.get("bytes")) is int and ref["bytes"] >= 0,
                            "INVALID_BLOB_REF", "Each blob_refs item requires sha256 and byte count.")
                    yield ref
            for name, child in value.items():
                if name not in {"blob_sha256", "blob_refs"}:
                    yield from self._blob_refs(child)
        elif isinstance(value, list):
            for child in value:
                yield from self._blob_refs(child)

    def _blob_stat(self, digest):
        require(isinstance(digest, str) and _SHA.fullmatch(digest),
                "INVALID_BLOB_REF", "A lowercase SHA-256 digest is required.")
        require(not self.blob_path.is_symlink(), "UNSAFE_STORE", "Blob directory must not be a symlink.")
        path = self.blob_path / digest
        require(path.is_file() and not path.is_symlink(), "BLOB_MISSING", f"Required asset is missing: {digest}")
        value = path.stat()
        return {"size": value.st_size, "mtime_ns": value.st_mtime_ns, "ctime_ns": value.st_ctime_ns,
                "inode": value.st_ino, "device": value.st_dev}

    def _verify_blob(self, digest, expected_bytes=None, return_bytes=False, return_snapshot=False):
        before = self._blob_stat(digest)
        path = self.blob_path / digest
        hasher = hashlib.sha256()
        size = 0
        content = bytearray() if return_bytes else None
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(chunk)
                hasher.update(chunk)
                if content is not None:
                    content.extend(chunk)
        require(hasher.hexdigest() == digest, "BLOB_CORRUPT", f"Asset hash mismatch: {digest}")
        require(expected_bytes is None or size == expected_bytes, "BLOB_SIZE_MISMATCH", f"Asset size mismatch: {digest}")
        require(self._blob_stat(digest) == before, "BLOB_CHANGED", "Asset metadata changed during content verification.")
        if return_snapshot:
            return {"bytes": size, "stat_signature": before}
        return bytes(content) if content is not None else size

    def _check_assets(self, effects, verified=None):
        verified = {} if verified is None else verified
        for effect in effects:
            for ref in self._blob_refs(effect["data"]):
                digest = ref["sha256"]
                if digest not in verified:
                    try:
                        verified[digest] = self._verify_blob(digest, return_snapshot=True)
                    except DomainError as error:
                        retained = (self._commit_basis or {}).get('requirements', {})
                        if error.code == 'BLOB_MISSING' and digest not in retained:
                            raise DomainError('BLOB_REFERENCE_MISSING',
                                'Attach the actual original asset before referencing it in a new request.',
                                {'sha256': digest}) from error
                        raise
                require("bytes" not in ref or verified[digest]["bytes"] == ref["bytes"],
                        "BLOB_REFERENCE_SIZE", f"The requested asset reference has the wrong byte count: {digest}")
        return verified

    def retain_step_assets(self, effects):
        """Retain assets from actual batch-step effects in this active planner.

        The accumulator is owned by apply, never by a request or caller-supplied
        asset manifest. It cannot survive the planner or escape its writer lock.
        """
        basis = self._commit_basis
        require(self._step_assets is not None and basis is not None
                and basis.get("reader_thread") == threading.get_ident()
                and self._active_lock_identity in _held_locks(),
                "SNAPSHOT_LOCK_REQUIRED", "Retain step assets only inside this Journal's active batch planner.")
        self._validate_effects(effects)
        self._check_assets(effects, self._step_assets)

    def _asset_requirements(self, entry, requirements):
        refs = [ref for effect in entry["effects"] for ref in self._blob_refs(effect["data"])]
        for ref in refs:
            digest = ref["sha256"]
            requirement = requirements.setdefault(digest, {"bytes": None, "signature": None})
            if "bytes" in ref:
                require(requirement["bytes"] in (None, ref["bytes"]), "BLOB_SIZE_MISMATCH", "Conflicting historical asset byte counts.")
                requirement["bytes"] = ref["bytes"]
        if "assets" not in entry:
            return
        require(isinstance(entry["assets"], list), "JOURNAL_ASSETS", "Asset metadata must be a list.")
        # Only the new rules6 batch action can retain assets whose referring
        # intermediate puts were folded away. Its signed assets manifest is
        # itself retained evidence; payload text is never treated as a ref.
        batch_assets = (entry.get("format") == _FORMAT
                        and entry["request"]["action"] == "__journal_batch__"
                        and entry.get("checker", {}).get("rules", 0) >= 6)
        declared = set()
        for asset in entry["assets"]:
            require(isinstance(asset, dict) and set(asset) == {"sha256", "bytes", "stat_signature"},
                    "JOURNAL_ASSETS", "Invalid committed asset metadata.")
            digest = asset["sha256"]
            require(isinstance(digest, str) and _SHA.fullmatch(digest) and digest not in declared,
                    "JOURNAL_ASSETS", "Invalid or duplicate committed asset identity.")
            declared.add(digest)
            signature = asset["stat_signature"]
            require(type(asset["bytes"]) is int and asset["bytes"] >= 0 and isinstance(signature, dict)
                    and set(signature) == {"size", "mtime_ns", "ctime_ns", "inode", "device"}
                    and all(type(value) is int and value >= 0 for value in signature.values())
                    and signature["size"] == asset["bytes"],
                    "JOURNAL_ASSETS", "Invalid asset size/stat signature.")
            if batch_assets:
                requirements.setdefault(digest, {"bytes": None, "signature": None})
            require(digest in requirements and requirements[digest]["bytes"] in (None, asset["bytes"]),
                    "JOURNAL_ASSETS", "Committed asset identity/size conflicts with references.")
            requirements[digest].update(bytes=asset["bytes"], signature=signature)
        referenced = {ref["sha256"] for ref in refs}
        require(referenced <= declared if batch_assets else declared == referenced,
                "JOURNAL_ASSETS", "Committed metadata must cover the transaction's retained asset references.")

    def _inspect_assets(self, requirements, full, verified_snapshots=None):
        sizes, changed, missing_metadata = {}, [], []
        hashed_bytes = 0
        hashed_count = 0
        for digest, requirement in requirements.items():
            signature = self._blob_stat(digest)
            require(requirement["bytes"] is None or signature["size"] == requirement["bytes"],
                    "BLOB_SIZE_MISMATCH", f"Asset size changed: {digest}")
            if requirement["bytes"] is None or requirement["signature"] is None:
                missing_metadata.append(digest)
            metadata_changed = requirement["signature"] is not None and signature != requirement["signature"]
            if metadata_changed:
                changed.append(digest)
            if full or metadata_changed:
                snapshot = self._verify_blob(digest, requirement["bytes"], return_snapshot=True)
                if verified_snapshots is not None:
                    verified_snapshots[digest] = snapshot
                hashed_count += 1
                hashed_bytes += signature["size"]
            sizes[digest] = signature["size"]
        self.last_verification = {
            "scope": "full_asset_content_hash" if full else "metadata_plus_changed_asset_hash" if changed else "asset_metadata",
            "log_chain": "verified", "reference_identities": "verified",
            "referenced_asset_count": len(requirements), "asset_content_hash_count": hashed_count,
            "asset_content_hash_bytes": hashed_bytes, "changed_assets_rehashed": changed,
            "legacy_assets_without_complete_metadata": missing_metadata,
            "full_asset_audit_pending": bool(requirements) and not full,
            "limitation": "Metadata checks cannot detect same-size/stat corruption; actual read_blob and full validate verify content.",
        }
        return sizes

    @staticmethod
    def _apply_effects(state, effects, sequence):
        for effect in effects:
            state["objects"][key(effect["kind"], effect["id"])] = {
                "kind": effect["kind"], "id": effect["id"], "version": sequence,
                "data": deepcopy(effect["data"]),
            }
        state["revision"] = sequence

    def _result(self, entry, replayed=False):
        return {"ok": True, "stream": self.stream, "request_id": entry["request"]["request_id"],
                "revision": entry["sequence"], "replayed": replayed, "effects": deepcopy(entry["effects"])}

    def _replay_entry(self, ctx, sequence, entry):
        """Every per-transaction check of a replay; then apply its effects to ctx."""
        checked = isinstance(entry, dict) and isinstance(entry.get("format"), str) \
            and _FORMAT_ORDER.get(entry["format"], 0) >= _CHECKED_FORMAT_RANK
        require(isinstance(entry, dict) and (set(entry) == _CHECKED_ENTRY_FIELDS if checked
                                             else set(entry) in (_ENTRY_FIELDS, _ENTRY_FIELDS | {"assets"})),
                "JOURNAL_CORRUPT", "Unexpected transaction schema.")
        require(isinstance(entry["format"], str) and entry["format"] in _FORMAT_ORDER
                and _FORMAT_ORDER[entry["format"]] >= ctx.format_floor
                and type(entry["sequence"]) is int and entry["sequence"] == sequence,
                "JOURNAL_SEQUENCE", "Transaction sequence/format mismatch.")
        ctx.format_floor = _FORMAT_ORDER[entry["format"]]
        rules = None
        if checked:
            rules = _checker_rules(entry["checker"])
            # A rules version this reader does not know was written by newer code: do not continue that chain.
            require(rules in action_registry.ALLOWED, "JOURNAL_SEQUENCE",
                    "A newer checker rules version wrote this transaction; this runtime cannot continue the chain.")
            require(rules >= ctx.rules_floor, "JOURNAL_SEQUENCE", "Checker rules version decreased within the journal.")
            ctx.rules_floor = rules
        require(isinstance(entry["instance_id"], str) and bool(entry["instance_id"]),
                "JOURNAL_IDENTITY", "Missing instance identity.")
        ctx.identity = entry["instance_id"] if ctx.identity is None else ctx.identity
        require(entry["instance_id"] == ctx.identity, "JOURNAL_IDENTITY", "Instance identity changed within journal.")
        require(entry["prev_hash"] == ctx.previous, "JOURNAL_CHAIN", "Previous transaction hash mismatch.")
        body = {name: value for name, value in entry.items() if name != "hash"}
        require(entry["hash"] == _sha(body), "JOURNAL_HASH", "Transaction hash mismatch.")
        self._validate_request(entry["request"], initialization=sequence == 0)
        require(entry["request_sha256"] == _sha(entry["request"]), "JOURNAL_REQUEST_HASH", "Request fingerprint mismatch.")
        # Only v4 records are checked for registration; v1–v3 history keeps its internal/side-path actions.
        require(rules is None or entry["request"]["action"] in action_registry.ALLOWED[rules],
                "JOURNAL_UNKNOWN_ACTION", "A v4 transaction names an action outside its checker rules version.")
        request_id = entry["request"]["request_id"]
        require(request_id not in ctx.index, "JOURNAL_DUPLICATE_REQUEST", "Duplicate committed request identity.")
        if sequence == 0:
            require(request_id == "__journal_initialize__" and entry["request"]["action"] == "__journal_initialize__",
                    "JOURNAL_GENESIS", "First transaction must initialize the instance.")
            ctx.genesis_stream = entry["request"]["payload"].get("stream")
        names = self._validate_effects(entry["effects"])
        try:
            self._check_expected(ctx.state, entry["request"], names)
        except DomainError as error:
            if error.code == "STALE_VERSION":
                raise DomainError("JOURNAL_CORRUPT", "Committed expected versions do not match the retained history.") from error
            raise
        self._asset_requirements(entry, ctx.requirements)
        self._apply_effects(ctx.state, entry["effects"], sequence)
        ctx.index[request_id] = (sequence, entry["request_sha256"])
        ctx.previous = entry["hash"]

    def _load_checkpoint(self, raw):
        """Return (context, prefix spans, prefix hasher, prefix bytes) or None, and a status."""
        try:
            if self.projection_path.is_symlink():
                return None, "invalid"
            if not self.projection_path.is_file():
                return None, "absent"
            data = self.projection_path.read_bytes()
        except OSError:
            return None, "invalid"
        if not data.startswith(_CHECKPOINT_PREFIX):
            return None, "absent"
        try:
            text = data.decode("utf-8")
            meta, end = _DECODER.raw_decode(text, len(_CHECKPOINT_PREFIX))
        except ValueError:
            return None, "invalid"
        if not isinstance(meta, dict):
            return None, "invalid"
        if meta.get("format") != _CHECKPOINT_FORMAT or meta.get("checker_version") != _CHECKER_VERSION:
            return None, "version_mismatch"
        claimed = meta.pop("meta_sha256", None)
        try:
            meta_digest = hashlib.sha256(_canonical(meta)).hexdigest()
        except DomainError:
            return None, "invalid"
        if claimed != meta_digest:
            return None, "digest_mismatch"
        try:
            prepared = self._checkpoint_fields(meta)
        except (KeyError, TypeError, ValueError, IndexError):
            prepared = None
        if prepared is None:
            return None, "invalid"
        index, requirements, lines = prepared
        log_bytes = meta["log_bytes"]
        if log_bytes > len(raw):
            return None, "ahead_of_log"
        if raw[log_bytes - 1:log_bytes] != b"\n":
            return None, "prefix_mismatch"
        prefix = hashlib.sha256(memoryview(raw)[:log_bytes])
        if prefix.hexdigest() != meta["log_sha256"]:
            return None, "prefix_mismatch"
        rest_start = len(_CHECKPOINT_PREFIX) + len(text[len(_CHECKPOINT_PREFIX):end].encode("utf-8"))
        if hashlib.sha256(memoryview(data)[rest_start:]).hexdigest() != meta["state_sha256"]:
            return None, "digest_mismatch"
        try:
            require(text.startswith(',"objects":', end), "INVALID", "objects")
            objects, end = _DECODER.raw_decode(text, end + len(',"objects":'))
            require(text.startswith(',"revision":', end), "INVALID", "revision")
            revision, end = _DECODER.raw_decode(text, end + len(',"revision":'))
            require(text[end:] == "}\n" and isinstance(objects, dict) and type(revision) is int
                    and revision == meta["revision"] and list(objects) == meta["object_order"], "INVALID", "state")
        except (ValueError, DomainError):
            return None, "invalid"
        ctx = _Replay({"revision": revision, "objects": objects}, index, meta["head_hash"], meta["instance_id"],
                      requirements, meta["format_floor"], meta["rules_floor"], meta.get("genesis_stream", _UNKNOWN_STREAM))
        return (ctx, lines, prefix, log_bytes), "used"

    @staticmethod
    def _checkpoint_fields(meta):
        """Structural checks of a digest-verified checkpoint; None when inconsistent."""
        if set(meta) not in (_CHECKPOINT_FIELDS, _CHECKPOINT_FIELDS | {"genesis_stream"}):
            return None
        if meta.get("genesis_stream") is not None and not isinstance(meta["genesis_stream"], str):
            return None
        revision, log_bytes, lines = meta["revision"], meta["log_bytes"], meta["lines"]
        if not (type(revision) is int and revision >= 0 and type(log_bytes) is int and log_bytes > 0
                and isinstance(meta["instance_id"], str) and meta["instance_id"]
                and isinstance(meta["head_hash"], str) and _SHA.fullmatch(meta["head_hash"])
                and isinstance(meta["log_sha256"], str) and _SHA.fullmatch(meta["log_sha256"])
                and isinstance(meta["state_sha256"], str) and _SHA.fullmatch(meta["state_sha256"])
                and meta["format_floor"] in _FORMAT_ORDER.values() and type(meta["format_floor"]) is int
                and type(meta["rules_floor"]) is int
                and (meta["rules_floor"] == 0 or meta["rules_floor"] in action_registry.ALLOWED)
                and isinstance(lines, list) and len(lines) == revision + 1
                and isinstance(meta["requests"], dict) and len(meta["requests"]) == revision + 1
                and isinstance(meta["assets"], list) and isinstance(meta["object_order"], list)):
            return None
        position = 0
        for number, span in enumerate(lines):
            start, stop = span
            following = lines[number + 1][0] if number + 1 < len(lines) else log_bytes
            if not (type(start) is int and type(stop) is int and start == position and stop > start
                    and type(following) is int and following - stop in (1, 2)):
                return None
            position = following
        slots = [None] * (revision + 1)
        for request_id, (sequence, digest) in meta["requests"].items():
            if not (type(sequence) is int and 0 <= sequence <= revision and slots[sequence] is None
                    and isinstance(digest, str) and _SHA.fullmatch(digest)):
                return None
            slots[sequence] = (request_id, digest)
        index = {request_id: (sequence, digest) for sequence, (request_id, digest) in enumerate(slots)}
        requirements = {}
        for digest, size, signature in meta["assets"]:
            if not (isinstance(digest, str) and _SHA.fullmatch(digest) and digest not in requirements
                    and (size is None or type(size) is int) and (signature is None or isinstance(signature, dict))):
                return None
            requirements[digest] = {"bytes": size, "signature": signature}
        return index, requirements, lines

    def _read_locked(self, full_assets=False, verified_snapshots=None):
        """Verified (state, entries, requests, asset sizes) under the held lock.

        Uses a valid checkpoint (prefix raw-byte SHA-256 + tail replay) unless
        full_assets is requested; otherwise, or on any mismatch, replays all.
        """
        require(not self.log_path.is_symlink(), "UNSAFE_STORE", "Transaction log must not be a symlink.")
        require(self.log_path.is_file(), "NOT_INITIALIZED", "Initialize this instance before use.")
        self._commit_basis = None
        raw = self.log_path.read_bytes()
        require(bool(raw) and raw.endswith(b"\n"), "JOURNAL_TORN", "Transaction log has an empty or torn tail; explicit recovery is required.")
        checkpoint, status = None, "not_requested"
        if not full_assets and self._checkpoint_reads:
            checkpoint, status = self._load_checkpoint(raw)
        if checkpoint is None:
            ctx = _Replay({"revision": 0, "objects": {}}, {}, None, None, {}, 1, 0)
            spans, hasher, start = [], None, 0
            method = "full_replay"
        else:
            ctx, prefix_spans, hasher, start = checkpoint
            spans = list(prefix_spans)
            method = "checkpoint_prefix_sha256+tail_replay"
        parsed = {}
        first = len(spans)
        # The prefix ends with b"\n", so splitting the tail alone yields the
        # same boundaries as raw.splitlines() over the whole log.
        for span in _line_spans(raw[start:] if start else raw, start):
            sequence = len(spans)
            entry = _parse_line(memoryview(raw)[span[0]:span[1]], sequence)
            self._replay_entry(ctx, sequence, entry)
            spans.append(span)
            parsed[sequence] = entry
        entries = _Entries(raw, spans, parsed, ctx.previous, ctx.identity)
        requests = _Requests(ctx.index, entries)
        require(ctx.rules_floor < 10 or self.layout.rules10, "INSTANCE_LAYOUT_INVALID",
                "Rules10 history requires its protected instance layout.")
        if self.stream == "transactions":
            ctx.state = _snapshot(ctx.state, raw, spans)
            if not self.layout.personal and ctx.rules_floor >= 9:
                require(not any(name.startswith("personal/") for name in ctx.state["objects"]),
                        "INSTANCE_LAYOUT_INVALID", "Personal decisions require a protected layout.")
        verified = self._inspect_assets(ctx.requirements, full_assets, verified_snapshots)
        self.last_verification.update(instance_id=ctx.identity, revision=ctx.state["revision"],
                                      log_chain_method=method, checkpoint_status=status,
                                      tail_transactions=len(spans) - first)
        self._commit_basis = {"raw": raw, "hasher": hasher, "hashed": start, "spans": spans, "index": ctx.index,
                              "requirements": ctx.requirements, "previous": ctx.previous,
                              "identity": ctx.identity, "format_floor": ctx.format_floor,
                              "rules_floor": ctx.rules_floor, "genesis_stream": ctx.genesis_stream, "snapshot_state": ctx.state,
                              "reader_thread": threading.get_ident(), "snapshot_entries": entries}
        return ctx.state, entries, requests, verified

    def _entry(self, state, entries, request, effects, verified_assets):
        for digest, snapshot in verified_assets.items():
            require(self._blob_stat(digest) == snapshot["stat_signature"], "BLOB_CHANGED", "Asset changed after its content verification; transaction not published.")
        entry = {
            # The first append and its effects cross the writer boundary in
            # one locked commit. Never rewrite retained v1/v2/v3 prefixes.
            # Since v4 the genesis record is v4 too (REL-030 §2.2).
            "format": _FORMAT,
            "instance_id": (entries.instance_id if isinstance(entries, _Entries) else entries[0]["instance_id"])
                           if entries else str(uuid.uuid4()),
            "sequence": state["revision"] + 1 if entries else 0,
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "prev_hash": (entries.head_hash if isinstance(entries, _Entries) else entries[-1]["hash"])
                         if entries else None,
            "request": deepcopy(request), "request_sha256": _sha(request), "effects": deepcopy(effects),
            "assets": [{"sha256": digest, **deepcopy(snapshot)}
                       for digest, snapshot in sorted(verified_assets.items())],
        }
        if _FORMAT_ORDER[entry["format"]] >= _CHECKED_FORMAT_RANK:
            entry["checker"] = _checker()
            if self._legacy_import_build():
                entry["checker"]["rules"] = 5
            elif (action_registry.CURRENT == 9 and entries and not self.layout.personal
                  and self._commit_basis is not None and self._commit_basis["rules_floor"] == 8
                  and request["action"] in action_registry.ALLOWED[8]):
                # Continue an existing rules8 stream for unchanged operations.
                # Never use this for genesis, new meanings or after the v2
                # marker fences older binaries out of all three streams.
                entry["checker"]["rules"] = 8
        entry["hash"] = _sha(entry)
        return entry

    def _project(self, state, checkpoint=None):
        self._fault("before_projection")
        if checkpoint is None:
            content = _canonical(state) + b"\n"
        else:
            # Same scalar encoding as _canonical; key order kept so a reload
            # equals the replayed state byte for byte (see _load_checkpoint).
            rest = b',"objects":' + _ordered_json(state["objects"]) + b',"revision":' + _ordered_json(state["revision"]) + b"}\n"
            meta = dict(checkpoint, state_sha256=hashlib.sha256(rest).hexdigest())
            meta["meta_sha256"] = hashlib.sha256(_canonical(meta)).hexdigest()
            content = _CHECKPOINT_PREFIX + _canonical(meta) + rest
        temp = self.path / (".state-" + uuid.uuid4().hex + ".tmp")
        with temp.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.projection_path)
        self._directory_sync(self.path)

    def _checkpoint(self, basis, ctx, state, line, offset):
        """Checkpoint metadata for the log as it stands after this commit's append."""
        raw = basis["raw"]
        hasher = basis["hasher"].copy() if basis["hasher"] is not None else hashlib.sha256()
        hasher.update(memoryview(raw)[basis["hashed"]:])
        hasher.update(line)
        log_bytes = offset + len(line)
        return {"format": _CHECKPOINT_FORMAT, "checker_version": _CHECKER_VERSION,
                "instance_id": ctx.identity, "revision": state["revision"], "head_hash": ctx.previous,
                "log_bytes": log_bytes, "log_sha256": hasher.hexdigest(), "format_floor": ctx.format_floor,
                "rules_floor": ctx.rules_floor,
                **({"genesis_stream": ctx.genesis_stream} if ctx.genesis_stream is not _UNKNOWN_STREAM else {}),
                "lines": basis["spans"] + [(offset, log_bytes - 1)],
                "requests": {request_id: list(value) for request_id, value in ctx.index.items()},
                "assets": [[digest, value["bytes"], value["signature"]] for digest, value in ctx.requirements.items()],
                "object_order": list(state["objects"])}

    def _commit(self, state, entry, report_projection=False):
        basis = self._commit_basis
        self._commit_basis = None
        if entry["sequence"] == 0:
            basis = {"raw": b"", "hasher": None, "hashed": 0, "spans": [], "index": {}, "requirements": {},
                     "previous": None, "identity": None, "format_floor": 1, "rules_floor": 0}
        try:
            self._fault("before_append")
            if entry.get("checker", {}).get("rules", 0) >= 10:
                protect_rules10_layout(self)
        except OSError as exc:
            raise DomainError("COMMIT_NOT_PUBLISHED", "Transaction append was not started.",
                              {"request_id": entry["request"]["request_id"]}) from exc
        for asset in entry["assets"]:
            require(self._blob_stat(asset["sha256"]) == asset["stat_signature"],
                    "BLOB_CHANGED", "Asset changed before transaction append; transaction not published.")
        started = False
        ctx = None
        try:
            raw = _canonical(entry) + b"\n"
            mode = "xb" if entry["sequence"] == 0 else "ab"
            with self.log_path.open(mode) as stream:
                started = True
                offset = stream.tell()
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            self._directory_sync(self.path)
            self._fault("after_commit")
            if basis is not None and len(basis["spans"]) == entry["sequence"] and len(basis["raw"]) == offset:
                # Replay the appended line exactly as a later reader would: the
                # checkpoint may only vouch for bytes that pass every replay
                # check, and the projected state must equal the replayed one
                # (including key order) rather than the planner's in-memory dicts.
                ctx = _Replay(state, dict(basis["index"]), basis["previous"], basis["identity"],
                              {digest: dict(value) for digest, value in basis["requirements"].items()},
                              basis["format_floor"], basis["rules_floor"], basis.get("genesis_stream", _UNKNOWN_STREAM))
                self._replay_entry(ctx, entry["sequence"], _parse_line(raw[:-1], entry["sequence"]))
            else:
                self._apply_effects(state, entry["effects"], entry["sequence"])
        except Exception as exc:
            if started:
                raise DomainError("COMMIT_UNKNOWN", "Transaction publication may have succeeded; lookup or retry the same request after validation.",
                                  {"request_id": entry["request"]["request_id"], "candidate_revision": entry["sequence"]}) from exc
            raise
        try:
            self._project(state, None if ctx is None else self._checkpoint(basis, ctx, state, raw, offset))
        except Exception as exc:
            if not report_projection:
                raise DomainError("COMMIT_UNKNOWN", "Transaction publication may have succeeded; lookup or retry the same request after validation.",
                                  {"request_id": entry["request"]["request_id"], "candidate_revision": entry["sequence"]}) from exc
            return {"ok": False, "code": "PROJECTION_WRITE_FAILED",
                    "message": "The transaction is committed in transactions.jsonl; writing the derived state.json projection failed.",
                    "retry": "The next successful commit rewrites the projection; the committed fact is unaffected."}
        return None

    @_storage_errors
    def initialize(self, profile=None, *, instance_id=None, provenance=None):
        with self._lock():
            return self._initialize_locked(profile, instance_id=instance_id, provenance=provenance)

    def _initialize_locked(self, profile=None, *, instance_id=None, provenance=None):
        """Single-stream initializer; its caller owns the logical instance lock."""
        require(profile is None or isinstance(profile, dict), "INVALID_PROFILE", "Initial profile must be an object or null.")
        _canonical(profile)
        require(not self._legacy_import_build() or profile is None, "STREAM_MISMATCH", "Offline import genesis is empty.")
        require(instance_id is None or isinstance(instance_id, str) and bool(instance_id),
                "JOURNAL_IDENTITY", "Initialization identity must be nonempty.")
        require(provenance is None or isinstance(provenance, dict), "INVALID_REQUEST", "Provenance must be an object.")
        require(self.stream == "transactions" or profile is None, "STREAM_MISMATCH", "Only the main stream owns a student.")
        if self.log_path.exists():
            state, entries, _, _ = self._read_locked()
            if profile is not None:
                require(entries[0]["request"]["payload"]["profile"] == profile,
                        "INITIALIZATION_CONFLICT", "This instance was initialized with a different profile.")
            require(instance_id is None or entries[0]["instance_id"] == instance_id,
                    "JOURNAL_IDENTITY", "Stream identity differs from the instance.")
            return deepcopy(state)
        request = {"request_id": "__journal_initialize__", "action": "__journal_initialize__",
                   "payload": {"profile": deepcopy(profile)},
                   "actor": {"role": "system", "source": "Journal.initialize caller",
                             "text": "Caller supplied initialization data; no student agreement is inferred."},
                   "expected": {}}
        if not self._legacy_import_build() and action_registry.CURRENT >= 6:
            request["payload"]["stream"] = self.stream
        if provenance:
            require(not ({"profile", "stream"} & set(provenance)), "INVALID_REQUEST", "Reserved genesis fields.")
            request["payload"].update(deepcopy(provenance))
        effects = [{"op": "put", "kind": "student", "id": "current", "data": deepcopy(profile)}] if profile is not None else []
        verified_assets = self._check_assets(effects)
        _require_registered(request["action"])
        state = {"revision": 0, "objects": {}}
        entry = self._entry(state, [], request, effects, verified_assets)
        if instance_id is not None:
            entry["instance_id"] = instance_id
            entry["hash"] = _sha({name: value for name, value in entry.items() if name != "hash"})
        self._commit(state, entry)
        return deepcopy(state)

    @_storage_errors
    def read_state(self):
        with self._lock():
            return deepcopy(self._read_locked()[0])

    @_storage_errors
    def read_snapshot(self, *, full_assets=False):
        """Read state and its exact ledger identity/head under the same lock."""
        with self._lock():
            state, _, _, _ = self._read_locked(full_assets=full_assets)
            return {"state": deepcopy(state), "basis": self.current_apply_basis(),
                    "verification": deepcopy(self.last_verification)}

    def current_apply_basis(self, *, include_last=False):
        """Read the current locked basis without entering a second lock.

        Intended for a planner bound to this Journal. Nothing supplied by the
        request is trusted as the ledger head. The basis expires on publication
        or when the lock exits, and another thread cannot use it.
        """
        basis = self._commit_basis
        require(basis is not None and basis.get("reader_thread") == threading.get_ident()
                and self._active_lock_identity in _held_locks(),
                "SNAPSHOT_LOCK_REQUIRED", "Read the snapshot basis within this Journal's current lock.")
        state = basis["snapshot_state"]
        result = {"instance_id": basis["identity"], "revision": state["revision"],
                  "head_sha256": basis["previous"], "state_sha256": _sha(state)}
        if include_last:
            entry = basis["snapshot_entries"][-1]
            result["last_transaction"] = {"request_id": entry["request"]["request_id"],
                "action": entry["request"]["action"], "hash": entry["hash"], "prev_hash": entry["prev_hash"]}
        return result

    @contextmanager
    def inspect_for_install(self):
        """Yield the verified installation basis while holding the writer lock.

        The caller may publish an installation inside the context. It must not
        re-enter the Journal for this instance until the context exits.
        """
        with ExitStack() as locks:
            yield self._enter_install_inspection(locks)

    @_storage_errors
    def _enter_install_inspection(self, locks):
        self._resolve_layout()
        require(self.log_path.is_file(), "NOT_INITIALIZED",
                "Installation requires an existing journal; nothing was created.")
        lock_path = self.root / ".writer.lock"
        if os.path.lexists(lock_path):
            info = lock_path.lstat()
            require(stat.S_ISREG(info.st_mode)
                    and not (getattr(info, "st_file_attributes", 0) & 0x400),
                    "UNSAFE_STORE", "Installation requires a regular instance lock file.")
        locks.enter_context(self._lock())
        state, entries, _, _ = self._read_locked(full_assets=True)
        if self.layout.personal and self.stream == "transactions":
            from .continuity_store import verify_private
            verify_private(self, state, entries.instance_id)
        basis = self._commit_basis
        active_sessions = []
        language = None
        for entity in state["objects"].values():
            data = entity["data"]
            if entity["kind"] == "session" and data.get("status") == "active":
                active_sessions.append({
                    "id": entity["id"], "course_id": data.get("course_id"),
                    "activity_id": data.get("activity_id"), "version": entity["version"],
                })
            if entity["kind"] == "student" and entity["id"] == "current":
                language = data.get("language")
        return {
            "instance_id": entries.instance_id, "revision": state["revision"],
            "rules_floor": basis["rules_floor"], "format_floor": basis["format_floor"],
            "checker_version": _CHECKER_VERSION, "head_sha256": entries.head_hash,
            "log_sha256": hashlib.sha256(basis["raw"]).hexdigest(), "language": language,
            "active_sessions": tuple(sorted(active_sessions, key=lambda session: session["id"])),
        }

    @_storage_errors
    def lookup(self, request_id, *, include_request=False):
        require(isinstance(request_id, str) and bool(request_id), "INVALID_REQUEST", "Request ID is required.")
        with self._lock():
            entry = self._read_locked()[2].get(request_id)
            if not entry:
                return None
            result = self._result(entry, replayed=True)
            origin = entry["request"].get("split_origin")
            if origin is not None:
                result["legacy"] = deepcopy(origin)
            if include_request:
                result["request"] = deepcopy(entry["request"])
            return result

    @_storage_errors
    def apply(self, request, planner):
        self._validate_request(request)
        require(request["action"] != "personal.change", "PERSONAL_WRITE_REQUIRED",
                "Use the personal change boundary for deletable records.")
        require(not any(name.startswith("personal/") for name in request["expected"]),
                "PERSONAL_ACCESS", "Use the owner entry for personal versions.")
        request = deepcopy(request)
        with self._lock():
            state, entries, requests, _ = self._read_locked()
            previous = requests.get(request["request_id"])
            if previous is not None:
                require(_sha(request) in {previous["request_sha256"], previous["request"].get("split_origin", {}).get("request_sha256")},
                        "REQUEST_ID_REUSED", "A request ID cannot be reused with a different request.")
                return self._result(previous, replayed=True)
            require("split_origin" not in request, "INVALID_REQUEST", "Split provenance is reserved for offline history.")
            self._check_write_stream(entries, request)
            self._check_expected(state, request)
            planned_state = deepcopy(state)
            if self.stream == "transactions" and request["action"] == "__journal_batch__":
                planned_state = _snapshot(planned_state, entries._raw, entries._spans,
                                          batch_expected=request["expected"])
            tracked = _ReadObjects(planned_state["objects"])
            planned_state["objects"] = tracked
            step_assets = {} if request["action"] == "__journal_batch__" else None
            self._step_assets = step_assets
            try:
                effects = planner(planned_state, deepcopy(request))
            finally:
                self._step_assets = None
            require(_canonical(planned_state) == _canonical(state), "PLANNER_MUTATED_STATE", "Planner must return effects without changing input state.")
            names = self._validate_effects(effects)
            require(all(effect["kind"] != "personal" for effect in effects), "PERSONAL_WRITE_REQUIRED",
                    "Personal records cannot be put by ordinary actions.")
            self._check_write_stream(entries, request, effects)
            self._check_expected(state, request, names | tracked.read_keys)
            verified_assets = self._check_assets(effects, step_assets)
            # After the idempotent lookup and the planner, before any byte is
            # appended: an unregistered v4 line would make the chain unreadable.
            _require_registered(request["action"])
            entry = self._entry(state, entries, request, effects, verified_assets)
            projection = self._commit(state, entry, report_projection=True)
            result = self._result(entry)
            if projection is not None:
                result["projection"] = projection
            return result

    @_storage_errors
    def rebind_assets(self, request_id):
        """Explicit relocation maintenance: hash every historical reference.

        Publish the verified current stat signatures in one normal chained
        transaction. Old journal bytes and learning objects are preserved.
        Nothing from a disk cache or caller-supplied asset list is trusted.
        Actual blob reads and full validation continue to hash content.
        """
        request = {"request_id": request_id, "action": "maintenance.rebind_assets",
                   "payload": {"scope": "all_historical_asset_references"},
                   "actor": {"role": "system", "source": "Journal.rebind_assets caller",
                             "text": "Explicitly verify and bind current asset metadata; no learning or permission decision."},
                   "expected": {}}
        self._validate_request(request)
        with self._lock():
            snapshots = {}
            # One pass verifies the chain, complete historical reference union,
            # bytes and exact stat snapshots. Even a retry validates current
            # storage health; it never expands or replaces the prior binding.
            state, entries, requests, sizes = self._read_locked(full_assets=True, verified_snapshots=snapshots)
            previous = requests.get(request_id)
            if previous is not None:
                require(previous["request_sha256"] == _sha(request), "REQUEST_ID_REUSED", "A request ID cannot be reused with a different maintenance request.")
                return {**self._result(previous, replayed=True), "verification": deepcopy(self.last_verification)}
            self._check_write_stream(entries, request)
            require(set(snapshots) == set(sizes), "ASSET_VERIFICATION_INCOMPLETE", "Every historical asset must have a verified current snapshot.")
            refs = [{"sha256": digest, "bytes": snapshots[digest]["bytes"]} for digest in sorted(snapshots)]
            data = {"purpose": "relocation_metadata_rebind", "instance_id": entries[0]["instance_id"],
                    "prior_revision": state["revision"], "prior_head_sha256": entries[-1]["hash"],
                    "scope": "all_historical_asset_references", "blob_refs": refs,
                    "reference_set_sha256": _sha(refs), "verified_asset_count": len(refs),
                    "verified_asset_bytes": sum(ref["bytes"] for ref in refs),
                    "content_verification": "full_sha256", "authorization_effects": False}
            effects = [{"op": "put", "kind": "asset_verification", "id": request_id, "data": data}]
            names = self._validate_effects(effects)
            self._check_expected(state, request, names)
            self._fault("after_asset_verification")
            _require_registered(request["action"])
            entry = self._entry(state, entries, request, effects, snapshots)
            projection = self._commit(state, entry, report_projection=True)
            self.last_verification.update(revision=state["revision"])
            result = {**self._result(entry), "verification": deepcopy(self.last_verification)}
            if projection is not None:
                result["projection"] = projection
            return result

    @_storage_errors
    def repair_tail(self, backup=None, apply=False):
        """Cut an incomplete last line left by an interrupted append (COV-1 B4-18, DEV13a).

        Such a line was never acknowledged: its writer received COMMIT_UNKNOWN and no projection followed, so
        removing it leaves that request uncommitted; look it up and retry it as usual. Without apply this only
        reports. With apply the whole log is first copied to a new file in `backup`, outside the instance, and
        the cut log is validated afterwards.
        """
        with self._lock():
            require(not self.log_path.is_symlink(), "UNSAFE_STORE", "Transaction log must not be a symlink.")
            require(self.log_path.is_file(), "NOT_INITIALIZED", "Initialize this instance before use.")
            raw = self.log_path.read_bytes()
            if raw.endswith(b"\n"):
                return {"ok": True, "torn": False, "changed": False}
            cut = raw.rfind(b"\n") + 1
            require(cut > 0, "JOURNAL_TORN_GENESIS", "The genesis record itself is incomplete; restore the instance from a backup.")
            dropped = raw[cut:]
            try:
                candidate = json.loads(dropped.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                candidate = None
            # Only an append interrupted mid-line leaves a fragment. A tail that parses as a whole record may be an
            # acknowledged commit that lost its line end outside this program; never cut it (DEV13a review F3).
            require(not isinstance(candidate, dict), "TAIL_COMPLETE_RECORD",
                    "The last line parses as a complete record; it may be an acknowledged commit missing its line end. Nothing was cut.")
            report = {"ok": True, "torn": True, "kept_bytes": cut, "dropped_bytes": len(dropped),
                      "dropped_sha256": hashlib.sha256(dropped).hexdigest()}
            if not apply:
                return {**report, "changed": False, "next": "repair-tail --apply --backup <directory outside the instance>"}
            require(backup is not None, "BACKUP_REQUIRED", "Name a backup directory outside the instance.")
            directory = Path(backup).absolute()
            root = self.root.resolve()
            require(not (directory.resolve() == root or directory.resolve().is_relative_to(root)),
                    "BACKUP_INSIDE_INSTANCE", "Keep the backup outside the instance.")
            directory.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            target = directory / f"{self.stream}-torn-{stamp}-{report['dropped_sha256'][:12]}.jsonl"
            with target.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            require(target.read_bytes() == raw, "BACKUP_FAILED", "The backup does not match the log; nothing was cut.")
            with self.log_path.open("r+b") as stream:
                stream.truncate(cut)
                stream.flush()
                os.fsync(stream.fileno())
            self._directory_sync(self.path)
            # Validate the kept log under the same lock; if it does not replay, put the original back (review F4).
            try:
                state, entries, _, _ = self._read_locked(full_assets=True)
            except DomainError as exc:
                with self.log_path.open("r+b") as stream:
                    stream.seek(0)
                    stream.write(raw)
                    stream.truncate()
                    stream.flush()
                    os.fsync(stream.fileno())
                self._directory_sync(self.path)
                raise DomainError("REPAIR_ABORTED", "The kept log did not validate; the original log was restored.",
                                  {"cause": exc.code, "backup": str(target)}) from exc
        return {**report, "changed": True, "backup": str(target), "revision": state["revision"],
                "head_sha256": entries[-1]["hash"]}

    @_storage_errors
    def validate(self):
        with self._lock():
            state, entries, _, verified = self._read_locked(full_assets=True)
            if self.layout.personal and self.stream == "transactions":
                from .continuity_store import verify_private
                verify_private(self, state, entries.instance_id)
            installed = {path.name for path in self.blob_path.iterdir() if path.is_file() and _SHA.fullmatch(path.name)} if self.blob_path.exists() else set()
            pending = sorted(path.name for path in self.blob_path.glob(".pending-*")) if self.blob_path.exists() else []
            return {"ok": True, "instance_id": entries[0]["instance_id"], "revision": state["revision"],
                    "transactions": len(entries), "objects": len(state["objects"]), "head_sha256": entries[-1]["hash"],
                    "referenced_blobs": len(verified), "unreferenced_blobs": sorted(installed - verified.keys()),
                    "pending_assets": pending,
                    "verification": deepcopy(self.last_verification),
                    "durability": "file fsync + atomic blob replace; directory fsync on POSIX; Windows directory persistence not portable"}

    def _put_stream(self, source):
        with self._lock():
            if action_registry.CURRENT >= 6 and self.log_path.exists() and not self._legacy_import_build():
                _, entries, _, _ = self._read_locked()
                require(entries[0]["request"]["payload"].get("stream") == self.stream,
                        "LEGACY_READ_ONLY", "Explicitly split this legacy journal before storing new assets.")
            require(not self.blob_path.is_symlink(), "UNSAFE_STORE", "Blob directory must not be a symlink.")
            self.blob_path.mkdir(exist_ok=True)
            temp = self.blob_path / (".pending-" + uuid.uuid4().hex)
            hasher = hashlib.sha256()
            count = 0
            with temp.open("xb") as target:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    target.write(chunk)
                    count += len(chunk)
                    hasher.update(chunk)
                    self._fault("asset_partial_write")
                target.flush()
                os.fsync(target.fileno())
            digest = hasher.hexdigest()
            # Re-read the complete flushed temporary file before installation.
            check = hashlib.sha256()
            checked_bytes = 0
            with temp.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    check.update(chunk)
                    checked_bytes += len(chunk)
            require(check.hexdigest() == digest and checked_bytes == count, "BLOB_WRITE_CORRUPT", "Temporary asset failed readback verification.")
            self._fault("asset_flushed")
            destination = self.blob_path / digest
            if destination.exists():
                self._verify_blob(digest, count)
                temp.unlink()
            else:
                os.replace(temp, destination)
            # Installed blobs are immutable and hard-linked into snapshots: read-only stops an in-place rewrite
            # from changing every copy at once (SAFE-1 D2). Older blobs are protected when stored again; an
            # already protected blob is left alone, because on POSIX chmod changes ctime and forces a re-hash.
            if os.access(destination, os.W_OK):
                os.chmod(destination, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
            self._directory_sync(self.blob_path)
            self._directory_sync(self.path)
            self._fault("asset_installed")
            return {"sha256": digest, "bytes": count}

    @_storage_errors
    def put_blob(self, content):
        import io
        require(isinstance(content, bytes), "INVALID_BLOB", "put_blob requires bytes.")
        return self._put_stream(io.BytesIO(content))

    @_storage_errors
    def put_file(self, path):
        path = Path(path)
        before = path.stat()
        with path.open("rb") as source:
            result = self._put_stream(source)
        after = path.stat()
        require((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
                "SOURCE_CHANGED", "Source file changed during asset installation; installed blob is unreferenced residue.")
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        final = path.stat()
        require(digest.hexdigest() == result["sha256"] and
                (after.st_size, after.st_mtime_ns) == (final.st_size, final.st_mtime_ns),
                "SOURCE_CHANGED", "Source no longer matches installed bytes; installed blob is unreferenced residue.")
        return result

    @_storage_errors
    def read_blob(self, sha256):
        with self._lock():
            content = self._verify_blob(sha256, return_bytes=True)
            self.last_verification = {"scope": "single_asset_content_hash", "sha256": sha256,
                                      "bytes": len(content), "full_asset_audit_pending": True}
            return content
