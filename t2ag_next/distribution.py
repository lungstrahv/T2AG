"""Non-overwriting distribution, installation, read-only projection and OKF export."""
from __future__ import annotations

import ast
from datetime import datetime, timezone
import hashlib
import html
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import time
import zipfile

from t2ag_next import __version__, PACKAGE_ROOT
from t2ag_next.core.journal import Journal
from t2ag_next.core.model import DomainError, require, parse_json
from t2ag_next.core.staging import create_staging_directory
from t2ag_next.core.digests import digest
from t2ag_next.runtime_registry import runtime_paths

PUBLIC_DOCS = ("README.md", "docs/user-guide.zh.md", "docs/user-guide.en.md", "docs/protocol.md", "docs/domain-model.md", "docs/runtime-entry.md", "docs/access-authority.md")
PUBLIC_DOCS += ("docs/control-boundaries.md",)
# Protocol chapters indexed by the startup page (docs/runtime-entry.md -> AGENTS.md).
ENTRY_CHAPTERS = ("docs/entry-save.md", "docs/entry-teaching.md", "docs/entry-checks.md", "docs/entry-external.md")
PUBLIC_DOCS += ENTRY_CHAPTERS
def _rename_with_retry(source, target, *, windows=os.name == "nt", attempts=5):
    """Rename a just-written directory; on Windows retry a transient sharing denial a few times.

    Antivirus or indexing can briefly hold a freshly written file (ISSUE-20261007-WINDOWS-TEMP-RENAME-DENIED).
    Waits 0.2, 0.4, 0.6 and 0.8 s at most, then reports the original error; never retries elsewhere.
    """
    for attempt in range(attempts):
        try:
            return os.rename(source, target)
        except PermissionError:
            if not windows or attempt == attempts - 1:
                raise
            time.sleep(0.2 * (attempt + 1))


# Built-in teacher templates and shared overlay registered into new instances (t2ag_next.teachers).
TEACHER_DOCS = tuple(f"docs/teachers/{language}/{name}.md" for language in ("zh", "en") for name in ("T001", "overlay"))
PUBLIC_DOCS += TEACHER_DOCS
PUBLIC_DOCS += ("docs/task-loops.md",)
PUBLIC_DOCS += ("docs/structure.md",)
PUBLIC_DOCS += ("docs/instance-layout.md",)
PUBLIC_DOCS += ("docs/agent-design.md",)
PUBLIC_DOCS += ("docs/action-guide.md",)
PUBLIC_DOCS += ("docs/token-estimation.md",)
PUBLIC_DOCS += ("docs/structure.en.md", "docs/instance-layout.en.md", "docs/token-estimation.en.md", "docs/english-walkthrough.md")
PUBLIC_DOCS += ("LICENSE", "LICENSE-DOCS.md", "LICENSING.md", "NOTICE")
LEGACY_PUBLIC_DOCS = PUBLIC_DOCS
from t2ag_next.guides.skill_assets import SKILL_DOCS
WHITEBOX_DOCS = (
    "docs/t2ag-flow.zh.md",
    "docs/t2ag-flow.en.md",
    "t2ag_next/core/README.md",
    "t2ag_next/domains/README.md",
    "t2ag_next/service/README.md",
    "t2ag_next/projections/README.md",
    "t2ag_next/guides/README.md",
)
PUBLIC_DOCS += ("docs/gates-and-flows.md", *SKILL_DOCS, *WHITEBOX_DOCS)
# Public checkouts link these four guides from README. Development sources
# and older installations omit the entire group.
PUBLIC_ENTRY_DOCS = ("INSTALL.md", "INSTALL.en.md", "zh/README.md", "en/README.md")
REQUIRED_RUNTIME = {"t2ag_next/" + name + ".py" for name in ("__init__", "__main__", "cli", "model", "journal", "support", "learning", "service", "exchange", "reading_bridge", "distribution", "migration", "assets", "groups", "reconciliation", "planning", "cloud")}
REQUIRED_RUNTIME.add("t2ag_next/migration_recovery.py")
REQUIRED_RUNTIME.add("t2ag_next/issue_recovery.py")
REQUIRED_RUNTIME.add("t2ag_next/governance.py")
REQUIRED_RUNTIME.add("t2ag_next/distribution_projection.py")
REQUIRED_RUNTIME.add("t2ag_next/continuity.py")
REQUIRED_RUNTIME.add("t2ag_next/workflows.py")
REQUIRED_RUNTIME.update("t2ag_next/" + name + ".py" for name in ("views", "skills", "references", "vocabulary", "development", "private_projection"))
REQUIRED_RUNTIME.add("t2ag_next/illustrations.py")
REQUIRED_RUNTIME.add("t2ag_next/staging.py")
REQUIRED_RUNTIME.add("t2ag_next/action_guide.py")
REQUIRED_RUNTIME.add("t2ag_next/lesson_log.py")
REQUIRED_RUNTIME.add("t2ag_next/compounding.py")
REQUIRED_RUNTIME.add("t2ag_next/token_estimate.py")
REQUIRED_RUNTIME.add("t2ag_next/knowledge.py")
REQUIRED_RUNTIME.update(("t2ag_next/teachers.py", "t2ag_next/lesson_layers.py"))
REQUIRED_RUNTIME.update("t2ag_next/" + name + ".py" for name in ("instance_layout", "catalog"))
REQUIRED_RUNTIME.update("t2ag_next/" + name + ".py" for name in ("localization", "view_locale"))
REQUIRED_RUNTIME.add("t2ag_next/action_registry.py")  # REL-030 §2.4: v4 journal action registry
REQUIRED_RUNTIME.add("t2ag_next/attribution.py")
REQUIRED_RUNTIME.add("t2ag_next/close_preparation.py")
LEGACY_RUNTIME = frozenset(REQUIRED_RUNTIME)
REQUIRED_RUNTIME = runtime_paths(PACKAGE_ROOT)
CORE_RUNTIME_ANCHORS = frozenset({
    "t2ag_next/__init__.py", "t2ag_next/__main__.py", "t2ag_next/cli.py",
    "t2ag_next/action_registry.py", "t2ag_next/distribution.py",
    "t2ag_next/installation.py", "t2ag_next/core/journal.py",
})
# Runtime data is public only when explicitly owned by the package contract.
RUNTIME_RESOURCES = ("t2ag_next/resources/clauses.json", "t2ag_next/resources/error_dispositions.json")
PRIVACY_PATTERNS = (r"(?i)[a-z]:[\\/]Users[\\/][\w .-]+[\\/]", r"/Users/[\w .-]+/", r"/home/[\w .-]+/",
                    r"(?i)(?:api[_-]?key|access[_-]?token|password)\s*[:=]\s*[\"']?[A-Za-z0-9_-]{12,}",
                    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _plain_source(path, root):
    root = Path(root).absolute()
    path = Path(path).absolute()
    require(path == root or root in path.parents, "SOURCE_ESCAPE", "Public source must be inside the declared root.")
    for parent in (path, *path.parents):
        require(parent.exists(), "DISTRIBUTION_SOURCE", "Declared source path does not exist.")
        stat = parent.lstat()
        require(not parent.is_symlink() and not (getattr(stat, "st_file_attributes", 0) & 0x400), "SOURCE_LINK", "Public sources cannot traverse linked or reparse paths.")
    return path


def _safe_name(name):
    p = PurePosixPath(name)
    require(name and not p.is_absolute() and "\\" not in name and all(x not in ("", ".", "..") for x in name.split("/")), "PACKAGE_PATH", "Unsafe package path.")
    require(not any(":" in x or x.endswith((".", " ")) or x.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *[f"COM{n}" for n in range(1, 10)], *[f"LPT{n}" for n in range(1, 10)]} for x in p.parts), "PACKAGE_PATH", "Nonportable package path.")
    return p


def _destination(path, source=None):
    target = Path(path).absolute()
    for p in (target, *target.parents):
        if p.exists():
            info = p.lstat()
            require(not p.is_symlink() and not (getattr(info, "st_file_attributes", 0) & 0x400), "UNSAFE_DESTINATION", "Linked/reparse destinations are rejected.")
    require(not target.exists(), "DESTINATION_EXISTS", "Choose an unused destination; existing data is never merged or overwritten.")
    if source:
        src = Path(source).resolve()
        resolved = target.resolve()
        require(resolved != src and src not in resolved.parents and resolved not in src.parents, "DESTINATION_OVERLAP", "The output must be outside the source tree.")
    require(target.parent.is_dir(), "DESTINATION_PARENT", "Output parent must already exist.")
    return target


def privacy_check(files, forbidden_terms=()):
    findings = []
    for name, data in files.items():
        text = data.decode("utf-8")
        for pattern in PRIVACY_PATTERNS:
            if re.search(pattern, text):
                findings.append({"file": name, "reason": "private_path_or_secret_pattern"})
        for term in forbidden_terms:
            if term and term.casefold() in text.casefold():
                findings.append({"file": name, "reason": "explicit_private_term"})
    require(not findings, "PRIVACY_LEAK", f"Pre-write privacy check rejected {len(findings)} finding(s): {findings}")


def _python_runtime_path(name):
    parts = PurePosixPath(name).parts
    return (len(parts) >= 2 and parts[0] == "t2ag_next" and parts[-1].endswith(".py")
            and all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part) for part in (*parts[:-1], parts[-1][:-3])))


def _validate_runtime_inventory(files):
    """Check package parents and static internal imports without executing the package."""
    spellings = {}
    for name in files:
        parts = PurePosixPath(name).parts
        for depth in range(1, len(parts) + 1):
            prefix = "/".join(parts[:depth])
            folded = prefix.casefold()
            require(folded not in spellings or spellings[folded] == prefix,
                    "PACKAGE_COLLISION", "Package directory components differ only by case.")
            spellings[folded] = prefix
            require(depth == len(parts) or prefix not in files,
                    "PACKAGE_COLLISION", "A package file is also used as a directory.")
    modules, trees = {}, {}
    for name, raw in files.items():
        if not _python_runtime_path(name):
            continue
        parts = PurePosixPath(name).parts
        for depth in range(1, len(parts) - 1):
            parent = "/".join(parts[:depth + 1]) + "/__init__.py"
            require(parent in files, "INCOMPLETE_RUNTIME", f"Missing package initializer: {parent}")
        module = name[:-3].replace("/", ".")
        if module.endswith(".__init__"):
            module = module[:-9]
        require(module not in modules, "PACKAGE_COLLISION", f"Ambiguous runtime module: {module}")
        modules[module] = name
        try:
            trees[module] = ast.parse(raw.decode("utf-8-sig"), filename=name)
        except (SyntaxError, UnicodeError) as error:
            raise DomainError("DISTRIBUTION_SOURCE", f"Runtime source cannot be parsed: {name}") from error
    bound = {}
    for module, tree in trees.items():
        names = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names.update(target.id for target in targets if isinstance(target, ast.Name))
        bound[module] = names
    for module, tree in trees.items():
        package = module if modules[module].endswith("/__init__.py") else module.rpartition(".")[0]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "t2ag_next" or alias.name.startswith("t2ag_next."):
                        require(alias.name in modules, "INCOMPLETE_RUNTIME", f"Missing imported module: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    prefix = package.split(".")
                    require(node.level <= len(prefix), "INCOMPLETE_RUNTIME", f"Import escapes the runtime package: {modules[module]}")
                    base = ".".join(prefix[:len(prefix) - node.level + 1])
                    if node.module:
                        base += "." + node.module
                else:
                    base = node.module or ""
                if base != "t2ag_next" and not base.startswith("t2ag_next."):
                    continue
                require(base in modules, "INCOMPLETE_RUNTIME", f"Missing imported module: {base}")
                if modules[base].endswith("/__init__.py"):
                    for alias in node.names:
                        require(alias.name == "*" or alias.name in bound[base] or "*" in bound[base]
                                or base + "." + alias.name in modules,
                                "INCOMPLETE_RUNTIME", f"Missing package member: {base}.{alias.name}")
    return trees


def _profile_constants(raw, names):
    """Evaluate only the literal/union forms used by the frozen registry and format tables."""
    values = {}

    def value(node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, (ast.Set, ast.List, ast.Tuple)):
            items = [value(item) for item in node.elts]
            return set(items) if isinstance(node, ast.Set) else items
        if isinstance(node, ast.Dict):
            return {value(key): value(item) for key, item in zip(node.keys, node.values)}
        if isinstance(node, ast.Subscript):
            return value(node.value)[value(node.slice)]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return value(node.left) | value(node.right)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"frozenset", "set"} and len(node.args) == 1 and not node.keywords:
            return frozenset(value(node.args[0]))
        raise ValueError("Nonliteral runtime profile")

    try:
        tree = raw if isinstance(raw, ast.Module) else ast.parse(raw.decode("utf-8-sig"))
        for node in tree.body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(target, ast.Name) and target.id in names:
                    if target.id == "_HANDLERS" and isinstance(node.value, ast.Dict):
                        # ACTIONS takes the keys. Never resolve handler functions.
                        values[target.id] = {value(key) for key in node.value.keys}
                    else:
                        values[target.id] = value(node.value)
                elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id in names:
                    values[target.value.id][value(target.slice)] = value(node.value)
    except (ValueError, KeyError, IndexError, TypeError, SyntaxError, UnicodeError) as error:
        raise DomainError("PACKAGE_PROFILE", "The runtime capability tables must be explicit frozen data.") from error
    require(set(names) <= set(values), "PACKAGE_PROFILE", "Missing runtime capability declarations.")
    return values


def _validated_registry(source, *, include_internal=False):
    names = {"CURRENT", "ALLOWED", "ALLOWED_DIGEST"}
    if include_internal:
        names.add("INTERNAL")
    registry = _profile_constants(source, names)
    require(type(registry["CURRENT"]) is int and isinstance(registry["ALLOWED"], dict)
            and isinstance(registry["ALLOWED_DIGEST"], dict)
            and registry["CURRENT"] in registry["ALLOWED"] and set(registry["ALLOWED"]) == set(registry["ALLOWED_DIGEST"]),
            "PACKAGE_PROFILE", "Runtime rules and frozen digests must match.")
    for rules, actions in registry["ALLOWED"].items():
        require(isinstance(actions, (set, frozenset)) and all(isinstance(action, str) for action in actions)
                and _sha("\n".join(sorted(actions)).encode("utf-8")) == registry["ALLOWED_DIGEST"][rules],
                "PACKAGE_PROFILE", "Runtime rules do not match their frozen digest.")
    return registry


def _validate_domain_actions(trees):
    """Mirror the archived action registry without importing any candidate module."""
    registry = _validated_registry(trees["t2ag_next.action_registry"], include_internal=True)
    allowed = registry["ALLOWED"][registry["CURRENT"]]
    internal = registry["INTERNAL"]
    contract = trees.get("t2ag_next.domains.governance.contract")
    require(contract is not None, "INCOMPLETE_RUNTIME", "Missing governance action contract.")
    legacy = _profile_constants(contract, {"LEGACY_ACTIONS"})["LEGACY_ACTIONS"]
    require(isinstance(internal, (set, frozenset)) and internal <= allowed
            and isinstance(legacy, (set, frozenset)), "PACKAGE_PROFILE", "Invalid action exclusions.")
    owners, orders = set(), set()
    for module, tree in trees.items():
        if not module.startswith("t2ag_next.domains."):
            continue
        bindings = {target.id: node.value for node in tree.body
                    if isinstance(node, (ast.Assign, ast.AnnAssign))
                    for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                    if isinstance(target, ast.Name)}
        declaration = bindings.get("DOMAIN_DECLARATION")
        fields = {key.value: item for key, item in zip(declaration.keys, declaration.values)
                  if isinstance(key, ast.Constant)} if isinstance(declaration, ast.Dict) else {}
        if "ACTIONS" not in bindings and "order" not in fields:
            continue
        order = getattr(fields.get("order"), "value", None)
        require("ACTIONS" in bindings and "kinds" in fields and type(order) is int and order >= 0
                and order not in orders and any(isinstance(node, ast.FunctionDef) and node.name == "plan"
                                               for node in tree.body),
                "INCOMPLETE_RUNTIME", f"Invalid domain action owner: {module}")
        orders.add(order)
        names = bindings.keys() & {"ACTIONS", "_HANDLERS", "_EXECUTION_ACTIONS"}
        actions = _profile_constants(tree, names)["ACTIONS"]
        require(isinstance(actions, (set, frozenset)) and actions and owners.isdisjoint(actions),
                "INCOMPLETE_RUNTIME", f"Missing or overlapping domain actions: {module}")
        owners.update(actions)
    require(owners - legacy == allowed - internal, "INCOMPLETE_RUNTIME",
            "Domain actions do not match the archived public registry.")


def profile_from_files(files, content_sha256):
    """Read compatibility from the verified payload, including older flat distributions."""
    from t2ag_next.installation import RuntimeProfile
    registry = _validated_registry(files["t2ag_next/action_registry.py"])
    journal_name = "t2ag_next/core/journal.py" if "t2ag_next/core/journal.py" in files else "t2ag_next/journal.py"
    journal = _profile_constants(files[journal_name], {"_FORMAT", "_LEGACY_FORMAT", "_FORMAT_ORDER", "_CHECKER_VERSION"})
    return RuntimeProfile(content_sha256=content_sha256, current_rules=registry["CURRENT"],
                          rules_digests=registry["ALLOWED_DIGEST"], formats=journal["_FORMAT_ORDER"],
                          checker_version=journal["_CHECKER_VERSION"], write_format=journal["_FORMAT"])


def _installed_profile(current):
    """Verify the installed content identity before using it as an upgrade baseline."""
    files = source_files(current, installed=True)
    metadata = parse_json((Path(current) / "installation.json").read_bytes())
    content = digest({name: {"sha256": _sha(raw), "bytes": len(raw)} for name, raw in files.items()})
    require(content == metadata.get("content_sha256"), "INSTALLATION_CHANGED", "Installed runtime content differs from its installation receipt.")
    return profile_from_files(files, content)


def source_files(root, *, installed=False):
    root = _plain_source(root, root)
    files = {}
    for directory, directories, names in os.walk(root / "t2ag_next", followlinks=False):
        directories[:] = sorted(name for name in directories if not name.startswith(".") and name != "__pycache__")
        for name in directories:
            _plain_source(Path(directory) / name, root)
        for name in sorted(names):
            if name.startswith(".") or not name.endswith(".py"):
                continue
            file = _plain_source(Path(directory) / name, root)
            relative = file.relative_to(root).as_posix()
            require(_python_runtime_path(relative), "PACKAGE_SCOPE", "Runtime modules need portable Python package names.")
            files[relative] = file.read_bytes()
    for name in RUNTIME_RESOURCES:
        if installed and not (root / name).exists():
            continue
        files[name] = _plain_source(root / name, root).read_bytes()
    entry_docs = PUBLIC_ENTRY_DOCS if any((root / name).exists() for name in PUBLIC_ENTRY_DOCS) else ()
    for name in ("pyproject.toml", *PUBLIC_DOCS, *entry_docs):
        path = root / name
        if installed and not path.exists():
            continue
        _plain_source(path, root)
        require(path.is_file() and not path.is_symlink(), "DISTRIBUTION_SOURCE", f"Missing declared distribution source: {name}")
        files[name] = path.read_bytes()
    if not installed:
        require(REQUIRED_RUNTIME <= set(files), "INCOMPLETE_RUNTIME", "The public runtime closure is incomplete.")
    _validate_runtime_inventory(files)
    if installed:
        files["AGENTS.md"] = _plain_source(root / "AGENTS.md", root).read_bytes()
        require(files["AGENTS.md"] == files.get("docs/runtime-entry.md"), "ENTRY_DRIFT", "Installed protocol entry has drifted.")
    else:
        files["AGENTS.md"] = files["docs/runtime-entry.md"]
    return files


def build_distribution(root, output, *, forbidden_terms=()):
    target = _destination(output, root)
    files = source_files(root)
    privacy_check(files, forbidden_terms)
    manifest = {"schema": "t2ag.distribution.v1", "version": __version__, "editions": ["zh", "en"],
                "runtime_layout": "recursive-v1",
                "implementation_status": "candidate", "review_status": "not_finalized", "release_status": "unreleased",
                "files": {name: {"sha256": _sha(data), "bytes": len(data)} for name, data in files.items()}}
    manifest["content_sha256"] = digest(manifest["files"])
    fd, temporary = tempfile.mkstemp(prefix=".t2ag-package-", dir=target.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2))
        with open(temporary, "r+b") as file:
            os.fsync(file.fileno())
        require(not target.exists(), "DESTINATION_EXISTS", "Destination appeared while building; refusing overwrite.")
        os.rename(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return {"ok": True, "path": str(target), "sha256": _sha(target.read_bytes()), "manifest": manifest}


def verify_distribution(package):
    with zipfile.ZipFile(package) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        require(len({n.casefold() for n in names}) == len(names), "PACKAGE_COLLISION", "Duplicate or case-colliding package entries.")
        for info in infos:
            _safe_name(info.filename)
            require(info.file_size <= 16 * 1024 * 1024 and (info.external_attr >> 16) & 0o170000 != 0o120000, "PACKAGE_ENTRY", "Oversized or linked entry is not a runtime file.")
        require(sum(info.file_size for info in infos) <= 128 * 1024 * 1024, "PACKAGE_SIZE", "Runtime package is unexpectedly large.")
        require("manifest.json" in names, "PACKAGE_MANIFEST", "A runtime package needs its manifest.")
        manifest = parse_json(archive.read("manifest.json"))
        require(isinstance(manifest, dict) and isinstance(manifest.get("files"), dict), "PACKAGE_MANIFEST", "A runtime manifest must describe its files.")
        require(isinstance(manifest.get("version"), str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[.-][A-Za-z0-9.]+|(?:a|b|rc)[0-9]+(?:[.-][A-Za-z0-9.]+)?)?", manifest["version"]) and manifest.get("editions") == ["zh", "en"], "PACKAGE_PROFILE", "The runtime needs an explicit version and both declared editions.")
        layout = manifest.get("runtime_layout")
        require(layout in (None, "recursive-v1"), "PACKAGE_PROFILE", "Unknown runtime package layout.")
        cross_version = layout == "recursive-v1" and manifest["version"] != __version__
        required = REQUIRED_RUNTIME if layout == "recursive-v1" else LEGACY_RUNTIME
        if cross_version:
            required = CORE_RUNTIME_ANCHORS
        required_docs = PUBLIC_DOCS if layout == "recursive-v1" else LEGACY_PUBLIC_DOCS
        if layout == "recursive-v1" and set(PUBLIC_ENTRY_DOCS).intersection(manifest["files"]):
            required_docs += PUBLIC_ENTRY_DOCS
        required_resources = set(RUNTIME_RESOURCES) if layout == "recursive-v1" else set()
        require(required | required_resources | {"AGENTS.md", "pyproject.toml", *required_docs} <= set(manifest["files"]), "INCOMPLETE_RUNTIME", "The package cannot run without its declared modules and operating documents.")
        require(manifest.get("schema") == "t2ag.distribution.v1" and manifest.get("content_sha256") == digest(manifest.get("files")), "PACKAGE_MANIFEST", "Invalid distribution manifest.")
        require(set(names) == set(manifest["files"]) | {"manifest.json"}, "PACKAGE_INVENTORY", "Unmanifested or missing runtime entries.")
        allowed_docs = {"AGENTS.md", "pyproject.toml", *PUBLIC_DOCS, *required_docs}
        for name, expected in manifest["files"].items():
            parts = PurePosixPath(name).parts
            require(name in allowed_docs or name in RUNTIME_RESOURCES or _python_runtime_path(name), "PACKAGE_SCOPE", "Manifest includes a file outside the public runtime contract.")
            require(isinstance(expected, dict) and set(expected) == {"sha256", "bytes"}, "PACKAGE_MANIFEST", "Invalid file metadata.")
            data = archive.read(name)
            require(len(data) == expected["bytes"] and _sha(data) == expected["sha256"], "PACKAGE_HASH", "Runtime content changed.")
        require(archive.read("AGENTS.md") == archive.read("docs/runtime-entry.md"), "ENTRY_DRIFT", "The installed entry must derive from the public runtime protocol.")
        trees = _validate_runtime_inventory({name: archive.read(name) for name in manifest["files"]})
        if cross_version:
            _validate_domain_actions(trees)
        return manifest


def install(package, destination, language, *, reuse_instance=None, allow_active_session=False,
            maintenance_reason=None, compatibility=None, expected_instance_id=None, current_profile=None,
            anki_decks=None):
    require(language in ("zh", "en"), "LANGUAGE_REQUIRED", "Choose zh or en; there is no default edition.")
    target = _destination(destination)
    frozen_package = Path(package).read_bytes()
    manifest = verify_distribution(io.BytesIO(frozen_package))
    with zipfile.ZipFile(io.BytesIO(frozen_package)) as archive:
        candidate_files = {name: archive.read(name) for name in manifest["files"]}
    candidate = profile_from_files(candidate_files, manifest["content_sha256"])
    stage = create_staging_directory(target.parent, prefix=".t2ag-install-")
    with zipfile.ZipFile(io.BytesIO(frozen_package)) as archive:
        for name in manifest["files"]:
            path = stage.joinpath(*_safe_name(name).parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as file:
                file.write(archive.read(name)); file.flush(); os.fsync(file.fileno())
    if reuse_instance is None:
        from t2ag_next.core.dualchain_migration import initialize_instance
        initialize_instance(stage / "instance", {"language": language, "facts_status": "not_provided"})
        from t2ag_next.core.instance_layout import organize
        organize(stage / "instance")
        from t2ag_next.domains.student.teachers import apply_builtin_defaults
        apply_builtin_defaults(Journal(stage / "instance"), language, resource_root=stage)
        from t2ag_next.core.anki_config import DEFAULT_DECKS, write_deck_config_if_absent
        write_deck_config_if_absent(stage / 'instance', DEFAULT_DECKS)
        instance_path = target / "instance"
        identity = Journal(stage / "instance").validate()["instance_id"]
    else:
        from t2ag_next.installation import guard_reuse, _plain as installation_path
        instance_path = installation_path(reuse_instance)
        require(instance_path != target and instance_path not in target.parents and target not in instance_path.parents, "UPGRADE_OVERLAP", "New runtime and existing instance must be separate.")
        with guard_reuse(instance_path, expected_instance_id=expected_instance_id, language=language,
                         candidate=candidate, current=current_profile,
                         maintenance_reason=maintenance_reason if allow_active_session else None,
                         compatibility=compatibility if allow_active_session else None) as snapshot:
            identity = snapshot["instance_id"]
            from t2ag_next.core.anki_config import write_deck_config_if_absent
            config_created = write_deck_config_if_absent(instance_path, anki_decks) if anki_decks is not None else False
            _publish_installation(stage, target, instance_path, identity, language, frozen_package, manifest)
            return {"ok": True, "path": str(target), "language": language, "instance": str(instance_path),
                    "version": manifest["version"], "source_retained": True,
                    "instance_id": identity, "instance_unchanged": not config_created,
                    "learning_history_unchanged": True, "anki_config_created": config_created,
                    "installation_check": snapshot, "authority_switched": False}
    _publish_installation(stage, target, instance_path, identity, language, frozen_package, manifest)
    return {"ok": True, "path": str(target), "language": language, "instance": str(instance_path),
            "version": manifest["version"], "source_retained": True}


def _publish_installation(stage, target, instance_path, identity, language, frozen_package, manifest):
    """Publish under the caller's instance guard when reusing an instance."""
    (stage / "installation.json").write_text(json.dumps({"language": language, "package_sha256": _sha(frozen_package),
        "version": manifest["version"], "content_sha256": manifest["content_sha256"], "instance_path": str(instance_path), "instance_id": identity}, indent=2), encoding="utf-8")
    require(not target.exists(), "DESTINATION_EXISTS", "Destination appeared during installation; staging is retained for inspection.")
    _rename_with_retry(stage, target)


def upgrade(package, current_installation, destination, *, allow_active_session=False,
            maintenance_reason=None, compatibility=None):
    """Install a separate runtime that points to the same verified instance.

    This performs no data-format conversion and no authority switch. It preserves
    both installations and refuses unsupported instance formats through validate.
    """
    current = Path(current_installation).absolute()
    _plain_source(current, current)
    installation = parse_json((current / "installation.json").read_bytes())
    require(isinstance(installation, dict) and installation.get("language") in ("zh", "en"), "INSTALLATION_PROFILE", "Current installation needs its explicit language.")
    _destination(destination, current)
    registered = Path(installation.get("instance_path") or "instance")
    from t2ag_next.installation import _plain as installation_path
    instance_path = installation_path(registered if registered.is_absolute() else current / registered)
    store = Journal(instance_path)
    require(store.log_path.is_file(), "NOT_INITIALIZED", "The current installation names no initialized instance; nothing was created.")
    current_profile = _installed_profile(current)
    from t2ag_next.core.anki_config import legacy_deck_config
    decks = legacy_deck_config(current, instance_path)
    result = install(package, destination, installation["language"], reuse_instance=instance_path,
                     expected_instance_id=installation.get("instance_id"), current_profile=current_profile,
                     allow_active_session=allow_active_session, maintenance_reason=maintenance_reason,
                     compatibility=compatibility, anki_decks=decks)
    result.update(previous_installation=str(current),
                  authority_switched=False, next_action="Open the new runtime explicitly; keep the previous installation for recovery.")
    return result


def lite_projection(root, destination, *, write=False, forbidden_terms=()):
    from t2ag_next.projections.distribution_projection import lite_projection as project
    return project(root, destination, write=write, forbidden_terms=forbidden_terms)


def okf_export(root, destination=None, *, course_definition=None, forbidden_terms=(), write=False):
    from t2ag_next.projections.distribution_projection import okf_export as project
    return project(root, destination, course_definition=course_definition,
                   forbidden_terms=forbidden_terms, write=write)


def build_guide(root, destination, language):
    require(language in ("zh", "en"), "LANGUAGE_REQUIRED", "Choose the guide language.")
    target = _destination(destination, root)
    source = _plain_source(Path(root) / f"docs/user-guide.{language}.md", root).read_text(encoding="utf-8")
    sections = re.split(r"(?m)^## ", source)
    navigation, content = [], []
    for idx, section in enumerate(sections):
        title, _, body = section.partition("\n")
        label = title.lstrip("# ")
        navigation.append(f'<a href="#s{idx}">{html.escape(label)}</a>')
        chunks = re.split(r"(?m)^```[^\n]*\n|^```\s*$", body)
        rendered = []
        for number, chunk in enumerate(chunks):
            if number % 2:
                rendered.append('<pre tabindex="0"><code>' + html.escape(chunk.strip("\n")) + '</code></pre>')
            else:
                for paragraph in re.split(r"\n\s*\n", chunk.strip()):
                    if paragraph.strip():
                        escaped = html.escape(paragraph.strip())
                        escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
                        rendered.append("<p>" + escaped.replace("\n", "<br>") + "</p>")
        content.append(f'<section id="s{idx}"><h2>{html.escape(label)}</h2>{"".join(rendered)}</section>')
    document = '<!doctype html><html lang="' + language + '"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>T2AG Guide</title><style>body{max-width:72rem;margin:2rem auto;font:18px/1.8 system-ui;padding:1rem;color:#18212b;background:#f6f8fa}nav{display:flex;gap:.7rem;flex-wrap:wrap}nav a{padding:.35rem .8rem;background:white;border:1px solid #cdd6e0;border-radius:.5rem;color:#174b75;text-decoration:none}section{margin-top:2.2rem;padding:1.6rem 2rem;background:white;border:1px solid #dce2e8;border-radius:.8rem}p{max-width:78ch}pre{white-space:pre;overflow:auto;padding:1.2rem;background:#edf3f8;border-left:4px solid #327b9a;font:15px/1.8 Consolas,monospace}code{font-family:Consolas,monospace}h2{line-height:1.4;color:#153f5f}@media(max-width:600px){body{font-size:16px;margin:.5rem}section{padding:1rem}pre{font-size:13px}}</style><nav aria-label="Guide sections">' + "".join(navigation) + "</nav><main>" + "".join(content) + "</main></html>"
    with target.open("x", encoding="utf-8") as output:
        output.write(document)
        output.flush()
        os.fsync(output.fileno())
    return {"ok": True, "path": str(target), "generated_from": f"docs/user-guide.{language}.md", "authority": False}
