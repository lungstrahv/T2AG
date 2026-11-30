"""Create publication staging directories with the destination's access policy."""
from __future__ import annotations

import errno
import os
from pathlib import Path
import tempfile
import uuid


def create_staging_directory(parent, *, prefix):
    """Allocate an unused sibling for a later atomic directory publication.

    Callers validate the destination and its parent before allocation. Windows
    must inherit that parent's ACL: mkdtemp's mode 0700 instead installs a
    creator-only protected ACL, which rename would retain at the destination.
    Other platforms retain mkdtemp's private permissions.
    """
    parent = Path(parent).absolute()
    if os.name != "nt":
        return Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    for _ in range(100):
        stage = parent / (prefix + uuid.uuid4().hex)
        try:
            stage.mkdir()
        except FileExistsError:
            continue
        return stage
    raise FileExistsError(errno.EEXIST, "No unused staging directory found", str(parent))
