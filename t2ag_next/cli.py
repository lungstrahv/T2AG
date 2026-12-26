"""Portable, explicit-entry command line. JSON errors never imply a saved fact."""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys

from t2ag_next import __version__
from t2ag_next.core.model import DomainError, require, parse_json


def _json_file(path):
    return parse_json(Path(path).read_text(encoding="utf-8-sig"))


# Display groups only: command registration and dispatch remain unchanged.
_COMMAND_HELP_GROUPS = (
    ("Classroom & Study", (
        "resume", "classroom-reply", "teaching-export", "lesson-export", "lesson-separate",
        "lesson-stage", "close-prepare", "compounding", "knowledge", "comprehension-atlas",
        "inquiry-export", "reading-receipt", "ar-annotation", "vocabulary",
    )),
    ("Practice, Labs & Sources", (
        "lab-export", "source-edition-check", "assets", "external", "illustration",
        "illustration-export", "cloud-instructions", "cloud-sync", "rebind-assets", "blob",
    )),
    ("Navigation, Views & Diagnostics", (
        "home", "personal", "read", "context", "inspect", "doctor", "state", "actions", "action",
        "identity", "verification", "notebook", "skill", "workflow", "history",
        "context-export", "reading-context-export", "evidence",
    )),
    ("Governance, Telemetry & Recovery", (
        "act", "lookup", "maintenance-complete", "recover-legacy-issues", "repair-tail",
        "organize", "personal-maintenance", "cost-summary", "token-estimate", "host-usage",
    )),
    ("Packaging, Bridges & Development", (
        "init", "package", "package-verify", "install", "upgrade", "lite", "okf",
        "okf-check", "projection-rollback", "guide", "migrate", "anki", "private-review",
        "developer",
    )),
)


class _RootHelpFormatter(argparse.HelpFormatter):
    """Group root command summaries without changing subcommand parsers."""

    def _format_action(self, action):
        if not isinstance(action, argparse._SubParsersAction):
            return super()._format_action(action)
        choices = {choice.dest: choice for choice in action._get_subactions()}
        parts = []
        for title, names in _COMMAND_HELP_GROUPS:
            parts.append(" " * self._current_indent + title + ":\n")
            self._indent()
            parts.extend(super(_RootHelpFormatter, self)._format_action(choices[name])
                         for name in names)
            self._dedent()
            parts.append("\n")
        return "".join(parts)


def parser():
    p = argparse.ArgumentParser(prog="t2ag-next", description="T2AG explicit, durable learning operations",
                                formatter_class=_RootHelpFormatter)
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--instance")
    sub = p.add_subparsers(dest="command", required=True, metavar="<command>")
    init = sub.add_parser("init", help="Initialize a new learning instance with an explicit language")
    init.add_argument("--language", choices=("zh", "en"), required=True)
    init.add_argument("--profile")
    personal = sub.add_parser("personal", help="Review or change your own decisions, permissions and inquiries")
    personal.add_argument("request", nargs="?", help="Owner query or personal.change JSON file, or - for stdin")
    maintenance = sub.add_parser("personal-maintenance", help="Manage controlled recovery copies of personal records")
    maintenance.add_argument("operation", choices=("backup", "recover", "restore"))
    act = sub.add_parser("act", help="Submit one attributed JSON request or an atomic batch", description="Submit one attributed request. Read action <name> for curated payload examples and preconditions; this command does not infer permission.")
    act.add_argument("request", help="UTF-8 JSON request file, or - for stdin")
    act.add_argument("--batch", action="store_true", help="Commit ordered actions atomically on one stream")
    act.add_argument("--telemetry", help="Optional telemetry JSON, appended best-effort after commit")
    lookup = sub.add_parser("lookup", help="Find a committed request receipt in the selected stream")
    lookup.add_argument("--stream", default="transactions", choices=("transactions", "governance"))
    lookup.add_argument("request_id")
    lookup.add_argument("--request", dest="include_request", action="store_true", help="Explicit full audit including committed request and effects. May expose other books or unread text.")
    teaching_export = sub.add_parser("teaching-export", help="Export one saved teaching body to an immutable reading file")
    teaching_export.add_argument("block")
    teaching_export.add_argument("--language", choices=("zh", "en"))
    inquiries = sub.add_parser("inquiry-export", help="Export saved unanchored dialogue")
    inquiries.add_argument("--language", choices=("zh", "en"))
    lesson_export = sub.add_parser("lesson-export", help="Refresh the fixed student handout and separate learning record from saved, presented content")
    lesson_export.add_argument("activity")
    lesson_export.add_argument("--language", choices=("zh", "en"))
    lesson_separate = sub.add_parser("lesson-separate", help="Preserve and explicitly classify an existing mixed lesson log into reading and record layers")
    lesson_separate.add_argument("activity")
    lesson_separate.add_argument("--plan", required=True, help="Reviewed UTF-8 JSON classification bound to the exact original log and saved bodies")
    lesson_separate.add_argument("--language", choices=("zh", "en"))
    lesson_stage = sub.add_parser("lesson-stage", help="Safely append one authorized body to its lesson log before host delivery; does not record presentation")
    lesson_stage.add_argument("ticket")
    lesson_stage.add_argument("--language", choices=("zh", "en"))
    lesson_stage.add_argument("--page-turn", help="JSON containing actual page announcement, classroom tree and previous-page coverage for a page turn")
    reply = sub.add_parser("classroom-reply", help="Prepare a three-line handout card or a quiet pause acknowledgment for the host")
    reply.add_argument("request", help="UTF-8 classroom reply request JSON, or - for stdin")
    edition = sub.add_parser("source-edition-check", help="Check one page or a batch of page receipts against one snapshot")
    edition.add_argument("receipt", help="UTF-8 JSON file with one page receipt or an object containing a receipts array, or - for stdin")
    costs = sub.add_parser("cost-summary", help="Summarize attributed execution records; missing host/token usage stays unknown")
    costs.add_argument("--input", required=True, help="JSON with records and optional task_id/milestones/token_estimate")
    tokens = sub.add_parser("token-estimate", help="Offline text/task token scenarios; never observed usage or a budget gate")
    token_input = tokens.add_mutually_exclusive_group(required=True)
    token_input.add_argument("--file", action="append", help="UTF-8 text file; repeat for context components")
    token_input.add_argument("--plan", help="Task stages JSON; relative file paths resolve against the plan directory")
    host_usage = sub.add_parser("host-usage", help="Preview or import passive host token usage logs into telemetry")
    host_usage.add_argument("--host", required=True, choices=("codex", "antigravity", "claude", "all"))
    host_usage.add_argument("--codex-home", default=None)
    host_usage.add_argument("--antigravity-home", default=None)
    host_usage.add_argument("--claude-home", default=None)
    host_usage.add_argument("--since", default=None)
    host_usage.add_argument("--apply", action="store_true")
    con = sub.add_parser("context", help="Read scoped entry context for an explicit session lane")
    con.add_argument("--entry", choices=("entry.teach", "entry.maintain", "entry.audit"), required=True)
    con.add_argument("--lane", choices=("teach", "maintain", "audit"), required=True)
    con.add_argument("--scope")
    con.add_argument("--session")
    con.add_argument("--level", default="critical", choices=("critical", "L0", "L1", "L2"))
    con.add_argument("--language", choices=("zh", "en"))
    ins = sub.add_parser("inspect", help="Inspect one stored entity or a collection")
    ins.add_argument("--stream", choices=("transactions", "governance"))
    ins.add_argument("kind")
    ins.add_argument("identity", nargs="?")
    doc = sub.add_parser("doctor", help="Check instance integrity or read check semantics")
    group = doc.add_mutually_exclusive_group(required=True)
    group.add_argument("--full", action="store_true")
    group.add_argument("--changed", nargs="+")
    group.add_argument("--plan")
    group.add_argument("--semantics", nargs="?", const="*", metavar="CODE",
                       help="Read 4-question semantic metadata for all 34 checks or one check code; never writes")
    doc.add_argument("--language", choices=("zh", "en"))
    lab_export = sub.add_parser("lab-export", help="Export offline dual-pane Fold Atlas HTML after prediction and invariant checks")
    lab_export.add_argument("spec", help="UTF-8 lab spec JSON file, or - for stdin")
    lab_export.add_argument("--overwrite", action="store_true")
    lab_export.add_argument("--language", choices=("zh", "en"))
    comp_atlas = sub.add_parser("comprehension-atlas", help="Export read-only 4D comprehension granularity Fold Atlas HTML for one course")
    comp_atlas.add_argument("course")
    comp_atlas.add_argument("--overwrite", action="store_true")
    comp_atlas.add_argument("--language", choices=("zh", "en"))
    ar_ann = sub.add_parser("ar-annotation", help="Safely write a valid AR-NNNN.annotation.md sidecar outside the journal")
    ar_ann.add_argument("reading_id")
    ar_ann.add_argument("file", help="UTF-8 Markdown file, or - for stdin")
    ar_ann.add_argument("--overwrite", action="store_true")
    ar_ann.add_argument("--language", choices=("zh", "en"))
    cloud_sync = sub.add_parser("cloud-sync", help="Validate and apply one explicit cloud event request")
    cloud_sync.add_argument("request", help="Explicit cloud.event.apply JSON; validates locally before a synced receipt")
    # validate-negative, governance-plan, governance-run and governance-review moved to the
    # development side with product governance (REL-030 §3.2, development/governance/).
    rebind = sub.add_parser("rebind-assets", help="Rebind asset paths for a committed request")
    rebind.add_argument("request_id")
    state = sub.add_parser("state", help="Read current state or explicitly refresh its snapshot")
    state.add_argument("--write", action="store_true")
    blob = sub.add_parser("blob", help="Store a file as a content-addressed instance blob")
    blob.add_argument("file")
    sub.add_parser("actions", help="List registered public actions")
    action = sub.add_parser("action", help="Read a curated request example, dependencies and implementation owner; never writes")
    action.add_argument("name", nargs="*")
    home = sub.add_parser("home", help="Compact current courses, reading, engagements and memory navigation")
    home.add_argument("--language", choices=("zh", "en"))
    reader = sub.add_parser("read", help="Read a view, reading-resume [AR], experience-terms [COURSE], experience FILE, course-method FILE, classroom-cooperation FILE, assessment-context FILE, submission-preflight FILE, preparation-dependencies ACTIVITY, page-revision-draft FILE or preparation-draft FILE without saving")
    reader.add_argument("section", nargs="?", default="memory")
    reader.add_argument("identity", nargs="?")
    reader.add_argument("--stream", choices=("transactions", "governance"), help="Select one stream for history reads")
    reader.add_argument("--as-of", help="Actual navigation day YYYY-MM-DD; defaults to today for rhythm")
    reader.add_argument("--sub-ref", help="Named problem within an exercise preparation slice")
    reader.add_argument("--step-context", metavar="FILE",
                        help="Inspect one authorized exercise choice with read learning-evidence ACTIVITY (JSON file or - for stdin)")
    reader.add_argument("--language", choices=("zh", "en"))
    book = reader.add_argument_group("reading-resume only")
    book.add_argument("--book", metavar="ID", help="Book edition identity within its reading activity")
    book.add_argument("--document", metavar="ID", help="Document within the selected edition")
    book.add_argument("--no-lookahead", action="store_true", help="Restrict retrieval to confirmed coverage before the stop")
    book.add_argument("--preview", choices=("off", "on_demand"), help="This request only")
    book.add_argument("--source", metavar="FILE", help="Verify an explicitly selected local original")
    book.add_argument("--notes", action="store_true", help="Return permitted reactions for this book and document")
    book.add_argument("--chapter")
    book.add_argument("--section", dest="book_section")
    book.add_argument("--material", metavar="ID", help="Select one explicitly requested source-bound reading aid")
    resume = sub.add_parser("resume", help="One snapshot with the exact stop, course contract, teacher and source plan")
    resume.add_argument("course")
    resume.add_argument("--session")
    resume.add_argument("--language", choices=("zh", "en"))
    for command in (resume, reader, con):
        command.add_argument("--exercise-mode", choices=("pause", "independent", "grade_only"),
                             help="Restrict this exercise pickup only (resume, teaching context, continuation or learning-evidence)")
    close_prepare = sub.add_parser("close-prepare", help="Read one snapshot for an activity closing review and an unsubmitted request template")
    close_prepare.add_argument("activity")
    compounding = sub.add_parser("compounding", help="Read scoped methods, actual uses, calibration and retest pointers from one snapshot")
    compounding.add_argument("scope_kind", choices=("course", "reading"))
    compounding.add_argument("identity")
    compounding.add_argument("--full", action="store_true", help="Expand all scoped cues; independent-work hint boundaries still apply")
    knowledge = sub.add_parser("knowledge", help="Read-only: a course's knowledge network around one record, or what it derives for migrated thoughts")
    kns = knowledge.add_subparsers(dest="knowledge_command", required=True)
    around = kns.add_parser("around", help="Records within one or two links of this one, nearest first, each with why")
    around.add_argument("kind")
    around.add_argument("identity")
    around.add_argument("--hops", type=int, default=2, choices=(1, 2))
    network = kns.add_parser("network", help="The character graph around the current block (or --block), widened on the learner's request")
    network.add_argument("course")
    network.add_argument("--block")
    network.add_argument("--up", type=int, default=3)
    network.add_argument("--down", type=int, default=1)
    migrated = kns.add_parser("migrated", help="Tags, cited records and activity derived for each migrated thought of a course")
    migrated.add_argument("course")
    verified = kns.add_parser("verification", help="Read longitudinal evidence for one knowledge anchor; an optional goal never writes mastery")
    verified.add_argument("course")
    verified.add_argument("anchor")
    verified.add_argument("--goal", help="JSON file with the actual policy_ref and target criteria")
    notebook = sub.add_parser("notebook", help="Rebuild the local readable memory/course/skill notebook")
    notebook.add_argument("--language", choices=("zh", "en"))
    notebook.add_argument("--governance", action="store_true", help="Refresh governance logs and indexes only")
    maintenance = sub.add_parser("maintenance-complete", help="Save one completed maintenance item and refresh its governance readers")
    maintenance.add_argument("request", help="UTF-8 gov.maintenance.complete request JSON")
    sub.add_parser("recover-legacy-issues", help="Repair legacy issue sections from retained originals in one journal transaction")
    tail = sub.add_parser("repair-tail", help="Report, or with --apply cut, an incomplete last journal line after backing up the log")
    tail.add_argument("--apply", action="store_true")
    tail.add_argument("--backup", help="Directory outside the instance for a full copy of the log")
    organize = sub.add_parser("organize", help="Move instance storage into _store without rewriting learning facts; run while other instance work is stopped")
    organize.add_argument("--write", action="store_true")
    skill = sub.add_parser("skill", help="Discover a task procedure or custom rule; does not execute it")
    skill.add_argument("identity", nargs="?")
    skill.add_argument("--language", choices=("zh", "en"))
    skill.add_argument("--category", choices=("builtin", "custom_rule", "legacy_reference"))
    skill.add_argument("--as-of", type=date.fromisoformat, metavar="YYYY-MM-DD",
                       help="Observation day for ordinary custom rule usage (default: today).")
    workflow = sub.add_parser("workflow", help="Read a short task loop; this never executes it")
    workflow.add_argument("name", nargs="?")
    workflow.add_argument("--language", choices=("zh", "en"))
    sub.add_parser("identity", help="Read the current instance identity")
    sub.add_parser("verification", help="Read full verification detail for this snapshot without a full asset audit")
    external = sub.add_parser("external", help="Inspect availability/drift or read one named external source")
    external.add_argument("operation", choices=("check", "read"))
    external.add_argument("identity")
    external.add_argument("--path", help="Explicit exported source file; does not rebind the reference")
    vocabulary = sub.add_parser("vocabulary", help="Vocabulary summary, search, export or local dashboard")
    vocabulary.add_argument("operation", choices=("summary", "page", "export"))
    vocabulary.add_argument("engagement")
    vocabulary.add_argument("--query", default="")
    vocabulary.add_argument("--as-of")
    vocabulary.add_argument("--output")
    vocabulary.add_argument("--full", action="store_true", help="Return full inventory and historical journal explicitly")
    vocabulary.add_argument("--language", choices=("zh", "en"))
    anki = sub.add_parser("anki", help="Explicit local Anki transport; never changes T2AG learning facts")
    ans = anki.add_subparsers(dest="anki_command", required=True)
    inbox = ans.add_parser("inbox")
    inbox.add_argument("--deck", help="Explicit literal deck; otherwise use this instance's saved configuration")
    add_note = ans.add_parser("add-note")
    add_note.add_argument("note", help="Prepared Anki note JSON; actual successful result must be recorded separately")
    private = sub.add_parser("private-review", help="Export only explicitly selected personal review views; never a public package")
    private.add_argument("destination")
    private.add_argument("selection", help="JSON object of entity kind to selected identities")
    private.add_argument("--write", action="store_true")
    private.add_argument("--language", choices=("zh", "en"))
    reading_receipt = sub.add_parser("reading-receipt", help="Resolve the actual persisted consumer behind a reading receipt")
    reading_receipt.add_argument("identity")
    illustration = sub.add_parser("illustration", help="Read a source-owned teaching substitute; not source-scan evidence")
    illustration.add_argument("identity")
    illustration.add_argument("--sources", action="store_true")
    figure_export = sub.add_parser("illustration-export", help="Export preserved TeX and HTML sources to a new directory; no PDF")
    figure_export.add_argument("identity")
    figure_export.add_argument("destination")
    cloud_instructions = sub.add_parser("cloud-instructions", help="Read classroom instructions for an explicitly enabled, current cloud baseline")
    cloud_instructions.add_argument("baseline")
    developer = sub.add_parser("developer", help="Opt-in developer checks, separate from classroom saving")
    ds = developer.add_subparsers(dest="developer_command", required=True)
    scan = ds.add_parser("scan-text")
    scan.add_argument("file")
    scan.add_argument("--quote", action="store_true")
    selection = ds.add_parser("test-plan")
    selection.add_argument("root")
    selection.add_argument("changed", nargs="+")
    selected_run = ds.add_parser("test-run")
    selected_run.add_argument("plan")
    tiered = ds.add_parser("test-tier", help="Run isolated quick or full test modules")
    tiered.add_argument("root")
    tiered.add_argument("--tier", choices=("quick", "full"), default="quick")
    tiered.add_argument("--module", action="append", default=[])
    tiered.add_argument("--jobs", type=int)
    tiered.add_argument("--verify-serial", action="store_true")
    history = sub.add_parser("history", help="List retained history or follow an old locator")
    history.add_argument("locator", nargs="?")
    history.add_argument("--stream", choices=("transactions", "governance"))
    export_context = sub.add_parser("context-export", help="Export saved context for one scope and identity")
    export_context.add_argument("scope")
    export_context.add_argument("identity")
    reading_export = sub.add_parser("reading-context-export", help="Export reading context for one attributed event")
    reading_export.add_argument("activity_id")
    reading_export.add_argument("event_id")
    reading_export.add_argument("generated_at")
    evidence = sub.add_parser("evidence", help="Read stored evidence by its SHA-256 digest")
    evidence.add_argument("sha256")
    evidence.add_argument("--output")
    dist = sub.add_parser("package", help="Build a verified runtime distribution from source")
    dist.add_argument("root")
    dist.add_argument("output")
    dist.add_argument("--private-terms", help="Local file of terms that must not ship, one per line; not part of the package")
    verify_package = sub.add_parser("package-verify", help="Verify a runtime distribution without installing it")
    verify_package.add_argument("package")
    install = sub.add_parser("install", help="Install a runtime package into a new destination")
    install.add_argument("package")
    install.add_argument("destination")
    install.add_argument("--language", choices=("zh", "en"), required=True)
    upgrade = sub.add_parser("upgrade", help="Build an upgraded installation in a new destination")
    upgrade.add_argument("package")
    upgrade.add_argument("current_installation")
    upgrade.add_argument("destination")
    upgrade.add_argument("--allow-active-session", action="store_true")
    upgrade.add_argument("--maintenance-reason")
    upgrade.add_argument("--compatibility", help="JSON receipt from a candidate compatibility rehearsal")
    lite = sub.add_parser("lite", help="Preview or export a portable Lite learning tree")
    lite.add_argument("root")
    lite.add_argument("destination")
    lite.add_argument("--write", action="store_true")
    lite.add_argument("--private-terms", help="Local file of terms that must not ship, one per line")
    okf = sub.add_parser("okf", help="Preview or export an OKF 0.2 bundle")
    okf.add_argument("root")
    okf.add_argument("--destination")
    okf.add_argument("--course-definition")
    okf.add_argument("--write", action="store_true")
    okf.add_argument("--private-terms", help="Local file of terms that must not ship, one per line")
    okf_check = sub.add_parser("okf-check", help="Check an OKF 0.2 bundle")
    okf_check.add_argument("bundle")
    okf_check.add_argument("--private-terms", help="Local file of terms that must not ship, one per line")
    projection_rollback = sub.add_parser("projection-rollback", help="Preview or apply rollback using a projection receipt")
    projection_rollback.add_argument("destination")
    projection_rollback.add_argument("receipt")
    projection_rollback.add_argument("--write", action="store_true")
    guide = sub.add_parser("guide", help="Export a language-specific portable guide")
    guide.add_argument("root")
    guide.add_argument("destination")
    guide.add_argument("--language", choices=("zh", "en"), required=True)
    assets = sub.add_parser("assets", help="Inspect, cache or prewarm source assets")
    ats = assets.add_subparsers(dest="asset_command", required=True)
    pdf = ats.add_parser("inspect")
    pdf.add_argument("source_id")
    warm = ats.add_parser("prewarm")
    warm.add_argument("source_id")
    warm.add_argument("pages", nargs="+", type=int)
    warm.add_argument("--dpi", type=int, default=300)
    warm.add_argument("--repair", action="store_true")
    warm.add_argument("--workers", type=int, default=1, help="Bound page rendering processes. Use 1 for serial rendering.")
    warm.add_argument("--memory-budget-mb", type=int, help="Estimated memory limit for concurrent renders")
    layout = ats.add_parser("layout")
    layout.add_argument("source_id")
    layout.add_argument("pages", nargs="+", type=int)
    ats.add_parser("cache")
    gc = ats.add_parser("gc")
    gc.add_argument("--keep", action="append", default=[])
    gc.add_argument("--older-than-seconds", type=int, default=86400)
    gc.add_argument("--apply-plan")
    migration = sub.add_parser("migrate", help="Export, verify, import or inspect legacy migration data")
    ms = migration.add_subparsers(dest="migration_command", required=True)
    export = ms.add_parser("export")
    export.add_argument("source")
    export.add_argument("package")
    verify = ms.add_parser("verify")
    verify.add_argument("package")
    imp = ms.add_parser("import")
    imp.add_argument("package")
    ms.add_parser("report")
    history = ms.add_parser("history")
    history.add_argument("--kind")
    history.add_argument("--course")
    return p


# Commands that never open an instance; they keep working without one.
INSTANCE_FREE = {"token-estimate", "cost-summary", "actions", "action", "anki", "developer", "okf-check", "projection-rollback",
                 "package", "package-verify", "install", "upgrade", "lite", "okf", "guide", "workflow"}


def _private_terms(path):
    """Terms that must not ship (COV-1 B4-40). The list lives in a local file outside every package and repository."""
    if not path:
        return ()
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return tuple(line.strip() for line in lines if line.strip() and not line.strip().startswith("#"))


def _installed_instance():
    """The instance named by installation.json beside this code (a runtime), or None (development, snapshots)."""
    installation = Path(__file__).resolve().parents[1] / "installation.json"
    if not installation.is_file():
        return None
    try:
        data = json.loads(installation.read_text(encoding="utf-8"))
    except ValueError:
        data = None
    require(isinstance(data, dict), "INSTALLATION_INVALID", "installation.json beside this code is not a JSON object; pass --instance.")
    path = data.get("instance_path")
    # A relative path belongs to the runtime directory, not to the caller's working directory.
    return str(installation.parent / path) if path else str(installation.parent / "instance")


def _instance(args):
    """Resolve --instance without falling back to the working directory, and never create one on a read.

    An instance is created only by init and migrate import (SAFE-1 D1)."""
    migration_command = getattr(args, "migration_command", None)
    free = args.command in INSTANCE_FREE or migration_command in ("export", "verify")
    if free and not (args.command == "workflow" and args.instance is not None):
        return args.instance or "instance"  # never opened by these commands
    path = args.instance if args.instance is not None else _installed_instance()
    require(path is not None, "INSTANCE_REQUIRED",
            "Pass --instance <logical instance root>; no installation.json beside this code names one.")
    if args.command != "init" and migration_command != "import":
        from t2ag_next.core.journal import Journal
        require(Journal(path).log_path.is_file(), "NOT_INITIALIZED",
                "No initialized instance at this path; nothing was created. Check --instance or run init.")
    return path


def _reading_operation(request):
    """Select the normal reading receipt even for a mixed batch or a failed step."""
    if not isinstance(request, dict):
        return False
    action = request.get("action")
    payload = request.get("payload")
    payload = payload if isinstance(payload, dict) else {}
    if action == "__journal_batch__" or action is None:
        steps = payload.get("steps") if action else request.get("steps")
        return isinstance(steps, list) and any(_reading_operation(step) for step in steps)
    anchor = payload.get("anchor")
    return (action in ("reading.create", "reading.resources.append", "reading.note.record", "reading.transition",
                       "reading.progress.record", "reading.preferences.set")
            or (action == "time.record" and isinstance(anchor, dict) and anchor.get("anchor_kind") == "reading"))


def _reading_receipt(result, request):
    from t2ag_next.projections.reading_resume import compact_receipt
    receipt = compact_receipt(result, request)
    # Keep the same minimal success flag on submission, lookup and replay.
    receipt["learner"] = {"saved": bool(receipt.get("verified") and receipt.get("persistence") == "committed")}
    return receipt


def _visible_error(args, result):
    request = getattr(args, "_submitted_request", None)
    if (_reading_operation(request)
            or (args.command == "read" and args.section == "reading-resume")
            or (args.command == "lookup" and not args.include_request and getattr(args, "_reading_lookup", False))):
        from t2ag_next.projections.reading_resume import compact_error
        if isinstance(request, dict):
            result = {**result, "request_id": request.get("request_id")}
        return compact_error(result)
    return result


def run(args):
    command = args.command
    explicit_instance = args.instance is not None
    # Pure catalog paths resolve before the instance and import no service or Journal.
    if command in {'actions', 'action'}:
        from t2ag_next.guides.action_guide import get_guide
        from t2ag_next.guides.action_catalog import ACTION_OWNERS
        if command == 'actions':
            from t2ag_next.action_registry import CURRENT
            return {'version': __version__, 'rules_version': CURRENT, 'actions': sorted(ACTION_OWNERS),
                    'guidance': 'action <name> [<name> ...] for curated examples'}
        names = args.name
        return get_guide(names[0] if names else None) if len(names) <= 1 else {'actions': [get_guide(name) for name in names]}
    if command == 'workflow' and not explicit_instance:
        from t2ag_next.guides.workflows import get_workflow, list_workflows
        from t2ag_next.core.localization import resolve_language
        display = resolve_language(None, args.language, default='en')
        return get_workflow(args.name, display['language']) if args.name else {
            'workflows': list_workflows(display['language']), 'display_language': display}
    if command == 'skill':
        builtin = args.identity and ('/' not in args.identity or args.identity.startswith('builtin/'))
        pure = not explicit_instance and (
            ((builtin or args.category == 'builtin') and (args.language or _installed_instance() is None))
            or (not args.identity and args.category is None and _installed_instance() is None))
        if pure:
            from t2ag_next.guides.skills import get_skill, list_skills
            from t2ag_next.core.localization import resolve_language
            display = resolve_language(None, args.language, default='en')
            return get_skill(args.identity, language=display['language']) if args.identity else {
                'skills': list_skills(language=display['language'], category='builtin'),
                'scope': 'builtin', 'display_language': display}
    if command == "classroom-reply":
        from t2ag_next.service.classroom_reply import prepare_reply, stage_reply
        request = parse_json(sys.stdin.read()) if args.request == "-" else _json_file(args.request)
        prepared = prepare_reply(request)
        if prepared["kind"] == "pause":
            return prepared
        return stage_reply(_instance(args), prepared)
    if command == "doctor" and getattr(args, "semantics", None) is not None:
        from t2ag_next.core.journal import Journal
        from t2ag_next.core.localization import resolve_language
        from t2ag_next.service.doctor import doctor_semantics
        state = None
        inst_path = args.instance if args.instance is not None else _installed_instance()
        if args.instance is not None:
            resolved = _instance(args)
            state = Journal(resolved).read_state()
        elif inst_path is not None and Journal(inst_path).log_path.is_file():
            state = Journal(inst_path).read_state()
        lang = resolve_language(state, getattr(args, "language", None), default="zh")["language"]
        code = None if args.semantics == "*" else args.semantics
        return doctor_semantics(code, language=lang)
    args.instance = _instance(args)
    from t2ag_next.core.journal import Journal
    if command == "personal-maintenance":
        from t2ag_next.core.continuity_store import backup_private, recover_private, restore_private
        operations = {"backup": backup_private, "recover": recover_private, "restore": restore_private}
        return operations[args.operation](args.instance)
    if command == "personal":
        from t2ag_next.service.personal import change, owner_view
        if args.request is None:
            return owner_view(args.instance)
        request = parse_json(sys.stdin.read()) if args.request == "-" else _json_file(args.request)
        require(isinstance(request, dict), "INVALID_REQUEST", "A personal request must be an object.")
        if set(request) == {"query"}:
            query = request["query"]
            require(isinstance(query, dict)
                    and set(query) <= {"id", "type", "status", "recipient", "scope", "reference", "erase_scope"},
                    "INVALID_REQUEST", "Supply supported owner query fields.")
            return owner_view(args.instance, **query)
        # Keep only the opaque lookup key for an interrupted private write.
        request_id = request.get("request_id")
        if (request.get("action") == "personal.change" and isinstance(request_id, str)
                and len(request_id) == 32 and all(c in "0123456789abcdef" for c in request_id)):
            args._submitted_request = {"action": "personal.change", "request_id": request_id}
        return change(args.instance, request)
    if command == "read":
        require(not args.exercise_mode or args.section in ("continuation", "learning-evidence"),
                "INVALID_PAYLOAD", "Exercise mode applies only to continuation or learning-evidence reads.")
        options = {"book_id": args.book, "document_id": args.document,
                   "no_lookahead": args.no_lookahead, "preview": args.preview,
                   "source": args.source, "notes": args.notes, "chapter": args.chapter,
                   "section": args.book_section, "material": args.material}
        # A failed selection must never fall through to the full evidence view.
        selection = getattr(args, "step_context", None)
        if selection is not None:
            require(args.section == "learning-evidence" and args.identity and selection.strip()
                    and all(v is None for v in (args.stream, args.as_of, args.sub_ref))
                    and all(v is None or v is False for v in options.values()),
                    "INVALID_PAYLOAD", "Use read learning-evidence ACTIVITY --step-context FILE without other view selectors.")
            from t2ag_next.service.exercise_choice import inspect_choice
            payload = parse_json(sys.stdin.read()) if selection == "-" else _json_file(selection)
            require(isinstance(payload, dict), "INVALID_PAYLOAD", "Select one exercise step with a JSON object.")
            return inspect_choice(Journal(args.instance).read_snapshot(), args.identity, payload,
                                  mode=args.exercise_mode)
        if args.section == "reading-resume":
            from t2ag_next.projections.reading_resume import resume
            require(not any((args.stream, args.as_of, args.sub_ref)), "INVALID_PAYLOAD",
                    "Reading continuation uses the current reading activity and its document.")
            require(args.notes or (args.chapter is None and args.book_section is None), "INVALID_PAYLOAD",
                    "Use --notes with a chapter or section filter.")
            # Read the same checked snapshot without loading the write registry or other views.
            return resume(Journal(args.instance).read_state(), args.identity, **options)
        require(all(v is None or v is False for v in options.values()), "INVALID_PAYLOAD",
                "Book and disclosure options apply only to read reading-resume.")
        if args.section in ("assessment-context", "submission-preflight", "course-method", "classroom-cooperation"):
            require(args.identity and not any((args.stream, args.as_of, args.sub_ref)), "INVALID_PAYLOAD",
                    "Use a JSON file or - with the current learning snapshot.")
            payload = parse_json(sys.stdin.read()) if args.identity == "-" else _json_file(args.identity)
            require(isinstance(payload, dict), "INVALID_PAYLOAD", "Use one JSON object.")
            if args.section == "assessment-context":
                from t2ag_next.service.assessment_context import assessment_context
                journal = Journal(args.instance)
                state = journal.read_state()
                return assessment_context(state, payload, instance_id=journal.last_verification["instance_id"])
            if args.section == "submission-preflight":
                from t2ag_next.service.submission_preflight import preflight_submission
                return preflight_submission(Journal(args.instance).read_state(), payload)
            from t2ag_next.service.course_methods import query_classroom, query_methods
            query = query_methods if args.section == "course-method" else query_classroom
            return query(Journal(args.instance).read_state(), payload)
        if args.section in ("experience", "experience-terms"):
            require(not any((args.stream, args.as_of, args.sub_ref)), "INVALID_PAYLOAD",
                    "Experience queries use the current learning snapshot.")
            if args.section == "experience-terms":
                from t2ag_next.domains.experience_terms import term_view
                return term_view(Journal(args.instance).read_state(), args.identity)
            require(bool(args.identity), "INVALID_PAYLOAD",
                    "Use read experience FILE with a specific teaching decision or correction.")
            from t2ag_next.service.teacher_experience_query import query_experience
            payload = _json_file(args.identity)
            require(isinstance(payload, dict), "INVALID_PAYLOAD", "Use a JSON object for the decision.")
            return query_experience(Journal(args.instance).read_state(), payload)
    if command == "token-estimate":
        from t2ag_next.guides.token_estimate import estimate
        if args.plan:
            return estimate(_json_file(args.plan), base_dir=Path(args.plan).resolve().parent)
        return estimate({"stages": [{"name": "supplied text", "files": args.file}]})
    from t2ag_next import service
    if command == "init":
        profile = _json_file(args.profile) if args.profile else {}
        require(isinstance(profile, dict), "PROFILE", "Profile must be an object.")
        profile.setdefault("language", args.language)
        require(profile["language"] == args.language, "LANGUAGE_CONFLICT", "Profile and selected edition language differ.")
        profile.setdefault("facts_status", "not_provided")
        store = Journal(args.instance)
        new_instance = not store.log_path.exists()
        from t2ag_next.core.dualchain_migration import initialize_instance
        result = initialize_instance(args.instance, profile)
        from t2ag_next.core.instance_layout import organize
        result["layout"] = organize(args.instance)
        from t2ag_next.domains.student.teachers import apply_builtin_defaults
        # Built-in teacher T001 and the shared overlay, only on an instance that has none yet.
        result["builtin_teachers"] = apply_builtin_defaults(Journal(args.instance), args.language) is not None
        from t2ag_next.core.anki_config import DEFAULT_DECKS, write_deck_config_if_absent
        # Only a new genesis may gain defaults; an existing instance needs its own configuration.
        if new_instance:
            result['anki_config_created'] = write_deck_config_if_absent(args.instance, DEFAULT_DECKS)
        return result
    if command == "organize":
        from t2ag_next.core.instance_layout import organize, resolve
        if args.write:
            return organize(args.instance)
        layout = resolve(args.instance)
        store = Journal(args.instance)
        state = store.read_state()
        return {"ok": True, "write": False, "organized": layout.organized,
                "revision": state["revision"], "instance_id": store.last_verification["instance_id"],
                "storage_path": str(layout.storage_path),
                "next_action": "Stop other instance work, run organize --write, then notebook."}
    if command == "act":
        request = parse_json(sys.stdin.read()) if args.request == "-" else _json_file(args.request)
        args._submitted_request = request
        execute = service.execute_batch if args.batch else service.execute
        result = execute(args.instance, request)
        if args.telemetry and not result.get("replayed"):
            from t2ag_next.service.batch_dispatch import _append_telemetry
            try:
                result["telemetry"] = _append_telemetry(args.instance, _json_file(args.telemetry), request["request_id"])
            except (DomainError, OSError) as error:
                result["telemetry"] = {"ok": False, "status": "failed", "code": getattr(error, "code", "STORAGE_IO_ERROR"),
                                       "message": str(error)}
        if _reading_operation(request):
            return _reading_receipt(result, request)
        return result
    if command == "maintenance-complete":
        request = _json_file(args.request)
        args._submitted_request = request
        require(request.get('action') == 'gov.maintenance.complete', 'MAINTENANCE_ACTION',
                'Use an explicit gov.maintenance.complete request.')
        return service.execute(args.instance, request)
    if command == "repair-tail":
        return Journal(args.instance).repair_tail(args.backup, apply=args.apply)
    if command == "recover-legacy-issues":
        from t2ag_next.service.issue_recovery import recover_legacy_issues
        return recover_legacy_issues(args.instance)
    if command == "lookup":
        receipt = Journal(args.instance, stream=args.stream).lookup(args.request_id, include_request=True)
        if receipt is not None and not args.include_request:
            submitted = receipt.pop("request")
            if _reading_operation(submitted):
                args._reading_lookup = True
                receipt = _reading_receipt(receipt, submitted)
        from t2ag_next.service.course_methods import public_receipt
        return {"receipt": public_receipt(receipt)}
    if command == "teaching-export":
        from t2ag_next.projections.views import export_teaching_body
        return export_teaching_body(args.instance, args.block, language=args.language)
    if command == "inquiry-export":
        from t2ag_next.projections.dialogue_export import export_inquiries
        return export_inquiries(args.instance, language=args.language)
    if command == "lesson-export":
        from t2ag_next.projections.lesson_log import export_lesson_log
        return export_lesson_log(args.instance, args.activity, language=args.language)
    if command == "lesson-separate":
        from t2ag_next.projections.lesson_log import migrate_lesson_reader
        return migrate_lesson_reader(args.instance, args.activity, _json_file(args.plan), language=args.language)
    if command == "lesson-stage":
        from t2ag_next.projections.lesson_log import stage_lesson_body
        return stage_lesson_body(args.instance, args.ticket, language=args.language,
                                 page_turn=_json_file(args.page_turn) if args.page_turn else None)
    if command == "source-edition-check":
        from t2ag_next.core.model import fields, get
        from t2ag_next.domains.course.learning import validate_current_page, validate_edition_check
        receipt = parse_json(sys.stdin.read()) if args.receipt == "-" else _json_file(args.receipt)
        if isinstance(receipt, dict) and "receipts" in receipt:
            from t2ag_next.service.source_preparation import check_source_editions
            require(set(receipt) == {"receipts"}, "RECEIPT_COVERAGE",
                    "For a batch supply only the receipts array. Submit a single page separately.")
            return check_source_editions(Journal(args.instance).read_state(), receipt["receipts"])
        fields(receipt, "page_id")
        state = Journal(args.instance).read_state()
        page = validate_current_page(state, receipt["page_id"])
        source = get(state, "source", page["source_id"])
        from t2ag_next.service.source_preparation import source_delivery_candidate
        return {"page_id": receipt["page_id"], "read_only": True,
                "delivery": source_delivery_candidate(state, receipt["page_id"]),
                **validate_edition_check(page, receipt, source["content_sha256"])}
    if command == "cost-summary":
        payload = _json_file(args.input)
        if isinstance(payload, dict) and payload.get("schema") == "t2ag.cost-summary.v2":
            from t2ag_next.guides.token_estimate import cost_summary_v2
            return cost_summary_v2(payload["records"], calibration=payload.get("calibration"))
        from t2ag_next.development import cost_summary
        return cost_summary(**payload)
    if command == "context":
        require(not args.exercise_mode or args.entry == "entry.teach", "INVALID_PAYLOAD",
                "Exercise mode is only available in a teaching context.")
        return service.context(args.instance, entry=args.entry, session_lane=args.lane, scope=args.scope,
                               session_id=args.session, level=args.level, language=args.language,
                               exercise_mode=args.exercise_mode)
    if command == "close-prepare":
        return service.prepare_close(args.instance, args.activity)
    if command == "host-usage":
        from t2ag_next.service.host_usage import run_host_usage
        report = dict(run_host_usage(
            args.instance,
            host=args.host,
            codex_home=args.codex_home,
            antigravity_home=args.antigravity_home,
            claude_home=args.claude_home,
            since=args.since,
            apply=args.apply,
        ))
        report.pop("candidates", None)
        return report
    if command == "inspect":
        from t2ag_next.domains.course.course_methods import PRIVATE_KINDS
        require(args.kind not in PRIVATE_KINDS, "METHOD_SCOPE",
                "Use read course-method or read classroom-cooperation with a scoped request.")
        require(args.kind != "personal", "PERSONAL_ACCESS", "Only the owner can review personal decisions via personal.")
        from t2ag_next.core.instance_layout import KIND_STREAMS, registered_stream_paths
        declared = KIND_STREAMS.get(args.kind)
        stream = args.stream or (declared if declared in {"transactions", "governance"} else "transactions")
        if not args.stream and stream == "governance" and stream not in registered_stream_paths(args.instance, include_missing=True):
            stream = "transactions"  # Read legacy mixed history without migrating it.
        state = Journal(args.instance, stream=stream).read_state()
        if args.identity:
            identity, data = service.resolve(state, args.kind, args.identity)
            entity = state["objects"][f"{args.kind}/{identity}"]
            return {"revision": state["revision"], **entity}
        return {"revision": state["revision"], "objects": [e for e in state["objects"].values() if e["kind"] == args.kind]}
    if command == "doctor":
        return service.doctor(args.instance, full=args.full, changed_kinds=args.changed, plan=_json_file(args.plan) if args.plan else None)
    if command == "lab-export":
        from t2ag_next.projections.lab_atlas import export_lab_atlas
        spec = parse_json(sys.stdin.read()) if args.spec == "-" else _json_file(args.spec)
        return export_lab_atlas(args.instance, spec, overwrite=args.overwrite, language=args.language)
    if command == "comprehension-atlas":
        from t2ag_next.projections.comprehension_ruler import export_comprehension_atlas
        return export_comprehension_atlas(args.instance, args.course, language=args.language, overwrite=args.overwrite)
    if command == "ar-annotation":
        from t2ag_next.projections.ar_sidecar import write_ar_annotation
        body = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8-sig")
        return write_ar_annotation(args.instance, args.reading_id, body, language=args.language, overwrite=args.overwrite)
    if command == "cloud-sync":
        from t2ag_next.service.cloud import sync_event
        request = _json_file(args.request)
        args._submitted_request = request
        return sync_event(args.instance, request)
    if command == "rebind-assets":
        return Journal(args.instance).rebind_assets(args.request_id)
    if command == "state":
        return service.refresh(args.instance, args.write)
    if command == "blob":
        return Journal(args.instance).put_file(args.file)
    if command == "read" and args.section in {"page-revision-draft", "preparation-draft"}:
        require(bool(args.identity), "READ_IDENTITY", "Supply a draft JSON file or - for stdin.")
        spec = parse_json(sys.stdin.read()) if args.identity == "-" else _json_file(args.identity)
        state = Journal(args.instance).read_state()
        if args.section == "page-revision-draft":
            from t2ag_next.service.source_preparation import draft_page_revisions
            return draft_page_revisions(state, spec)
        from t2ag_next.service.preparation_draft import draft_preparation
        return draft_preparation(state, spec)
    if command in ("home", "read", "resume", "notebook"):
        from t2ag_next.projections import views
        if command == "home":
            from t2ag_next.service.context import display_snapshot_locked
            store = Journal(args.instance)
            with store._lock():
                state = display_snapshot_locked(store, store._read_locked()[0])
            return {**views.home(state, language=args.language),
                    "stream_revisions": state.get("stream_revisions", {"transactions": state["revision"]})}
        if command == "read":
            return views.read(args.instance, args.section, args.identity, language=args.language,
                              sub_ref=args.sub_ref, as_of=args.as_of, stream=args.stream, exercise_mode=args.exercise_mode)
        if command == "resume":
            return views.resume(args.instance, args.course, session_id=args.session, language=args.language,
                                exercise_mode=args.exercise_mode)
        return views.write_notebook(args.instance, language=args.language, governance_only=args.governance)
    if command == "knowledge":
        if args.knowledge_command == 'verification':
            from t2ag_next.projections.views import verification
            return verification(args.instance, args.course, args.anchor, _json_file(args.goal) if args.goal else None)
        from t2ag_next.domains.course import knowledge
        state = Journal(args.instance).read_state()
        if args.knowledge_command == "around":
            return knowledge.around(state, args.kind, args.identity, args.hops)
        if args.knowledge_command == "network":
            from t2ag_next.core.model import get as get_object, DomainError as KnowledgeError
            course = get_object(state, "course", args.course)
            if args.up < 0 or args.down < 0: raise KnowledgeError("KNOWLEDGE_HOPS", "Hops are zero or more.")
            block = args.block or ((get_object(state, "cursor", course["current_activity_id"], False) or {}).get("block_id") if course.get("current_activity_id") else None)
            center = ("block", block) if block else ("activity", course.get("current_activity_id"))
            from t2ag_next.domains.compounding import recovery
            independent = recovery(state, course_id=args.course)["cue_policy"] == "pointers_only_during_independent_work"
            return {**knowledge.network_view(state, args.course, center, up=args.up, down=args.down, independent=independent,
                                             full_for=[center], require_center=True), "read_only": True}
        from t2ag_next.core.model import get
        get(state, "course", args.course)
        return {"course_id": args.course, "legacy_thoughts": knowledge.legacy_thoughts(state, args.course), "read_only": True}
    if command == "compounding":
        from t2ag_next.domains.compounding import recovery, DEFAULT_LIMIT
        state = Journal(args.instance).read_state()
        result = recovery(state, **{args.scope_kind + "_id": args.identity},
                          limit=None if args.full else DEFAULT_LIMIT)
        if args.full and args.scope_kind == "course" and result["cue_policy"] == "actionable_candidates":
            from t2ag_next.service import r5i
            student = state["objects"].get("student/current", {}).get("data", {})
            if "5" in r5i.enabled_items(student, args.identity):
                threads = r5i.thread_map(state, args.identity)
                if threads:
                    result["r5i"] = {"thread_map": threads}
        return result
    if command == "skill":
        from t2ag_next.guides.skills import list_skills, get_skill
        from t2ag_next.core.localization import resolve_language
        from t2ag_next.service.context import display_snapshot_locked
        store = Journal(args.instance)
        with store._lock():
            state = display_snapshot_locked(store, store._read_locked()[0])
        display = resolve_language(state, args.language)
        as_of = args.as_of or date.today()
        if args.identity:
            return get_skill(args.identity, state, language=display["language"], as_of=as_of)
        return {"skills": list_skills(state, language=display["language"], category=args.category, as_of=as_of),
                "display_language": display}
    if command == "workflow":
        from t2ag_next.guides.workflows import get_workflow, list_workflows
        from t2ag_next.core.localization import resolve_language
        state = Journal(args.instance).read_state() if explicit_instance else None
        display = resolve_language(state, args.language, default="en" if state is None else "zh")
        return get_workflow(args.name, display["language"]) if args.name else {"workflows": list_workflows(display["language"]), "display_language": display}
    if command == "identity":
        store = Journal(args.instance)
        from t2ag_next.domains.planning import first_run
        for _ in range(3):
            result = store.validate()
            state = store.read_state()
            if state["revision"] == result["revision"]:  # both reads describe the same revision
                return {"instance_id": result["instance_id"], "revision": result["revision"], "first_run": first_run(state)}
        raise DomainError("REVISION_MOVING", "The instance kept changing while identity was read; retry.")
    if command == "verification":
        store = Journal(args.instance)
        store.read_state()
        return store.last_verification
    if command == "external":
        from t2ag_next.domains.course import references
        from t2ag_next.core.model import get
        store = Journal(args.instance)
        state = store.read_state()
        return references.inspect_reference(get(state, "external", args.identity), args.path) if args.operation == "check" else references.read_source(store, state, args.identity, args.path)
    if command == "vocabulary":
        from t2ag_next.domains.student import vocabulary
        state = Journal(args.instance).read_state()
        if args.operation == "summary":
            result = vocabulary.summary(state, args.engagement, query=args.query, as_of=args.as_of)
            if args.full: return result
            roots = result.pop("roots")
            result["root_count"] = len(roots)
            matches = {i: d for i, d in roots.items() if args.query and args.query.casefold() in json.dumps(d, ensure_ascii=False).casefold()}
            result["matching_root_count"] = len(matches)
            result["roots"] = dict(list(matches.items())[:20])
            result["matching_word_count"] = len(result["words"])
            result["words"] = result["words"][:20]
            result["journal_count"] = len(result["journal"])
            result["journal"] = result["journal"][-5:]
            result.pop("legacy_journal_text", None)
            result["detail"] = "First 20 matching words/roots and latest 5 events; --full returns all retained records. No individual item text is truncated."
            return result
        if args.operation == "export":
            result = vocabulary.export_data(state, args.engagement)
            body = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            from t2ag_next.core.anki_config import read_deck_config
            body = vocabulary.render_html(state, args.engagement, as_of=args.as_of, language=args.language,
                                          decks=read_deck_config(args.instance))
        require(bool(args.output), "OUTPUT_REQUIRED", "Choose a new output file for the export or dashboard.")
        from t2ag_next.distribution import _destination
        path = _destination(args.output, args.instance)
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(body)
        return {"ok": True, "path": str(path), "revision": state["revision"], "source_changed": False}
    if command == "cloud-instructions":
        from t2ag_next.service.cloud import classroom_instructions
        return classroom_instructions(args.instance, args.baseline)
    if command == "anki":
        try:
            from t2ag_next.domains.student.vocabulary import anki_read_inbox, anki_write_note
            if args.anki_command == "inbox":
                from t2ag_next.core.anki_config import DEFAULT_DECKS, read_deck_config
                named_instance = args.instance if explicit_instance else _installed_instance()
                deck = args.deck or (read_deck_config(named_instance).inbox if named_instance else DEFAULT_DECKS.inbox)
                return {"items": anki_read_inbox(deck=deck), "deck": deck, "local_learning_changed": False}
            return {**anki_write_note(_json_file(args.note)), "local_learning_changed": False,
                    "next_action": "Preserve this actual result with vocabulary.anki.record; an unknown transport result requires Anki inspection before retrying."}
        except OSError as error:
            failure = DomainError("ANKI_TRANSPORT", "Anki transport failed; inspect the actual Anki result before retrying.")
            failure.response = {**failure.as_dict(), "local_learning_changed": False, "external_result": "unknown",
                                "next_action": "Inspect Anki directly before retrying; no T2AG request was committed."}
            raise failure from error
    if command == "private-review":
        from t2ag_next.projections.private_projection import private_review_projection
        return private_review_projection(args.instance, args.destination, _json_file(args.selection), write=args.write, language=args.language)
    if command == "reading-receipt":
        from t2ag_next.domains.bridges.reading_bridge import resolve_receipt
        return resolve_receipt(args.instance, args.identity)
    if command in {"illustration", "illustration-export"}:
        from t2ag_next.domains.course import illustrations
        store = Journal(args.instance)
        state = store.read_state()
        if command == "illustration": return illustrations.view(store, state, args.identity, include_sources=args.sources)
        return illustrations.export_sources(store, state, args.identity, args.destination)
    if command == "developer":
        from t2ag_next.development import scan_text, test_plan, run_tests
        if args.developer_command == "test-tier":
            from t2ag_next.development import run_test_tier
            return run_test_tier(args.root, tier=args.tier, modules=args.module,
                                 jobs=args.jobs, verify_serial=args.verify_serial)
        if args.developer_command == "scan-text":
            return scan_text(Path(args.file).read_text(encoding="utf-8-sig"), sanitize=args.quote)
        if args.developer_command == "test-plan": return test_plan(args.root, args.changed)
        return run_tests(_json_file(args.plan))
    if command == "history":
        from t2ag_next.domains.course.continuity import history_index, resolve_history
        from t2ag_next.service.context import display_snapshot_locked
        store = Journal(args.instance, stream=args.stream or "transactions")
        with store._lock():
            state = store._read_locked()[0]
            if args.stream is None:
                state = display_snapshot_locked(store, state)
        result = resolve_history(state, args.locator) if args.locator else history_index(state)
        return {**result, "stream_revisions": state.get("stream_revisions", {args.stream or "transactions": state["revision"]})}
    if command == "context-export":
        from t2ag_next.domains.bridges.exchange import context_export
        return context_export(Journal(args.instance).read_state(), args.identity, args.scope)
    if command == "reading-context-export":
        from t2ag_next.domains.bridges.reading_bridge import context_export
        return context_export(Journal(args.instance).read_state(), args.activity_id, args.event_id, args.generated_at)
    if command == "evidence":
        data = Journal(args.instance).read_blob(args.sha256)
        if args.output:
            from t2ag_next.distribution import _destination
            path = _destination(args.output, args.instance)
            with path.open("xb") as f:
                f.write(data)
            return {"ok": True, "path": str(path), "bytes": len(data), "sha256": args.sha256}
        try:
            body = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            body = None
        return {"ok": True, "sha256": args.sha256, "bytes": len(data), "utf8_text": body,
                "next_action": None if body is not None else "Use --output to inspect original binary evidence."}
    if command == "okf-check":
        from t2ag_next.projections.distribution_projection import check_bundle
        return check_bundle(args.bundle, forbidden_terms=_private_terms(args.private_terms))
    if command == "projection-rollback":
        from t2ag_next.projections.distribution_projection import rollback_projection
        return rollback_projection(args.destination, args.receipt, write=args.write)
    if command in ("package", "package-verify", "install", "upgrade", "lite", "okf", "guide"):
        from t2ag_next import distribution
        if command == "package": return distribution.build_distribution(args.root, args.output, forbidden_terms=_private_terms(args.private_terms))
        if command == "package-verify": return distribution.verify_distribution(args.package)
        if command == "install": return distribution.install(args.package, args.destination, args.language)
        if command == "upgrade":
            compatibility = parse_json(Path(args.compatibility).read_bytes()) if args.compatibility else None
            return distribution.upgrade(args.package, args.current_installation, args.destination,
                allow_active_session=args.allow_active_session, maintenance_reason=args.maintenance_reason,
                compatibility=compatibility)
        if command == "lite": return distribution.lite_projection(args.root, args.destination, write=args.write, forbidden_terms=_private_terms(args.private_terms))
        if command == "guide": return distribution.build_guide(args.root, args.destination, args.language)
        return distribution.okf_export(args.root, args.destination, course_definition=_json_file(args.course_definition) if args.course_definition else None, write=args.write, forbidden_terms=_private_terms(args.private_terms))
    if command == "assets":
        from t2ag_next.service import assets
        if args.asset_command == "inspect": return assets.inspect_pdf(args.instance, args.source_id)
        if args.asset_command == "prewarm":
            budget = {} if args.memory_budget_mb is None else {"memory_budget_mb": args.memory_budget_mb}
            return assets.prewarm_pages(args.instance, args.source_id, args.pages, dpi=args.dpi,
                                        repair=args.repair, workers=args.workers, **budget)
        if args.asset_command == "layout": return assets.layout_scan(args.instance, args.source_id, args.pages)
        if args.asset_command == "cache": return assets.inspect_cache(args.instance)
        return assets.gc_cache(args.instance, keep_keys=args.keep, older_than_seconds=args.older_than_seconds, dry_run=args.apply_plan is None, expected_plan_sha256=args.apply_plan)
    if command == "migrate":
        from t2ag_next import migration
        if args.migration_command == "export":
            return migration.export_legacy(args.source, args.package)
        if args.migration_command == "verify":
            return migration.verify_package(args.package)
        if args.migration_command == "import":
            from t2ag_next.service.legacy_import import import_legacy_package
            return import_legacy_package(args.package, args.instance)
        if args.migration_command == "history":
            return migration.migration_history(args.instance, kind=args.kind, course_id=args.course)
        return migration.migration_report(args.instance)
    raise DomainError("COMMAND", "Unknown command.")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = run(args)
        if isinstance(result, dict) and result.get("format") == "markdown":
            print(result["body"])
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if not isinstance(result, dict) or result.get("ok", True) else 1
    except DomainError as e:
        from t2ag_next.service.execute import error_response
        result = getattr(e, 'response', None) or error_response(e, request=getattr(args, '_submitted_request', None))
        print(json.dumps(_visible_error(args, result), ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, KeyError) as e:
        # An unexpected failure may have followed durable publication. The caller
        # must resolve the original request ID before retrying a changed request.
        result = {"ok": False, "code": "OPERATION_FAILED", "message": str(e), "persistence": "unknown",
                  "next_action": "For an act request, lookup its original request_id before retrying."}
        from t2ag_next.service.error_dispositions import error_navigation
        request = getattr(args, '_submitted_request', None)
        request = request if isinstance(request, dict) else {}
        try:
            result.update(error_navigation('OPERATION_FAILED', action=request.get('action'),
                                          request_id=request.get('request_id'), write_status='unknown'))
        except (DomainError, OSError, ValueError, TypeError, KeyError):
            pass  # Preserve the original unknown outcome even if guidance is unavailable.
        print(json.dumps(_visible_error(args, result), ensure_ascii=False, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
