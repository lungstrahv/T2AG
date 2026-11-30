# A synthetic English first lesson

This example uses a one-page, original text about average speed. It creates a **new isolated instance** and calls only public CLI commands. It does not access an existing learner, a source book or an external service. Run it from the source root or an installed runtime directory with Python 3.11 or newer. [User guide](user-guide.en.md) · [Action requests](action-guide.md)

The example demonstrates mechanical behavior. Every learner statement and delivery reference is a labeled synthetic fixture. Printing text, setting `actor.role` or obtaining a passing assertion does **not** prove that an LLM interpreted a real learner, that a human accepted a plan or that a learner received a lesson. During actual use, the agent must read the materials, display the plan and explanation, interpret the real reply, select its authorized effects and retain that reply's actual reference.

## What the journey shows

| Stage | Public operations | Observable result |
| --- | --- | --- |
| First plan | `planning.conditions.record`, `planning.propose`, `planning.present`, `planning.confirm` | Missing time stays unknown; the complete editable plan is displayed before its synthetic acceptance creates the planned course. |
| Source and preparation | `source.register`, `page.register`, `scope.create`, `lessonmap.create`, `preparation.create` | The actual synthetic source is retained and mapped to the lesson. The entire one-page source qualifies for the short-source exception. |
| Current teaching | `session.start`, `read source-page`, `scan.record`, `session.opening`, `ticket.issue`, `read teaching-body`, `block.present`, `lesson-export` | Current source text is read separately from preparation. The full saved explanation is displayed, its presentation is recorded, and the fixed lesson reading file is refreshed with the presented block. |
| Answer and save | `comprehension.assess`, `feeling.record`, `activity.save`, `resume`, `lesson-export` | The answer and judgment are saved and included in the same lesson reading file; the unresolved parking question and pending note survive. The activity remains ongoing with the block's confirmation gate open (`confirmation`, next action `resolve_question`). |
| Independent cloud note | Configuration, baseline, `cloud.event.import`, `cloud.event.apply` with `retain_only` | A previously unapplied event is retained. Even though it reports 15 minutes and a completion claim, the only written object is that event. |

The synthetic source says:

> Average speed is total distance divided by total elapsed time. A car travels 60 km in 2 hours, including a stop: its average speed is 30 km/h.

The explanation uses the whole start-to-finish interval, including the stop. The recorded answer correctly gives 30 km/h; that correctness does not authorize another block. The learner then asks why a parking stop counts, so saving leaves the question pending and does not close the lesson.

For cloud retention, the sample statement is: “Keep this cloud note only. Do not move my stopping point, count its time, create learning candidates or close anything.” The selected formal mode is `retain_only`. Its full effect is preservation of the event and its retention decision; local cursor, activity/course status, statistics, completion, mastery and next-block permission stay unchanged. `evidence_only` is unsuitable for this statement because it can record reported time and candidates. `cloud-sync` is not used for pure retention. This case starts with an imported **unapplied** event; it does not undo a previous application.

## Run the public-command example

Save the following code as `english-walkthrough.py`, then run:

```console
python english-walkthrough.py ./english-example
```

The destination must not exist. The script preserves its synthetic instance and exact request files for review and prints their location. It never removes or reuses an existing directory. Every command runs in a fresh process. The numbered action examples come from the installed `action` help; versions are read from their named dependencies instead of guessed from a global revision.

```python
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit("Usage: python english-walkthrough.py <new-example-directory>")
destination = Path(sys.argv[1]).resolve()
destination.mkdir(parents=True, exist_ok=False)
instance = destination / "instance"
requests = destination / "requests"
requests.mkdir()

def cli(*args, raw=False):
    command = [sys.executable, "-X", "utf8", "-m", "t2ag_next",
               "--instance", str(instance), *args]
    result = subprocess.run(command, capture_output=True, text=True,
                            encoding="utf-8")
    if result.returncode:
        raise RuntimeError(result.stderr or result.stdout)
    return result.stdout if raw else json.loads(result.stdout)

def inspect(kind, identity):
    return cli("inspect", kind, identity)

def expected(*names):
    result = {}
    for name in names:
        kind, identity = name.split("/", 1)
        result[name] = inspect(kind, identity)["version"]
    return result

def submit(request):
    path = requests / (request["request_id"] + ".json")
    path.write_text(json.dumps(request, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    result = cli("act", str(path))
    assert result["persistence"] == "committed", result
    original = cli("lookup", request["request_id"], "--request")["receipt"]
    assert original["revision"] == result["revision"]
    return result

def synthetic(action, payload, names=(), text="Record synthetic example evidence."):
    return submit({
        "request_id": "english-example-" + action,
        "action": action, "payload": payload,
        "actor": {"role": "student", "source": "synthetic-english-walkthrough",
                  "text": text},
        "expected": expected(*names),
    })

cli("init", "--language", "en")
sequence = cli("action")["textbook_sequence"]
for name in sequence:
    guide = cli("action", name)
    request = deepcopy(guide["example_request"])
    request["expected"] = expected(
        *(item["object"] for item in guide["existing_dependencies"]))
    if name in {"planning.present", "planning.confirm"}:
        plan = inspect("learning_plan", "plan-demo")["data"]
        request["payload"]["proposal_sha256"] = plan["proposal_sha256"]
        if name == "planning.present":
            print("\nCOMPLETE EDITABLE SYNTHETIC PLAN\n" + plan["body"])
            request["payload"]["presented_body"] = plan["body"]
    if name in {"preparation.create", "scan.record"}:
        print("\nCOMPLETE SOURCE PAGE: " + name)
        print(cli("read", "source-page", "page-demo", raw=True))
    if name == "session.opening":
        print(request["payload"]["overview"])
        print(request["payload"]["knowledge_tree"])
    if name == "block.present":
        print("\nCOMPLETE SAVED EXPLANATION\n" +
              cli("read", "teaching-body", "DEMO/L1/b1", "--language", "en", raw=True))
    submit(request)
    if name == "block.present":
        exported = cli("lesson-export", "DEMO/L1", "--language", "en")
        assert exported["saved_facts_changed"] is False
        assert exported["current_block"]["block_id"] == "DEMO/L1/b1"
        lesson_path = exported["path"]
        print("\nLESSON READING FILE: " + lesson_path)
        print(Path(exported["path"]).read_text(encoding="utf-8"))
    if name == "comprehension.assess":
        stop = cli("resume", "DEMO", "--session", "session-demo")
        assert stop["cursor"]["waiting_for"] == "confirmation"

saved = cli("resume", "DEMO", "--session", "session-demo")
assert saved["cursor"]["waiting_for"] == "confirmation"
assert "parking stop" in json.dumps(saved["saved_note"])
assert inspect("activity", "DEMO/L1")["data"]["status"] == "ongoing"
block = inspect("block", "DEMO/L1/b1")["data"]
assert block["responses"][0]["answer"].startswith("Divide the total 60 km")
assert block["judgments"][0]["verdict"] == "correct"
refreshed = cli("lesson-export", "DEMO/L1", "--language", "en")
assert refreshed["path"] == lesson_path
assert refreshed["saved_facts_changed"] is False
print("\nRECOVERED CLASSROOM\n" + cli("read", "classroom", "DEMO/L1", raw=True))

# Explicit independent exchange is only for this synthetic scenario.
synthetic("bridge.configure", {
    "instance_id": cli("identity")["instance_id"],
    "instance_kind": "personal_instance", "trusted_sources": ["synthetic-cloud"],
})
synthetic("bridge.pause", {"paused": False}, ("bridge/current",))
synthetic("cloud.compatibility.configure", {"enabled": True}, ("bridge/current",),
          "Enable independent exchange for this synthetic example only.")
target = ("bridge/current", "course/DEMO", "activity/DEMO/L1", "cursor/DEMO/L1")
synthetic("cloud.baseline.create", {
    "id": "baseline-demo", "course_id": "DEMO", "activity_id": "DEMO/L1",
    "created_at": "2026-10-03T10:00:00-04:00",
}, target)
raw_event = """T2AG_SESSION_CLOSE
- protocol_version: T2AG-CLOUD-1
- session_id: CLOUD-DEMO-1
- closed_at: 2026-10-03T10:15:00-04:00
- t2ag_version: 0.3.0.dev2
- base_state_id: baseline-demo
- course: DEMO
- current_activity: lesson
- current_activity_id: L1
- resume_path: DEMO/L1
- lesson_context: Synthetic independent note
- duration_minutes: 15
- source_evidence: Synthetic average-speed text
- covered: Reported discussion of elapsed time
- completed: Reported completion; not locally verified
- confirmation_state: pending
- pending_checkpoint: Parking-time question
- mastery_evidence: Reported answer; not locally assessed
- open_questions: Why does a parking stop count?
- mistakes_to_retest: NONE
- student_state_note: Synthetic example only
- exact_stop: Reported later position; do not adopt
- next_first_action: Compare with the saved local question
- files_to_update: NONE
- privacy_scope: uploaded_project_only
- sync_status: pending
END_T2AG_SESSION_CLOSE"""
synthetic("cloud.event.import", {"raw": raw_event, "source_identity": "synthetic-cloud"},
          (*target, "cloud_baseline/baseline-demo"))
event = inspect("cloud_event", "CLOUD-DEMO-1")["data"]
assert event["status"] == "candidate"
before = {name: inspect(*name.split("/", 1)) for name in target[1:]}
before_counts = {kind: cli("inspect", kind)["objects"]
                 for kind in ("timespan", "cloud_candidate", "cloud_sync_receipt")}
receipt = synthetic("cloud.event.apply", {
    "id": "CLOUD-DEMO-1", "event_sha256": event["block"]["sha256"],
    "mode": "retain_only",
}, ("bridge/current", "cloud_event/CLOUD-DEMO-1"),
    "Keep this cloud note only. Do not move my stopping point, count its time, "
    "create learning candidates or close anything.")
assert [(item["kind"], item["id"]) for item in receipt["effects"]] == [
    ("cloud_event", "CLOUD-DEMO-1")]
for name, original in before.items():
    current = inspect(*name.split("/", 1))
    assert (current["version"], current["data"]) == (original["version"], original["data"])
for kind, original in before_counts.items():
    assert cli("inspect", kind)["objects"] == original
retained = inspect("cloud_event", "CLOUD-DEMO-1")["data"]
assert retained["status"] == "retained"
assert retained["block"]["raw"] == raw_event
assert "application" not in retained
print("\nPURE RETENTION EFFECTS\n" + json.dumps(
    retained["retention_decision"]["effect_semantics"], indent=2))
print("\nPASS: plan, source, saved explanation, question stop and pure retention.")
print("Synthetic files preserved at: " + str(destination))
```

To inspect the result later, substitute the printed absolute instance path:

```console
python -m t2ag_next --instance <example-instance> resume DEMO --session session-demo
python -m t2ag_next --instance <example-instance> lesson-export DEMO/L1 --language en
python -m t2ag_next --instance <example-instance> read teaching-body DEMO/L1/b1 --language en
python -m t2ag_next --instance <example-instance> inspect cloud_event CLOUD-DEMO-1
```

The lesson file is the normal reading entry; `teaching-export DEMO/L1/b1 --language en` remains available for a separate versioned block evidence file. The saved question still needs an actual explanation and learner response. Exporting, restarting a process or reading the recovered classroom does not establish learner reading, create fresh source-consumption evidence or grant next-block permission. To explore the separate question-resolution route, read the `continuation_sequence` returned by `action`; it is deliberately not executed here.

No notebook rebuild, course closure, mastery award or external transmission is part of this example. Read the [layout guide](instance-layout.en.md) before optional organization or notebook generation. A candidate's release acceptance separately requires testing the frozen installed package, compatibility boundaries and actual agent decisions; this script supplies only a reproducible public-command journey.
