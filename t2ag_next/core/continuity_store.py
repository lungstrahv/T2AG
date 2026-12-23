"""Erasable records owned by the existing student, under the instance lock.

Only an opaque reference, version, request fingerprint and deletion fact enter
the learning journal. Neither the incoming actor/utterance nor the planner's
result may reach an ordinary event, checkpoint, receipt or shared blob.

Publish a checked file *before* appending its reference. A deletion reverses
that order: commit the tombstone first, then remove and verify all controlled
copies. An interrupted removal is pending, never permission to use an old
file. Recovery follows the current journal only, never a backup's decisions.
The supported local backup is co-managed with the record so it can be erased.
External copies, host transcripts and original activity facts are separate.
"""
from collections.abc import Mapping
from copy import deepcopy
import hashlib
import os
import re
import uuid

from .instance_layout import _plain, protect_personal_layout
from .journal import Journal, _canonical, _require_registered, _sha, _storage_errors
from .model import DomainError, parse_json, put, require, require_student


_ID = re.compile(r"[0-9a-f]{32}")
_FILE = re.compile(r"(?:[0-9a-f]{64}\.(?:body|backup)|\.[0-9a-f]{32}\.tmp)")
_OPS = ("save", "pause", "resume", "end", "revoke", "delete")


def _directory(store, identity):
    require(isinstance(identity, str) and _ID.fullmatch(identity),
            "PERSONAL_ID", "Use an opaque lowercase 32-digit hexadecimal identity.")
    return _plain(store.path / "personal" / identity)


def _file(directory, name):
    require(_FILE.fullmatch(name), "PERSONAL_STORAGE", "Unexpected private storage name.")
    path = _plain(directory / name)
    if path.exists():
        require(path.is_file() and path.stat().st_nlink == 1, "PERSONAL_STORAGE",
                "Private files must be regular files without extra links.")
    return path


def _write(store, directory, name, content):
    target = _file(directory, name)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = _file(directory, "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        require(temporary.read_bytes() == content, "PERSONAL_STORAGE", "Private file readback failed.")
        os.replace(temporary, target)
        store._directory_sync(directory)
        store._directory_sync(directory.parent)
        store._directory_sync(store.path)
    finally:
        temporary.unlink(missing_ok=True)


def _load(store, instance_id, row, suffix=".body"):
    ref = row["data"]["ref"]
    path = _file(_directory(store, row["id"]), ref + suffix)
    require(path.exists(), "PERSONAL_FILE_MISSING", "Recover the current file from its controlled backup.")
    content = path.read_bytes()
    require(hashlib.sha256(content).hexdigest() == ref, "PERSONAL_INTEGRITY",
            "Personal content does not match the current journal reference.")
    body = parse_json(content)
    require(body["instance_id"] == instance_id and body["id"] == row["id"]
            and body["version"] == row["version"]
            and _sha([body["id"], body["data"]["type"]]) == row["data"]["selector"],
            "PERSONAL_INTEGRITY", "Wrong instance, record or version.")
    return content, body["data"]


def _references(state):
    return {row["id"]: row for row in state["objects"].values()
            if row["kind"] == "personal" and not row["data"].get("deleted")}


class _Records(Mapping):
    """Authorized consumers choose an id before its private content is opened."""

    def __init__(self, store, state, instance_id):
        self.instance_id = instance_id
        self._store = store
        self._rows = _references(state)

    def _active(self):
        require(self._store._active_lock_identity is not None, "SNAPSHOT_LOCK_REQUIRED",
                "Personal records are only available within this locked call.")

    def __getitem__(self, identity):
        self._active()
        row = self._rows[identity]
        _, data = _load(self._store, self.instance_id, row)
        return {"id": identity, "version": row["version"], "data": data}

    def __contains__(self, identity):
        self._active()
        return identity in self._rows

    def __iter__(self):
        self._active()
        return iter(self._rows)

    def __len__(self):
        self._active()
        return len(self._rows)

    def version(self, identity):
        self._active()
        row = self._rows.get(identity)
        return row["version"] if row else None

    def ids_of_type(self, kind):
        self._active()
        return tuple(identity for identity, row in self._rows.items()
                     if row["data"]["selector"] == _sha([identity, kind]))


@_storage_errors
def read_private(instance, reader):
    """Run a query against one locked live snapshot. No private projection."""
    store = Journal(instance)
    with store._lock():
        state, entries, _, _ = store._read_locked()
        return reader(state, _Records(store, state, entries.instance_id))


def _prune(store, identity, keep=None):
    """Remove obsolete bodies, backups and interrupted writes for one id."""
    directory = _directory(store, identity)
    if directory.exists():
        retained = {keep + ".body", keep + ".backup"} if keep else set()
        for path in directory.iterdir():
            if path.name not in retained:
                _file(directory, path.name).unlink()
        if keep:
            store._directory_sync(directory)
        else:
            directory.rmdir()
            store._directory_sync(directory.parent)
    if not keep:
        require(not os.path.lexists(directory), "PERSONAL_ERASURE_PENDING",
                "Removal of all controlled copies has not been verified.")


def _finish(store, entry, *, replayed, current):
    effect = entry["effects"][0]
    identity, revision = effect["id"], entry["sequence"]
    result = {"ok": True, "persistence": "committed", "request_id": entry["request"]["request_id"],
              "id": identity, "revision": revision, "version": revision, "replayed": replayed,
              "deleted": False}
    # An earlier receipt must never prune a later version or re-create a file.
    if current["version"] != revision:
        del result["deleted"]
        result.update(current=False, superseded=True, current_version=current["version"])
        return result
    erase = effect["data"].get("deleted", False)
    try:
        _prune(store, identity, effect["data"].get("ref"))
    except (DomainError, OSError):
        result.update(ok=False, retry="Retry this identical request to finish cleanup.")
        result["erasure" if erase else "cleanup"] = {"status": "pending"}
    else:
        if erase:
            result.update(deleted=True, erasure={"status": "complete", "scope": "managed_personal_files",
                                                "external_copies_included": False})
    return result


def _validate(store, request):
    require(isinstance(request, dict) and request.get("action") == "personal.change"
            and set(request) == {"action", "actor", "request_id", "payload", "expected"}
            and isinstance(request["request_id"], str) and _ID.fullmatch(request["request_id"])
            and isinstance(request["payload"], dict) and request["payload"].get("op") in _OPS,
            "PERSONAL_REQUEST", "Use a personal change with an opaque request id and operation.")
    require_student(request)
    identity = request["payload"].get("id")
    _directory(store, identity)
    name = "personal/" + identity
    expected = request["expected"]
    require(isinstance(expected, dict) and name in expected, "VERSION_REQUIRED",
            "Give the current personal version, or null for first creation.")
    checked = dict(expected)
    if checked[name] is None:
        del checked[name]
    store._validate_request({**request, "expected": checked})
    return identity, name, checked


@_storage_errors
def change_private(instance, request, planner):
    """Plan, publish an opaque reference, then remove superseded content."""
    store = Journal(instance)
    request = deepcopy(request)
    identity, name, checked = _validate(store, request)
    signature = _sha(request)
    with store._lock():
        state, entries, requests, _ = store._read_locked()
        previous = requests.get(request["request_id"])
        if previous is not None:
            require(previous["request"]["action"] == "personal.change"
                    and previous["request"]["payload"]["fingerprint"] == signature,
                    "REQUEST_ID_REUSED", "A request id cannot name different changes.")
            return _finish(store, previous, replayed=True, current=state["objects"][name])
        require("student/current" in state["objects"], "STUDENT_REQUIRED",
                "Identify the existing student before making a personal decision.")
        current = state["objects"].get(name)
        require(not current or not current["data"].get("deleted"), "PERSONAL_DELETED",
                "A deleted identity cannot be reused.")
        require((current is None) == (name not in checked), "STALE_VERSION",
                "The personal version no longer matches.")
        require(current is not None or request["payload"]["op"] == "save", "PERSONAL_NOT_FOUND",
                "Create the item before making this change.")
        store._check_expected(state, {"expected": checked})
        _require_registered("personal.change")
        # Expected versions of external premises were checked above. Recording
        # their names here would permanently associate them with the student.
        event = {"action": "personal.change", "request_id": request["request_id"],
                 "actor": {"role": "student", "source": "personal", "text": "Private student decision."},
                 "expected": {name: checked[name]} if name in checked else {},
                 "payload": {"fingerprint": signature}}
        store._check_write_stream(entries, event)
        planned = deepcopy(state)
        data = planner(planned, deepcopy(request), _Records(store, state, entries.instance_id))
        require(_canonical(planned) == _canonical(state), "PLANNER_MUTATED_STATE",
                "A personal planner must return a record without changing its inputs.")
        if request["payload"]["op"] == "delete":
            require(data is None, "PERSONAL_DELETE", "A deletion must not retain a body.")
            reference = {"deleted": True}
        else:
            require(isinstance(data, dict) and isinstance(data.get("type"), str) and data["type"],
                    "PERSONAL_DATA", "A personal change needs a typed private record.")
            content = _canonical({"id": identity, "instance_id": entries.instance_id,
                                  "version": state["revision"] + 1, "nonce": uuid.uuid4().hex, "data": data})
            reference = {"ref": hashlib.sha256(content).hexdigest(), "selector": _sha([identity, data["type"]])}
        effects = [put("personal", identity, reference)]
        store._check_write_stream(entries, event, effects)
        protect_personal_layout(store)
        entry = store._entry(state, entries, event, effects, {})
        if data is not None:
            _write(store, _directory(store, identity), reference["ref"] + ".body", content)
        try:
            projection = store._commit(state, entry, report_projection=True)
        except DomainError as error:
            # Never remove bytes needed by a possibly published transaction.
            # Unknown publication is resolved by replay and recover_private.
            if error.code == "COMMIT_NOT_PUBLISHED" and data is not None:
                _prune(store, identity, current["data"]["ref"] if current else None)
            raise
        result = _finish(store, entry, replayed=False, current=state["objects"][name])
        if projection is not None:
            result["projection"] = projection
        return result


def _folders(store):
    root = _plain(store.path / "personal")
    return {path.name: _directory(store, path.name) for path in root.iterdir()} if root.exists() else {}


def verify_private(store, state, instance_id):
    """Full audit for validation and installation, never an ordinary query."""
    rows = _references(state)
    folders = _folders(store)
    require(set(folders) <= set(rows), "PERSONAL_ERASURE_PENDING",
            "Run personal recovery to remove obsolete private files.")
    for identity, row in rows.items():
        _load(store, instance_id, row)
        ref = row["data"]["ref"]
        names = {path.name for path in folders[identity].iterdir()}
        require(names <= {ref + ".body", ref + ".backup"}, "PERSONAL_ERASURE_PENDING",
                "Run personal recovery to remove obsolete private versions.")
        if ref + ".backup" in names:
            _load(store, instance_id, row, ".backup")


@_storage_errors
def backup_private(instance):
    """Create a locally controlled recovery copy of each current body."""
    store = Journal(instance)
    with store._lock():
        state, entries, _, _ = store._read_locked(full_assets=True)
        rows = _references(state)
        for identity, row in rows.items():
            content, _ = _load(store, entries.instance_id, row)
            _write(store, _directory(store, identity), row["data"]["ref"] + ".backup", content)
        verify_private(store, state, entries.instance_id)
        return {"ok": True, "revision": state["revision"], "backed_up": len(rows)}


@_storage_errors
def recover_private(instance, *, restore=False):
    """Finish interrupted cleanup. Optionally restore matching current files."""
    store = Journal(instance)
    with store._lock():
        state, entries, _, _ = store._read_locked(full_assets=True)
        rows = _references(state)
        for identity in _folders(store):
            _prune(store, identity, rows[identity]["data"]["ref"] if identity in rows else None)
        restored = 0
        if restore:
            for identity, row in rows.items():
                try:
                    _load(store, entries.instance_id, row)
                except DomainError as error:
                    if error.code not in {"PERSONAL_FILE_MISSING", "PERSONAL_INTEGRITY"}:
                        raise
                    content, _ = _load(store, entries.instance_id, row, ".backup")
                    _write(store, _directory(store, identity), row["data"]["ref"] + ".body", content)
                    restored += 1
        verify_private(store, state, entries.instance_id)
        return {"ok": True, "revision": state["revision"], "restored": restored}


def restore_private(instance):
    """Restore only lost content still named by the latest verified journal."""
    return recover_private(instance, restore=True)
