"""Offline legacy import orchestration over the frozen mapper and pure split core."""
from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

from t2ag_next.core.dualchain_migration import split_instance, verify_split
from t2ag_next.core.journal import _LEGACY_IMPORT_ROOT
from t2ag_next.core.model import require
from t2ag_next.core.staging import create_staging_directory


def import_legacy_package(package_dir, destination):
    """Preserve the frozen mapper; isolate its one legacy build before splitting."""
    from t2ag_next.migration import import_package, _plain_ancestors
    target = _plain_ancestors(destination)
    if target.exists():
        return import_package(package_dir, target)
    require(target.parent.is_dir(), "DESTINATION_NOT_EMPTY", "Destination parent must exist.")
    parent = create_staging_directory(target.parent, prefix=".t2ag-split-import-")
    try:
        token = _LEGACY_IMPORT_ROOT.set(parent)
        try:
            result = import_package(package_dir, parent / "imported")
        finally:
            _LEGACY_IMPORT_ROOT.reset(token)
        imported = parent / "imported"
        split_instance(imported, apply=True)
        proof = verify_split(imported)
        require(not target.exists(), "DESTINATION_NOT_EMPTY", "Destination appeared during the isolated import.")
        imported.rename(target)
        return {**result, "destination": str(target), "split": proof}
    finally:
        resolved_parent = parent.resolve()
        require(not parent.is_symlink() and resolved_parent.parent == target.parent.resolve()
                and resolved_parent != target.resolve() and resolved_parent != Path.cwd().resolve()
                and parent.name.startswith(".t2ag-split-import-"),
                "INSTANCE_LAYOUT_INVALID", "Refusing to clean an unexpected import staging path.")
        def remove_readonly(function, path, exc_info):
            if os.name != "nt" or not isinstance(exc_info[1], PermissionError):
                raise exc_info[1]
            # Journal blobs are readonly; change only this unpublished copy.
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
            function(path)
        shutil.rmtree(parent, onerror=remove_readonly)
