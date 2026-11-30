"""Offline, deterministic split of retained history; never an ordinary write path."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile

from t2ag_next.core.model import DomainError, key, require
from .instance_layout import (ACTION_STREAMS, MAIN_STREAM, SIDE_STREAMS, historical_effect_stream,
                              organize, registered_stream_paths, resolve)
from .journal import Journal, _Replay, _canonical, _parse_line, _sha

SCHEMA = "t2ag.split-manifest.v1"
STREAM_SCHEMA = "t2ag.streams.v1"
ARCHIVE = "legacy-transactions.jsonl"
STATE_STREAMS = ("transactions", "governance")


def _bytes_sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _write(path, raw):
    with path.open("xb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())


def _replay(store, raw):
    require(bool(raw) and raw.endswith(b"\n"), "JOURNAL_TORN", "A complete retained journal is required.")
    context = _Replay({"revision": 0, "objects": {}}, {}, None, None, {}, 1, 0)
    entries = []
    for number, line in enumerate(raw.splitlines()):
        entry = _parse_line(line, number)
        store._replay_entry(context, number, entry)
        entries.append(entry)
    store._inspect_assets(context.requirements, True)
    return context.state, entries, context


def _blob_inventory(store):
    rows = []
    if store.blob_path.exists():
        for path in sorted(store.blob_path.iterdir(), key=lambda item: item.name):
            require(path.is_file() and not path.is_symlink(), "UNSAFE_STORE", "Blobs must be regular content files.")
            require(len(path.name) == 64 and all(c in "0123456789abcdef" for c in path.name),
                    "INVALID_BLOB_REF", "Unknown file in the content-addressed blob directory.")
            raw = path.read_bytes()
            require(_bytes_sha(raw) == path.name, "BLOB_CORRUPT", "Retained blob bytes differ from their identity.")
            rows.append({"sha256": path.name, "bytes": len(raw)})
    return rows


def _empty_stream(action):
    # These are pre-v4 governance names. Every other no-effect historical
    # receipt explicitly stays in the main history, including retired imports.
    old_governance = {"issue.open", "issue.recur", "issue.resolve", "rule.register",
                      "rule.retire", "rule.use", "history.record", "campaign.create", "campaign.observe"}
    if action in old_governance:
        return "governance"
    return ACTION_STREAMS.get(action, "transactions")


def _plan(store, raw, original_state, entries, blobs):
    owners = {name: historical_effect_stream(entity) for name, entity in sorted(original_state["objects"].items())}
    next_sequence = {name: 1 for name in STATE_STREAMS}
    versions, rows, parts = {}, [], {name: [] for name in STATE_STREAMS}
    for original in entries:
        number = original["sequence"]
        grouped = {name: [] for name in STATE_STREAMS}
        for effect in original["effects"]:
            grouped[owners[key(effect["kind"], effect["id"])]].append(deepcopy(effect))
        streams = list(STATE_STREAMS) if number == 0 else [name for name in STATE_STREAMS if grouped[name]]
        if not streams:
            stream = _empty_stream(original["request"]["action"])
            require(stream in STATE_STREAMS, "STREAM_MISMATCH", "Historical receipt has no state stream.")
            streams = [stream]
        row = {"old_sequence": number, "old_hash": original["hash"],
               "request_id": original["request"]["request_id"], "targets": []}
        for stream in streams:
            sequence = 0 if number == 0 else next_sequence[stream]
            if number:
                next_sequence[stream] += 1
            expected, removed = {}, {}
            for name, old_version in original["request"]["expected"].items():
                if owners[name] != stream:
                    removed[name] = old_version
                else:
                    require((name, old_version) in versions, "JOURNAL_CORRUPT", "Missing prior local version mapping.")
                    expected[name] = versions[(name, old_version)]
            target = {"stream": stream, "sequence": sequence, "expected": expected, "removed_expected": removed}
            row["targets"].append(target)
            parts[stream].append((original, grouped[stream], target))
            for effect in grouped[stream]:
                versions[(key(effect["kind"], effect["id"]), number)] = sequence
        rows.append(row)
    return {"policy": "t2ag.effect-stream-split.v1", "instance_id": entries[0]["instance_id"],
            "legacy": {"file": ARCHIVE, "sha256": _bytes_sha(raw), "bytes": len(raw),
                       "head_hash": entries[-1]["hash"], "revision": entries[-1]["sequence"]},
            "object_streams": owners, "transactions": rows,
            "object_versions": {name: {"old": entity["version"], "stream": owners[name],
                                      "new": versions[(name, entity["version"])]}
                                for name, entity in sorted(original_state["objects"].items())},
            "blobs": blobs}, parts


def _build(store, raw, retained_blobs=None):
    original_state, entries, original_context = _replay(store, raw)
    current_blobs = _blob_inventory(store)
    blobs = current_blobs if retained_blobs is None else retained_blobs
    require(all(row in current_blobs for row in blobs), "JOURNAL_CORRUPT", "A retained blob is missing or changed.")
    plan, parts = _plan(store, raw, original_state, entries, blobs)
    commitment = _sha(plan)
    streams, output = {}, {"streams": {}, "forward": [], "reverse": {}}
    for name in STATE_STREAMS:
        records = []
        for original, effects, target in parts[name]:
            entry = deepcopy(original)
            entry["sequence"], entry["effects"] = target["sequence"], effects
            entry["prev_hash"] = records[-1]["hash"] if records else None
            entry["request"]["expected"] = target["expected"]
            if entry["sequence"] == 0:
                entry["request"]["payload"].update(stream=name, split_from_head_hash=plan["legacy"]["head_hash"],
                    split_from_revision=plan["legacy"]["revision"], split_manifest_sha256=commitment)
                if name != "transactions":
                    entry["request"]["payload"]["profile"] = None
            else:
                entry["request"]["split_origin"] = {"sequence": original["sequence"], "hash": original["hash"],
                    "request_sha256": original["request_sha256"], "effects_sha256": _sha(original["effects"]),
                    "written_objects": [key(effect["kind"], effect["id"]) for effect in original["effects"]]}
            entry["request_sha256"] = _sha(entry["request"])
            if "assets" in entry:
                references = {ref["sha256"] for effect in effects for ref in store._blob_refs(effect["data"])}
                entry["assets"] = [asset for asset in entry["assets"] if asset["sha256"] in references]
            entry["hash"] = _sha({field: value for field, value in entry.items() if field != "hash"})
            records.append(entry)
            mapping = {"old_sequence": original["sequence"], "old_hash": original["hash"],
                       "stream": name, "sequence": entry["sequence"], "hash": entry["hash"]}
            output["forward"].append(mapping)
            output["reverse"][name + "/" + str(entry["sequence"])] = mapping
        content = b"".join(_canonical(entry) + b"\n" for entry in records)
        _replay(store, content)
        streams[name] = content
        output["streams"][name] = {"bytes": len(content), "sha256": _bytes_sha(content),
                                  "revision": records[-1]["sequence"], "head_hash": records[-1]["hash"]}
    output["forward"].sort(key=lambda item: (item["old_sequence"], item["stream"]))
    manifest = {"schema": SCHEMA, "plan": plan, "output": output}
    proof = _equivalence(store, original_state, original_context, streams, manifest)
    return streams, manifest, proof


def _equivalence(store, original_state, original_context, streams, manifest):
    merged, reference_union = {}, set()
    for stream, raw in streams.items():
        state, _, context = _replay(store, raw)
        require(not set(merged) & set(state["objects"]), "JOURNAL_CORRUPT", "Object identities overlap streams.")
        merged.update(state["objects"])
        reference_union.update(context.requirements)
    require(set(merged) == set(original_state["objects"]), "JOURNAL_CORRUPT", "Split object identity set differs.")
    for name, original in original_state["objects"].items():
        actual = merged[name]
        require(_canonical(actual["data"]) == _canonical(original["data"]), "JOURNAL_CORRUPT",
                f"Split business bytes differ: {name}")
        require(actual["version"] == manifest["plan"]["object_versions"][name]["new"],
                "JOURNAL_CORRUPT", f"Split object version differs: {name}")
    require(reference_union == set(original_context.requirements), "JOURNAL_CORRUPT", "Historical blob references differ.")
    current_blobs = _blob_inventory(store)
    require(all(row in current_blobs for row in manifest["plan"]["blobs"]), "JOURNAL_CORRUPT", "Retained blob inventory differs.")
    return {"ok": True, "object_count": len(merged), "canonical_data_equal": len(merged),
            "version_mappings_equal": len(merged), "blob_count": len(manifest["plan"]["blobs"]),
            "historical_blob_references": len(reference_union), "differences": 0,
            "split_manifest_sha256": _sha(manifest["plan"])}


def split_instance(instance, *, apply=False):
    """Prepare and verify first; publish only under the one instance lock."""
    store = Journal(instance)
    with store._lock():
        if (store.path / "split-manifest.json").exists():
            return {**_verify_locked(store), "changed": False}
        state, entries, _, _ = store._read_locked(full_assets=True)
        require("stream" not in entries[0]["request"]["payload"], "STREAM_MISMATCH",
                "Only a legacy single chain can be split.")
        require(not (store.path / "streams.json").exists()
                and not any((store.path / name).exists() for name in
                            (ARCHIVE, "governance.jsonl", "telemetry.jsonl")),
                "INSTANCE_LAYOUT_AMBIGUOUS", "Split destinations must be unused.")
        raw = store.log_path.read_bytes()
        streams, manifest, proof = _build(store, raw)
        if not apply:
            return {**proof, "changed": False, "dry_run": True, "manifest": manifest}
        marker = {"schema": STREAM_SCHEMA, "enabled": ["transactions", "governance", "telemetry"]}
        with tempfile.TemporaryDirectory(prefix=".split-", dir=store.path) as temporary:
            stage = Path(temporary)
            files = {ARCHIVE: raw, "transactions.jsonl": streams["transactions"],
                     "governance.jsonl": streams["governance"], "telemetry.jsonl": b"",
                     "split-manifest.json": _canonical(manifest) + b"\n",
                     "streams.json": _canonical(marker) + b"\n"}
            for name, content in files.items():
                _write(stage / name, content)
            store._directory_sync(stage)
            published = []
            try:
                # Marker is last; cooperating readers cannot see a partial split.
                for name in files:
                    os.replace(stage / name, store.path / name)
                    published.append(name)
                store._directory_sync(store.path)
            except BaseException:
                restore = stage / "restore-original.jsonl"
                _write(restore, raw)
                os.replace(restore, store.log_path)
                for name in reversed(published):
                    if name != "transactions.jsonl":
                        (store.path / name).unlink()
                store._directory_sync(store.path)
                raise
        return {**proof, "changed": True, "dry_run": False,
                "legacy_sha256": manifest["plan"]["legacy"]["sha256"],
                "manifest_file_sha256": _bytes_sha(files["split-manifest.json"])}


def _verify_locked(store):
    manifest = json.loads((store.path / "split-manifest.json").read_bytes())
    require(manifest.get("schema") == SCHEMA, "JOURNAL_CORRUPT", "Unsupported split proof.")
    raw = (store.path / ARCHIVE).read_bytes()
    streams, expected, proof = _build(store, raw, manifest["plan"]["blobs"])
    require(manifest == expected, "JOURNAL_CORRUPT", "Split manifest differs from deterministic reconstruction.")
    for name, prefix in streams.items():
        actual = (store.path / (name + ".jsonl")).read_bytes()
        require(actual.startswith(prefix), "JOURNAL_CORRUPT", "A split history prefix differs from its proof.")
        _replay(store, actual)
    registered_stream_paths(store.root)
    return {**proof, "legacy_sha256": _bytes_sha(raw),
            "manifest_file_sha256": _bytes_sha((store.path / "split-manifest.json").read_bytes())}


def verify_split(instance):
    store = Journal(instance)
    with store._lock():
        return _verify_locked(store)


def initialize_instance(instance, profile=None):
    """Initialize single streams, then publish the enabled inventory last.

    The low-level primitive remains usable by itself. An existing legacy chain
    is never upgraded here; the caller must choose the offline split operation.
    """
    store = Journal(instance)
    with store._lock():
        state = store._initialize_locked(profile)
        _, entries, _, _ = store._read_locked()
        require(entries[0]["request"]["payload"].get("stream") == "transactions",
                "LEGACY_READ_ONLY", "Use explicit migration for an existing legacy instance.")
        identity = entries[0]["instance_id"]
        Journal(instance, stream="governance")._initialize_locked(instance_id=identity)
        telemetry = store.path / "telemetry.jsonl"
        if not telemetry.exists():
            _write(telemetry, b"")
        marker = store.path / "streams.json"
        content = _canonical({"schema": STREAM_SCHEMA, "enabled": ["transactions", "governance", "telemetry"]}) + b"\n"
        if marker.exists():
            require(marker.read_bytes() == content, "INSTANCE_LAYOUT_INVALID", "Different enabled stream inventory.")
        else:
            _write(marker, content)
        store._directory_sync(store.path)
    return state
