#!/usr/bin/env python3
"""Verify the committed T2AG 0.3.4+ public bilingual cleanroom repository tree."""
from __future__ import annotations

import argparse
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]

ENTRY_PAGES = frozenset({"README.md", "INSTALL.md", "INSTALL.en.md", "en/README.md", "zh/README.md"})
REQUIRED_FACADE_FILES = ENTRY_PAGES | frozenset({
    ".gitattributes",
    ".gitignore",
    ".github/scripts/test_verify_release_tree.py",
    ".github/scripts/verify_release_tree.py",
    ".github/workflows/release-structure.yml",
    "AGENTS.md",
    "LICENSE",
    "LICENSE-DOCS.md",
    "LICENSING.md",
    "NOTICE",
    "pyproject.toml",
})

FORBIDDEN_PREFIXES = (
    "runtime/",
    "instance/",
    "work-orders/",
    "development/",
    "governance/",
    "artifacts/",
    "tmp/",
    "_archive/",
    "docs/audits/",
    "cleanroom/",
)

FORBIDDEN_SEGMENTS = frozenset({
    "__pycache__",
    ".venv",
    ".venv-pdf",
    ".pytest_cache",
    "work-orders",
    "audits",
})

ROOT_INSTALL_MARKERS = (
    "Choose your language / 选择你的语言",
    "no default language",
    "目标已存在即停止",
)

SAFE_EMAIL_DOMAINS = frozenset({"example.com", "example.org", "example.net"})

PRIVACY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("host_user_path_windows", re.compile(r"(?i)[a-z]:[\\/](?:Users|Documents and Settings)[\\/][A-Za-z0-9_][A-Za-z0-9_ .\-]*")),
    ("host_user_path_posix", re.compile(r"/(?:Users|home)/[A-Za-z0-9_][A-Za-z0-9_.\-]*(?=/|\s|$|[\"'`])")),
    ("session_uuid", re.compile(r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b")),
    ("secret_assignment", re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|secret[_-]?key|password)\s*[:=]\s*[\"']?[A-Za-z0-9_.\-]{12,}")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)
EMAIL_PATTERN = re.compile(r"(?<![A-Za-z0-9._%+\-])([A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,}))")
FENCE_LINE = re.compile(r"^\s*(`{3,}|~{3,})")
INLINE_CODE = re.compile(r"`[^`]+`")
MD_INLINE_LINK = re.compile(r"!\[[^\]]*\]\(([^)]+)\)|\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
MD_REF_LINK = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)")
HTML_ATTR_LINK = re.compile(r"(?i)(?:href|src)=[\"']([^\"']+)[\"']")


def _git(*args: str, text_mode: bool = True) -> str | bytes:
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    proc = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-C", str(ROOT), *args],
        check=False,
        capture_output=True,
        env=env,
    )
    if proc.returncode:
        detail = proc.stderr.decode("utf-8", "replace").strip() or proc.stdout.decode("utf-8", "replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout.decode("utf-8", "replace") if text_mode else proc.stdout


def load_committed_payload(treeish: str) -> tuple[str, dict[str, bytes]]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", treeish):
        raise ValueError(f"invalid tree name: {treeish!r}")
    tree = str(_git("rev-parse", "--verify", f"{treeish}^{{tree}}")).strip()
    raw_list = _git("ls-tree", "-r", "-z", tree, text_mode=False)
    assert isinstance(raw_list, bytes)
    payload: dict[str, bytes] = {}
    for entry in raw_list.split(b"\0"):
        if not entry:
            continue
        meta, rel = entry.split(b"\t", 1)
        oid = meta.split(b" ")[2].decode("ascii")
        rel_path = rel.decode("utf-8").replace("\\", "/")
        raw_blob = _git("cat-file", "blob", oid, text_mode=False)
        assert isinstance(raw_blob, bytes)
        payload[rel_path] = raw_blob
    return tree, payload


def load_worktree_payload() -> dict[str, bytes]:
    tracked = {line.strip().replace("\\", "/") for line in str(_git("ls-files", "--cached")).splitlines() if line.strip()}
    deleted = {line.strip().replace("\\", "/") for line in str(_git("ls-files", "--deleted")).splitlines() if line.strip()}
    untracked = {line.strip().replace("\\", "/") for line in str(_git("ls-files", "--others", "--exclude-standard")).splitlines() if line.strip()}
    paths = (tracked - deleted) | untracked
    payload: dict[str, bytes] = {}
    for rel in sorted(paths):
        p = ROOT.joinpath(*PurePosixPath(rel).parts)
        if p.is_file() and not p.is_symlink():
            payload[rel] = p.read_bytes()
    return payload


def _forbidden_reason(rel_path: str) -> str | None:
    norm = rel_path.replace("\\", "/")
    lowered = norm.casefold()
    for prefix in FORBIDDEN_PREFIXES:
        if lowered.startswith(prefix):
            return f"forbidden prefix {prefix}"
    for part in PurePosixPath(norm).parts:
        if part.casefold() in FORBIDDEN_SEGMENTS:
            return f"forbidden segment {part}"
    if lowered.endswith((".pyc", ".pyo")):
        return "compiled bytecode artifact"
    return None


def _scan_markdown_links(rel_path: str, text: str, valid_paths: set[str]) -> list[str]:
    findings: list[str] = []
    in_fence: str | None = None
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        m_fence = FENCE_LINE.match(raw_line)
        if m_fence:
            tok = m_fence.group(1)
            if in_fence is None:
                in_fence = tok
            elif tok[0] == in_fence[0] and len(tok) >= len(in_fence) and not raw_line[m_fence.end():].strip():
                in_fence = None
            continue
        if in_fence is not None:
            continue

        # Mask examples without erasing the label of a link like [`file`](file).
        stripped = INLINE_CODE.sub("code", raw_line)
        hrefs: list[str] = []
        for m in MD_INLINE_LINK.finditer(stripped):
            hrefs.append(m.group(1) or m.group(2))
        m_ref = MD_REF_LINK.match(stripped)
        if m_ref:
            hrefs.append(m_ref.group(1))
        for m in HTML_ATTR_LINK.finditer(stripped):
            hrefs.append(m.group(1))

        for href in hrefs:
            parsed = urlsplit(href)
            target = unquote(parsed.path)
            if parsed.scheme in {"http", "https", "mailto"}:
                parts = [p.casefold() for p in target.split("/") if p]
                if any(p in FORBIDDEN_SEGMENTS for p in parts):
                    findings.append(f"{rel_path}:{line_no}: internal URL reference {href}")
                continue
            if parsed.scheme or parsed.netloc:
                findings.append(f"{rel_path}:{line_no}: unsafe link scheme {href}")
                continue
            if not target or "\\" in target or target.startswith("/"):
                if target:
                    findings.append(f"{rel_path}:{line_no}: non-portable link {href}")
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(rel_path), target))
            if resolved == ".." or resolved.startswith("../") or _forbidden_reason(resolved) is not None:
                findings.append(f"{rel_path}:{line_no}: escaping/forbidden link {href} -> {resolved}")
                continue
            exists = (resolved in valid_paths) or any(p.startswith(resolved + "/") for p in valid_paths)
            if not exists and rel_path == "docs/runtime-entry.md":
                root_res = posixpath.normpath(target)
                if root_res != ".." and not root_res.startswith("../"):
                    exists = (root_res in valid_paths) or any(p.startswith(root_res + "/") for p in valid_paths)
            if not exists:
                findings.append(f"{rel_path}:{line_no}: broken relative link {href} -> {resolved}")
    return findings


def validate_installed_entries(runtime: Path) -> list[str]:
    paths = {
        path.relative_to(runtime).as_posix()
        for path in runtime.rglob("*")
        if path.is_file() and not path.is_symlink()
    }
    findings = []
    for rel in sorted(ENTRY_PAGES):
        if rel not in paths:
            findings.append(f"missing installed entry page: {rel}")
            continue
        text = (runtime / rel).read_text(encoding="utf-8-sig")
        findings.extend(_scan_markdown_links(rel, text, paths))
    return findings


def validate_payload(payload: dict[str, bytes], *, private_terms: list[str] | None = None, expected_runtime_paths: set[str] | None = None) -> list[str]:
    findings: list[str] = []
    paths = set(payload)

    for rel in sorted(paths):
        reason = _forbidden_reason(rel)
        if reason is not None:
            findings.append(f"forbidden path {rel}: {reason}")

    missing_facade = sorted(REQUIRED_FACADE_FILES - paths)
    if missing_facade:
        findings.append(f"missing required facade/CI files: {missing_facade}")

    if expected_runtime_paths is not None:
        allowed = expected_runtime_paths | REQUIRED_FACADE_FILES
        missing_rt = sorted(expected_runtime_paths - paths)
        unexpected = sorted(paths - allowed)
        if missing_rt:
            findings.append(f"missing declared runtime files: {missing_rt[:20]}")
        if unexpected:
            findings.append(f"unwhitelisted files present: {unexpected[:20]}")

    if "AGENTS.md" in payload and "docs/runtime-entry.md" in payload:
        if payload["AGENTS.md"] != payload["docs/runtime-entry.md"]:
            findings.append("AGENTS.md has drifted from docs/runtime-entry.md")

    if "INSTALL.md" in payload:
        inst_text = payload["INSTALL.md"].decode("utf-8", "replace")
        missing_markers = [m for m in ROOT_INSTALL_MARKERS if m not in inst_text]
        if missing_markers:
            findings.append(f"INSTALL.md lacks required no-default-language markers: {missing_markers}")

    folded_terms = [(idx, t.casefold(), t.encode("utf-8").lower()) for idx, t in enumerate(private_terms or [], start=1) if t]
    for rel, raw in sorted(payload.items()):
        try:
            text = raw.decode("utf-8-sig")
            is_text = True
        except UnicodeDecodeError:
            text = ""
            is_text = False

        if is_text:
            for line_no, line in enumerate(text.splitlines(), start=1):
                folded = line.casefold()
                for ordinal, f_term, _ in folded_terms:
                    if f_term in folded:
                        findings.append(f"{rel}:{line_no}: matched private term #{ordinal} (redacted)")
                for label, pattern in PRIVACY_PATTERNS:
                    if pattern.search(line):
                        findings.append(f"{rel}:{line_no}: matched {label}")
                for m_email in EMAIL_PATTERN.finditer(line):
                    domain = m_email.group(2).casefold()
                    if domain not in SAFE_EMAIL_DOMAINS:
                        findings.append(f"{rel}:{line_no}: non-example email *@{domain}")
            if rel.endswith(".md"):
                findings.extend(_scan_markdown_links(rel, text, paths))
        else:
            low = raw.lower()
            for ordinal, _, b_term in folded_terms:
                if b_term and b_term in low:
                    findings.append(f"{rel}:1: matched private term #{ordinal} in binary (redacted)")
    return findings


def _load_terms(path: Path | None) -> list[str]:
    if path is None:
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip() and not line.strip().startswith("#")]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--tree", default="HEAD", help="Committed Git tree to verify")
    src.add_argument("--worktree", action="store_true", help="Pre-commit worktree preview only")
    parser.add_argument("--private-terms", type=Path, default=None, help="Optional local private-terms list outside repo")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    terms = _load_terms(args.private_terms)
    try:
        if args.worktree:
            identity = "WORKTREE_PREVIEW_ONLY"
            payload = load_worktree_payload()
        else:
            identity, payload = load_committed_payload(args.tree)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"FAIL: unable to read release surface: {exc}", file=sys.stderr)
        return 2

    sys.path.insert(0, str(ROOT))
    from t2ag_next import __version__, distribution  # noqa: E402

    expected_runtime = set(distribution.source_files(ROOT))
    findings = validate_payload(payload, private_terms=terms, expected_runtime_paths=expected_runtime)
    if findings:
        for f in findings:
            print(f"FAIL: {f}")
        print(f"result: {len(findings)} FAIL ({identity})")
        return 1

    print(f"PASS: T2AG {__version__} public release tree {identity}; total_files={len(payload)}; runtime_files={len(expected_runtime)}")
    if not args.worktree:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="t2ag-ci-smoke-") as tmp:
            troot = Path(tmp)
            src_dir = troot / "src"
            for rel, raw in payload.items():
                dest = src_dir.joinpath(*PurePosixPath(rel).parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
            zip_out = troot / f"t2ag-{__version__}-ci.zip"
            rt_en = troot / "rt-en"
            smoke_steps = (
                (src_dir, ["package", str(src_dir), str(zip_out)]),
                (src_dir, ["package-verify", str(zip_out)]),
                (src_dir, ["install", str(zip_out), str(rt_en), "--language", "en"]),
                (rt_en, ["--instance", str(troot / "inst-en"), "init", "--language", "en"]),
                (rt_en, ["--instance", str(troot / "inst-en"), "doctor", "--full"]),
                (rt_en, ["doctor", "--semantics", "--language", "en"]),
            )
            for cmd_cwd, subcmd in smoke_steps:
                cmd = [sys.executable, "-E", "-s", "-X", "utf8", "-B", "-m", "t2ag_next", *subcmd]
                p = subprocess.run(cmd, cwd=str(cmd_cwd), capture_output=True, text=True, encoding="utf-8", errors="replace")
                if p.returncode != 0:
                    print(f"FAIL: CI cleanroom smoke failed on {subcmd}:\n{p.stderr or p.stdout}", file=sys.stderr)
                    return 1
            findings = validate_installed_entries(rt_en)
            if findings:
                for finding in findings:
                    print(f"FAIL: {finding}", file=sys.stderr)
                return 1
        print(f"PASS: CI cleanroom package + install + init + doctor smoke succeeded for {__version__}")
    if args.worktree:
        print("NOTE: worktree preview does not prove committed or GitHub contents")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
