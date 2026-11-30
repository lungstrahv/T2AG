"""Compatibility views over the eight workflow-marked skill assets."""
from t2ag_next.core.model import DomainError
from t2ag_next.guides.skill_assets import headers, load


def _language(language):
    if language not in ("zh", "en"):
        raise DomainError("WORKFLOW_LANGUAGE", "Choose zh or en for the workflow guide.")


def list_workflows(language):
    """Return small discovery rows without reading an instance or executing work."""
    _language(language)
    return [{"name": row["name"], "title": row["title"][language],
             "entry": row["entry"], "lane": row["lane"]}
            for row in headers() if row["workflow"]]


def get_workflow(name, language):
    """Return an independent localized compatibility view."""
    _language(language)
    try:
        row = load(name, language)
    except DomainError as exc:
        if exc.code != "SKILL_NOT_FOUND":
            raise
        raise DomainError("WORKFLOW_NOT_FOUND", f"Unknown workflow: {name}") from exc
    if not row["workflow"]:
        raise DomainError("WORKFLOW_NOT_FOUND", f"Unknown workflow: {name}")
    result = {key: row[key] for key in ("name", "entry", "lane", "start", "done", "stop", "checks", "on_failure")}
    result["steps"] = [{key: step[key] for key in ("id", "text", "actions", "commands")} for step in row["steps"]]
    return {"language": language, "title": row["title"][language], **result}
