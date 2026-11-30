"""Read-only operating dispositions for the service and CLI boundaries."""
from copy import deepcopy
from functools import lru_cache

from t2ag_next import PACKAGE_ROOT
from t2ag_next.core.model import parse_json


@lru_cache(maxsize=1)
def _codes():
    source = PACKAGE_ROOT / "resources" / "error_dispositions.json"
    return parse_json(source.read_bytes())["codes"]


_UNREGISTERED = {
    "kind": "stop_for_maintenance",
    "actor": "maintainer",
    "basis": "environment",
    "retry": "none",
    "message": "Record the returned code and inspect the failing runtime boundary.",
    "navigation": None,
}
_UNCERTAIN = {
    "kind": "lookup_first",
    "actor": "operator",
    "basis": "outcome",
    "retry": "after_lookup",
    "message": "Look up the original request before attempting another write.",
}


def error_navigation(code, *, action=None, request_id=None, write_status="unknown", constraints=()):
    """Return additive guidance without granting permission or reading the instance."""
    record = _codes().get(code, _UNREGISTERED)
    navigation = deepcopy(record.get("navigation"))
    if code == "HINT_LEVEL" and action == "exam.reminder":
        navigation = {"schema_version": 1, "gate": "G.exam", "skill": "builtin/exam",
                      "clause": "CL-EXAM-01", "constraints": []}
    if navigation is None and constraints:
        navigation = {"schema_version": 1, "gate": None, "skill": None, "clause": None, "constraints": []}
    if navigation is not None:
        navigation["constraints"] = list(deepcopy(constraints))
    disposition = {key: value for key, value in record.items() if key != "navigation"}
    if code == "COMMIT_UNKNOWN" or (write_status == "unknown" and request_id is not None):
        disposition.update(_UNCERTAIN)
    elif code == "STORAGE_IO_ERROR" and write_status == "unknown":
        disposition.update(_UNCERTAIN)
    return {"disposition": {"schema_version": 1, **disposition,
                            "write_status": write_status, "request_id": request_id},
            "navigation": navigation}
