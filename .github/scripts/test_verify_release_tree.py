#!/usr/bin/env python3
from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import verify_release_tree as verifier  # noqa: E402


def minimal_valid_payload() -> dict[str, bytes]:
    payload = {path: b"# clean\n" for path in verifier.REQUIRED_FACADE_FILES}
    payload["INSTALL.md"] = "\n".join(verifier.ROOT_INSTALL_MARKERS).encode("utf-8")
    payload["docs/runtime-entry.md"] = b"# Runtime Entry\n"
    payload["AGENTS.md"] = b"# Runtime Entry\n"
    return payload


class ReleaseTreeTests(unittest.TestCase):
    def test_valid_payload_passes(self) -> None:
        self.assertEqual(verifier.validate_payload(minimal_valid_payload()), [])

    def test_missing_facade_file_fails(self) -> None:
        payload = minimal_valid_payload()
        payload.pop("INSTALL.md")
        findings = verifier.validate_payload(payload)
        self.assertTrue(any("missing required facade/CI files" in row for row in findings))

    def test_forbidden_directory_fails(self) -> None:
        payload = minimal_valid_payload()
        payload["instance/secret.jsonl"] = b"{}"
        findings = verifier.validate_payload(payload)
        self.assertTrue(any("forbidden path instance/secret.jsonl" in row for row in findings))

    def test_user_path_and_broken_link_fail(self) -> None:
        payload = minimal_valid_payload()
        fake_win = chr(67) + ":/" + "Users/" + "SyntheticLearner/secret"
        payload["docs/guide.md"] = f"# Guide\n{fake_win}\n[Broken](missing.md)\n".encode("utf-8")
        findings = verifier.validate_payload(payload)
        self.assertTrue(any("host_user_path_windows" in row for row in findings))
        self.assertTrue(any("broken relative link" in row for row in findings))

    def test_language_markers_and_agents_sync_required(self) -> None:
        payload = minimal_valid_payload()
        payload["AGENTS.md"] = b"# Drifted\n"
        payload["INSTALL.md"] = b"Choose your language"
        findings = verifier.validate_payload(payload)
        self.assertTrue(any("drifted from docs/runtime-entry.md" in row for row in findings))
        self.assertTrue(any("no-default-language markers" in row for row in findings))


if __name__ == "__main__":
    unittest.main(verbosity=2)
