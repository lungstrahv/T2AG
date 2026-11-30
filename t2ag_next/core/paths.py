"""Path checks shared by projections and readers of projected locations."""

import os
from pathlib import Path

from t2ag_next.core.model import require


def plain_projection_path(path):
    path = Path(path).absolute()
    for item in (path, *path.parents):
        # lexists detects dangling links too; resolve() would erase that evidence.
        if os.path.lexists(item):
            stat = item.lstat()
            require(not item.is_symlink() and not (getattr(stat, "st_file_attributes", 0) & 0x400),
                    "PROJECTION_LINK", "Projection paths cannot traverse links or reparse points.")
    return path
