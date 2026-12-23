"""Installation compatibility and in-place publication under the journal lock."""

from collections.abc import Mapping
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
from types import MappingProxyType

from t2ag_next import action_registry
from t2ag_next.core.journal import Journal, _FORMAT_ORDER
from t2ag_next.core.model import DomainError, parse_json, require


_SHA = re.compile(r"[0-9a-f]{64}\Z")


def _is_sha(value):
    return isinstance(value, str) and bool(_SHA.fullmatch(value))


@dataclass(frozen=True)
class RuntimeProfile:
    """Capabilities independently extracted from a verified runtime's code."""

    content_sha256: str
    current_rules: int
    rules_digests: Mapping[int, str]
    formats: Mapping[str, int]
    checker_version: int
    write_format: str

    def __post_init__(self):
        require(_is_sha(self.content_sha256) and type(self.current_rules) is int
                and self.current_rules > 0 and type(self.checker_version) is int
                and self.checker_version > 0 and isinstance(self.rules_digests, Mapping)
                and isinstance(self.formats, Mapping) and isinstance(self.write_format, str),
                "INSTALLATION_PROFILE", "A runtime needs verified journal capabilities.")
        require(self.current_rules in self.rules_digests
                and all(type(rules) is int and rules > 0 and _is_sha(sha)
                        for rules, sha in self.rules_digests.items())
                and self.write_format in self.formats
                and all(isinstance(name, str) and type(rank) is int and rank > 0
                        for name, rank in self.formats.items())
                and len(set(self.formats.values())) == len(self.formats),
                "INSTALLATION_PROFILE", "A runtime needs valid rule digests and format ranks.")
        object.__setattr__(self, "rules_digests", MappingProxyType(dict(self.rules_digests)))
        object.__setattr__(self, "formats", MappingProxyType(dict(self.formats)))


def _verify_hotfix(snapshot, candidate, current, reason, evidence):
    require(isinstance(reason, str) and bool(reason.strip()),
            "ACTIVE_SESSION_INSTALL_BLOCKED", "End all active sessions or supply a verified same-rules hotfix.")
    require(current is not None and candidate.current_rules == current.current_rules,
            "INSTALLATION_HOTFIX_RULES", "An active session requires the same verified write rules.")
    require(candidate.formats == current.formats and candidate.write_format == current.write_format
            and candidate.checker_version == current.checker_version
            and candidate.rules_digests == current.rules_digests,
            "INSTALLATION_HOTFIX_STORAGE", "An active session requires the same storage and checker profile.")
    # Evidence is a maintenance rehearsal receipt supplied by the trusted host.
    # The guard verifies its binding, including each successful resume comparison.
    required = {key: snapshot[key] for key in ("instance_id", "revision", "head_sha256", "log_sha256")}
    required.update({
        "candidate_content_sha256": candidate.content_sha256,
        "current_content_sha256": current.content_sha256,
        "current_rules": current.current_rules,
        "candidate_replayed_log_sha256": snapshot["log_sha256"],
        "candidate_replayed_head_sha256": snapshot["head_sha256"],
    })
    require(isinstance(evidence, Mapping) and all(evidence.get(key) == value for key, value in required.items()),
            "INSTALLATION_HOTFIX_EVIDENCE", "Rehearse the candidate on the exact current instance snapshot.")
    sessions = evidence.get("active_sessions")
    require(isinstance(sessions, (list, tuple)) and len(sessions) == len(snapshot["active_sessions"]),
            "INSTALLATION_HOTFIX_EVIDENCE", "Rehearse every active session.")
    for actual, proof in zip(snapshot["active_sessions"], sessions):
        require(isinstance(proof, Mapping) and all(proof.get(key) == value for key, value in actual.items())
                and actual["course_id"] and actual["activity_id"]
                and _is_sha(proof.get("current_resume_sha256"))
                and proof.get("candidate_resume_sha256") == proof["current_resume_sha256"],
                "INSTALLATION_HOTFIX_EVIDENCE", "The rehearsal must preserve each active session's resume and next action.")


def _verify_compatible_return(snapshot, candidate, current, reason, evidence):
    """A trusted maintenance caller rehearses both binaries on this exact head."""
    required = {"instance_id": snapshot["instance_id"],
                "current_content_sha256": current.content_sha256,
                "candidate_content_sha256": candidate.content_sha256,
                "candidate_replayed_head_sha256": snapshot["head_sha256"],
                "candidate_streams": {name: row["log_sha256"] for name, row in snapshot["streams"].items()}}
    if current.current_rules == 10:
        # Bind a zero-write return to the original pair, including independent
        # governance and telemetry changes that do not advance the learning head.
        required.update(pre_upgrade_content_sha256=candidate.content_sha256,
                        pre_upgrade_streams=required["candidate_streams"])
    require(isinstance(reason, str) and reason.strip() and isinstance(evidence, Mapping)
            and all(evidence.get(k) == v for k, v in required.items())
            and _is_sha(evidence.get("current_resume_sha256"))
            and evidence.get("candidate_resume_sha256") == evidence["current_resume_sha256"],
            "INSTALLATION_INCOMPATIBLE",
            f"Returning to rules{candidate.current_rules} needs a maintenance reason and verified continuation evidence.")


@contextmanager
def guard_reuse(instance, *, expected_instance_id, language, candidate, current=None,
                maintenance_reason=None, compatibility=None):
    """Keep an existing instance locked through the caller's publication step."""
    require(language in ("zh", "en"), "LANGUAGE_REQUIRED", "Choose zh or en.")
    require(isinstance(candidate, RuntimeProfile) and (current is None or isinstance(current, RuntimeProfile)),
            "INSTALLATION_PROFILE", "Installation requires verified runtime capabilities.")
    with Journal(instance).inspect_for_install() as snapshot:
        require(expected_instance_id is None or expected_instance_id == snapshot["instance_id"],
                "INSTANCE_IDENTITY", "The installation points to a different instance.")
        require(snapshot["language"] is None or snapshot["language"] == language,
                "LANGUAGE_CONFLICT", "Upgrade retains the chosen learner language.")
        if snapshot["active_sessions"]:
            _verify_hotfix(snapshot, candidate, current, maintenance_reason, compatibility)
        from t2ag_next.core.instance_layout import registered_stream_paths, resolve
        streams = {}
        for name, path in registered_stream_paths(instance).items():
            row = {"log_sha256": hashlib.sha256(_plain(path).read_bytes()).hexdigest()}
            if name == "transactions":
                row.update(rules_floor=snapshot["rules_floor"], format_floor=snapshot["format_floor"],
                           revision=snapshot["revision"], head_sha256=snapshot["head_sha256"])
            elif name != "telemetry":
                side = Journal(instance, stream=name)
                _, entries, _, _ = side._read_locked(full_assets=True)
                require(entries.instance_id == snapshot["instance_id"], "INSTANCE_IDENTITY",
                        "A side stream belongs to another instance.")
                row.update(rules_floor=side._commit_basis["rules_floor"], format_floor=side._commit_basis["format_floor"],
                           revision=entries[-1]["sequence"], head_sha256=entries.head_hash)
            streams[name] = row
        snapshot["streams"] = streams
        layout = resolve(instance)
        snapshot["personal_layout"] = layout.personal
        snapshot["rules10_layout"] = layout.rules10
        rules_floor = max(row.get("rules_floor", 0) for row in streams.values())
        format_floor = max(row.get("format_floor", 1) for row in streams.values())
        # Check every preceding historical registry version conservatively. The
        # v4 floor alone cannot say which earlier rules wrote records.
        historical = {rules: sha for rules, sha in action_registry.ALLOWED_DIGEST.items() if rules <= rules_floor}
        historical_formats = {name: rank for name, rank in _FORMAT_ORDER.items() if rank <= format_floor}
        required_rules = max(rules_floor, 10 if layout.rules10 else 9 if layout.personal else 0)
        required_format = format_floor
        required_checker = snapshot["checker_version"] if current is None else current.checker_version
        # Only unused capabilities can be dropped. The rules9 binary could
        # continue writing rules8. A rules10 return requires no new writes.
        unused = (current is not None and not snapshot["active_sessions"]
                  and (current.current_rules, candidate.current_rules, required_rules)
                  in {(9, 8, 8), (10, 9, 8), (10, 9, 9)}
                  and current.rules_digests.get(current.current_rules) == action_registry.ALLOWED_DIGEST[current.current_rules])
        if unused:
            _verify_compatible_return(snapshot, candidate, current, maintenance_reason, compatibility)
        if current is not None:
            if not unused:
                required_rules = max(required_rules, current.current_rules)
            required_format = max(required_format, current.formats[current.write_format])
        require(candidate.current_rules >= required_rules
                and all(candidate.rules_digests.get(rules) == sha for rules, sha in historical.items())
                and all(candidate.formats.get(name) == rank for name, rank in historical_formats.items())
                and candidate.formats[candidate.write_format] >= required_format
                and candidate.checker_version >= required_checker
                and (current is None or (
                    all(candidate.rules_digests.get(rules) == sha for rules, sha in current.rules_digests.items()
                        if not (unused and rules == current.current_rules))
                    and all(candidate.formats.get(name) == rank for name, rank in current.formats.items())
                )),
                "INSTALLATION_INCOMPATIBLE", "The candidate cannot continue the verified rules or storage history.")
        yield snapshot


def _plain(path):
    path = Path(os.path.abspath(path))
    for component in (path, *path.parents):
        if os.path.lexists(component):
            info = component.lstat()
            require(not component.is_symlink() and not (getattr(info, "st_file_attributes", 0) & 0x400),
                    "UNSAFE_DESTINATION", "Installation paths cannot traverse links or reparse points.")
    return path


def _disjoint(*paths):
    for index, first in enumerate(paths):
        for second in paths[index + 1:]:
            require(first != second and first not in second.parents and second not in first.parents,
                    "UPGRADE_OVERLAP", "Current runtime, candidate, backup and instance must be separate.")


def _read_installation(root, profile):
    require(root.is_dir(), "INSTALLATION_PROFILE", "An existing runtime directory is required.")
    path = _plain(root / "installation.json")
    require(path.is_file(), "INSTALLATION_PROFILE", "The runtime has no installation metadata.")
    raw = path.read_bytes()
    metadata = parse_json(raw)
    require(isinstance(metadata, dict) and metadata.get("language") in ("zh", "en")
            and metadata.get("content_sha256") == profile.content_sha256
            and _is_sha(metadata.get("package_sha256")) and isinstance(metadata.get("version"), str),
            "INSTALLATION_PROFILE", "Installation metadata does not identify the verified runtime.")
    location = metadata.get("instance_path", "instance")
    require(isinstance(location, str) and bool(location) and "\0" not in location,
            "INSTALLATION_PROFILE", "Installation metadata needs a valid instance path.")
    return raw, metadata, _plain(root / location)


def _verify_files(root, files, profile, *, staged):
    require(isinstance(files, Mapping) and "t2ag_next/__init__.py" in files,
            "INSTALLATION_INVENTORY", "The runtime needs the verified file manifest.")
    expected = set()
    for name, record in files.items():
        require(isinstance(name, str) and "\\" not in name and ":" not in name
                and all(part not in ("", ".", "..") for part in name.split("/"))
                and name != "installation.json",
                "INSTALLATION_INVENTORY", "The runtime manifest contains an invalid path.")
        relative = PurePosixPath(name)
        path = _plain(root.joinpath(*relative.parts))
        require(path.is_file() and isinstance(record, dict)
                and set(record) == {"bytes", "sha256"}
                and type(record["bytes"]) is int and _is_sha(record["sha256"]),
                "INSTALLATION_INVENTORY", f"The runtime file or manifest record is missing: {name}")
        data = path.read_bytes()
        require(len(data) == record["bytes"] and hashlib.sha256(data).hexdigest() == record["sha256"],
                "INSTALLATION_INVENTORY", f"The runtime file has changed: {name}")
        expected.add(name)
    encoded = json.dumps(dict(files), sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode()
    require(hashlib.sha256(encoded).hexdigest() == profile.content_sha256,
            "INSTALLATION_INVENTORY", "Runtime files do not match the verified content identity.")
    if staged:
        actual = set()
        for parent, directories, filenames in os.walk(root, followlinks=False):
            for name in directories:
                _plain(Path(parent) / name)
            for name in filenames:
                path = _plain(Path(parent) / name)
                actual.add(path.relative_to(root).as_posix())
        require(actual == expected | {"installation.json"}, "INSTALLATION_INVENTORY",
                "The staged runtime contains unverified files.")


def _check_live_log(instance, snapshot):
    # An outer guard owns the writer lock. Resolve the physical layout through
    # Journal without calling another public reader that would re-acquire it.
    from t2ag_next.core.instance_layout import registered_stream_paths, resolve
    paths = registered_stream_paths(instance)
    streams = snapshot.get("streams", {"transactions": {"log_sha256": snapshot["log_sha256"]}})
    require(set(paths) == set(streams), "INSTALLATION_INSTANCE_CHANGED", "Enabled streams changed during publication.")
    require(all(path.is_file() and hashlib.sha256(_plain(path).read_bytes()).hexdigest() == streams[name]["log_sha256"]
                for name, path in paths.items()),
            "INSTALLATION_INSTANCE_CHANGED", "An instance stream changed during protected publication.")
    layout = resolve(instance)
    require(layout.personal == snapshot["personal_layout"] and layout.rules10 == snapshot["rules10_layout"],
            "INSTALLATION_INSTANCE_CHANGED", "The protected layout changed.")
    if layout.personal:
        from t2ag_next.core.continuity_store import verify_private
        store = Journal(instance)
        state, entries, _, _ = store._read_locked(full_assets=True)
        verify_private(store, state, entries.instance_id)


def switch_installation(current_installation, staged_candidate, backup, *, candidate, current,
                        manifest_files, current_manifest_files, maintenance_reason=None,
                        compatibility=None, before_switch=None):
    """Replace one runtime at its existing path and retain the previous tree.

    The maintenance caller has stopped the previous runtime and any queued
    writers. An optional backup hook runs under the journal lock before the
    renames, and must not call into Journal or change the instance.
    """
    target, stage, backup = map(_plain, (current_installation, staged_candidate, backup))
    old_raw, old_meta, instance = _read_installation(target, current)
    _disjoint(target, stage, backup, instance)
    require(backup.parent.is_dir() and not os.path.lexists(backup), "DESTINATION_EXISTS",
            "Choose a new backup path in an existing directory.")
    new_raw, new_meta, staged_instance = _read_installation(stage, candidate)
    require(staged_instance == instance and new_meta["language"] == old_meta["language"],
            "INSTANCE_IDENTITY", "The candidate must point to the same instance and language.")
    with guard_reuse(instance, expected_instance_id=old_meta.get("instance_id"), language=old_meta["language"],
                     candidate=candidate, current=current, maintenance_reason=maintenance_reason,
                     compatibility=compatibility) as snapshot:
        require(new_meta.get("instance_id") == snapshot["instance_id"],
                "INSTANCE_IDENTITY", "The staged candidate must name the verified instance identity.")
        if before_switch is not None:
            before_switch(deepcopy(snapshot))
        require(_read_installation(target, current)[0] == old_raw
                and _read_installation(stage, candidate)[0] == new_raw,
                "INSTALLATION_PROFILE", "Installation metadata changed before publication.")
        _verify_files(target, current_manifest_files, current, staged=False)
        _verify_files(stage, manifest_files, candidate, staged=True)
        _check_live_log(instance, snapshot)
        require(not os.path.lexists(backup), "DESTINATION_EXISTS", "The backup path appeared before publication.")
        try:
            target.rename(backup)
            stage.rename(target)
            published_raw, _, published_instance = _read_installation(target, candidate)
            require(published_raw == new_raw and published_instance == instance, "INSTALLATION_PROFILE",
                    "Published installation metadata does not point to the verified instance.")
            _verify_files(target, manifest_files, candidate, staged=True)
            _verify_files(backup, current_manifest_files, current, staged=False)
            require(_read_installation(backup, current)[0] == old_raw, "INSTALLATION_PROFILE",
                    "The previous installation metadata did not survive publication.")
            _check_live_log(instance, snapshot)
        except (OSError, DomainError, KeyboardInterrupt, SystemExit) as error:
            try:
                # An interruption can land after a rename took effect but
                # before the call returned. Recover from the actual paths.
                if os.path.lexists(backup):
                    require(_read_installation(backup, current)[0] == old_raw, "INSTALLATION_PROFILE",
                            "The runtime backup does not identify the previous installation.")
                    if not os.path.lexists(stage) and os.path.lexists(target):
                        target.rename(stage)
                    require(not os.path.lexists(target), "DESTINATION_EXISTS", "Runtime recovery path is occupied.")
                    backup.rename(target)
                require(_read_installation(target, current)[0] == old_raw, "INSTALLATION_PROFILE",
                        "Previous installation metadata could not be verified after rollback.")
                _verify_files(target, current_manifest_files, current, staged=False)
            except (OSError, DomainError) as recovery:
                raise DomainError("INSTALLATION_RECOVERY_REQUIRED", "Runtime recovery requires maintenance.",
                                  {"runtime": str(target), "candidate": str(stage), "backup": str(backup)}) from recovery
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                raise
            raise DomainError("INSTALLATION_SWITCH_FAILED", "Publication failed and the previous runtime was restored.",
                              {"runtime": str(target), "candidate": str(stage)}) from error
        return {"ok": True, "authority_switched": True, "path": str(target), "backup": str(backup),
                "content_sha256": candidate.content_sha256, "instance_id": snapshot["instance_id"],
                "revision": snapshot["revision"], "log_sha256": snapshot["log_sha256"], "instance_unchanged": True}
