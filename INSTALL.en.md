# Install, Initialize & Upgrade T2AG 0.5.2

> Overview: [`README.md`](README.md) · English Guide: [`en/README.md`](en/README.md) · 中文安装指南: [`INSTALL.md`](INSTALL.md)

---

## 1. Required Language Choice (No Default)

Before creating any runtime installation or personal instance, explicitly choose the edition language:

```text
Choose your language / 选择你的语言：
1. 中文 (zh)
2. English (en)
```

- **No default language**: T2AG never guesses your language from chat history, OS locale, or environment variables. Do not run write commands until `en` or `zh` is chosen explicitly.
- **Never overwrite existing targets**: Both the package archive path (`<path-to-package.zip>`) and the new runtime folder (`<path-to-runtime>`) must not exist yet. T2AG refuses to merge into or overwrite an existing directory so your study records stay protected.

---

## 2. Prerequisites

- **Python 3.11+** (Windows, macOS, or Linux).
- **Standard-library core**: Everyday lessons, three-stream ledgers, Markdown notebook generation, full health checks (`doctor`), passive token tracking (`host-usage`), and packaging/installation run on the **Python standard library alone—no third-party packages required**.
- **Optional extras** (install in a virtual environment only when needed):
  - `pip install ".[pdf]"` — local PDF page rasterization and layout coordinate checks.
  - `pip install ".[okf]"` — `PyYAML`-backed OKF 0.2 knowledge-package validation and export.

---

## 3. Cleanroom Build & Installation

After cloning or downloading this repository, install the runtime into a **fresh directory outside the release source** rather than running daily lessons inside the source repository.

### Windows (PowerShell)

Run from the root of this repository (swap `en` for `zh` for the Chinese edition):

```powershell
# 1. Build and verify the runtime archive from the release source
python -B -m t2ag_next package . ..\t2ag-0.5.2.zip
python -B -m t2ag_next package-verify ..\t2ag-0.5.2.zip

# 2. Install into a brand-new runtime directory (initializes the bound instance, default teacher T001, and Anki decks)
python -B -m t2ag_next install ..\t2ag-0.5.2.zip ..\t2ag-runtime --language en

# 3. Enter the installed runtime, build readable notebook pages, and verify with Doctor
Set-Location ..\t2ag-runtime
python -B -m t2ag_next home
python -B -m t2ag_next notebook
python -B -m t2ag_next state --write
python -B -m t2ag_next doctor --full
```

### macOS / Linux (Bash / Zsh)

Run from the root of this repository (swap `en` for `zh` for the Chinese edition):

```bash
# 1. Build and verify the runtime archive from the release source
python3 -B -m t2ag_next package . ../t2ag-0.5.2.zip
python3 -B -m t2ag_next package-verify ../t2ag-0.5.2.zip

# 2. Install into a brand-new runtime directory (explicitly choosing en or zh)
python3 -B -m t2ag_next install ../t2ag-0.5.2.zip ../t2ag-runtime --language en

# 3. Enter the installed runtime, build readable notebook pages, and verify with Doctor
cd ../t2ag-runtime
python3 -B -m t2ag_next home
python3 -B -m t2ag_next notebook
python3 -B -m t2ag_next state --write
python3 -B -m t2ag_next doctor --full
```

`notebook` rebuilds the readable Markdown pages. `state --write` refreshes the separate machine-derived snapshot used by Doctor. Both preserve the journal facts.

After installation, `<path-to-runtime>/installation.json` stores your chosen language, `instance_path`, `instance_id`, and package SHA-256 digest. Point your AI agent (Codex, Claude Code, or Antigravity) at `<path-to-runtime>`, where [`AGENTS.md`](AGENTS.md) serves as its startup guide.

---

## 4. Standalone Instance (Separate Program and Study Folder)

Run the build and verification commands in section 3 from the **0.5.2 release source root** or reuse that verified archive. The examples below work in PowerShell and Bash/Zsh. Use `python3` on macOS/Linux, substitute your paths and quote paths containing spaces. Stop on any error.

**Only for a new instance**, run this once at an unused path. Skip it for existing records and for the migration copy in section 5.

```console
python -B -m t2ag_next --instance ../t2ag-study init --language en
```

Check `instance_id` and `data.language` against the intended learner and any prior installation. Always pass the logical instance root, never its internal `_store/` directory.

```console
python -B -m t2ag_next --instance ../t2ag-study identity
python -B -m t2ag_next --instance ../t2ag-study inspect student current
```

For temporary access, pass `--instance ../t2ag-study` on every command. To make it the default, pause writes, back up existing records and create a **fresh runtime** below. Editing only `instance_path` in an old `installation.json` leaves the previous ID behind and can trigger `INSTANCE_IDENTITY` during upgrade. Binding an empty instance does not transfer progress.

<a id="bind-instance"></a>

### Bind a verified three-stream instance to a new runtime

Replace `VERIFIED_ID` with the checked ID and use the explicitly chosen matching language (`en` or `zh`). If the old student record lacks a language, check the old installation language. Verify the Inbox and Roots names in `anki-decks.json` at the instance root. If missing, restore the file from a trusted backup or configure the verified original names before continuing. Do not assume new-instance defaults.

```console
python -B -c "
import sys
from t2ag_next.core.anki_config import read_deck_config
from t2ag_next.core.instance_layout import registered_stream_paths
from t2ag_next.distribution import install
package, study, target, language, expected = sys.argv[1:]
if set(registered_stream_paths(study)) != {'transactions', 'governance', 'telemetry'}:
    raise SystemExit('Check stream layout before binding')
decks = read_deck_config(study)
receipt = install(package, target, language, reuse_instance=study,
                  expected_instance_id=expected, anki_decks=decks)
print(receipt)
" ../t2ag-0.5.2.zip ../t2ag-study ../t2ag-runtime-052 en VERIFIED_ID
```

Review the receipt and [verify the new binding](#verify-upgrade). Keep the original runtime and instance.

---

<a id="upgrade-backup"></a>

## 5. Safe Upgrade & Paired Backup

### Pre-Upgrade Checklist

1. Close any active class with `session.close` to save the stopping point. Pause all writes and synchronization through cutover.
2. Run the check below from the **0.5.2 release source root**. Replace `../t2ag-runtime` with the old runtime. Read its `installation.json` as JSON. An absolute `instance_path` stands as given. Resolve a relative path against the old runtime. Check the actual path, installation and journal IDs and languages, and confirm that `active_sessions` is empty. If the old installation lacks an ID, verify the journal ID against a trusted prior record. Stop on any mismatch or ambiguous layout.
3. Make a paired cold backup of the old runtime and the **entire instance root** located above in a separate location. Verify the logs, assets and deck settings. Absolute paths in a backup still refer to the original data. Explicitly name the copy during rehearsal.
4. Build and verify the archive from the new source as in section 3. Select one route below by the actual stream inventory. For three streams, rehearse on a separate full copy. From the new source, run `python -B -m t2ag_next --instance ../study-copy state --write`, then `python -B -m t2ag_next --instance ../study-copy doctor --full`. For existing courses, use the same copy with `resume COURSE_ID` to check the stopping point. The single-stream script below rehearses on its own copy. Keep the originals and the cold backup.

**Backups contain private plaintext data.** A complete instance includes learning records, originals, personal decisions and any saved dialogue fragments. An ordinary directory copy or ZIP is not automatically encrypted. Restrict access, use protected or encrypted storage as needed, and keep backups separate from public source and commit directories. Deleting a personal decision does not erase external full-directory snapshots, host history or copies already delivered to others. Manage these copies separately under the owner's retention and deletion requirements.

```console
python -B -c "
import json, sys
from pathlib import Path
from t2ag_next.core.instance_layout import registered_stream_paths
from t2ag_next.core.journal import Journal
old = Path(sys.argv[1]).resolve()
cfg = json.loads((old / 'installation.json').read_text(encoding='utf-8'))
root = (old / cfg['instance_path']).resolve(strict=True)
print(root, cfg.get('instance_id'), cfg['language'], list(registered_stream_paths(root)))
with Journal(root).inspect_for_install() as snap:
    print(snap)
" ../t2ag-runtime
```

<a id="upgrade-current"></a>

### Upgrade Command for Three Streams

You can upgrade directly from the previous public release, `0.5.0` (rules 10), to `0.5.2` (Journal v4, checker 2, rules 11). After the paired backup and rehearsal above, confirm that your instance has the learning log (`transactions`), governance log (`governance`) and usage log (`telemetry`). Run the command below from the **new release source root**. Three-stream rules 6 instances from `0.3.2`, `0.3.3` and `0.3.4` follow the same route. The command creates a separate runtime pointing to the original instance and all three logs. It saves verified deck settings if missing. Switch to the new runtime after verification.

**Layout protection dates back to rules 10.** Version `0.5.0` already understands the `t2ag.instance-layout.v3` marker. Under the instance write lock, the program sets or retains that marker before appending the first journal record under rules 10 or higher. Storage stays in place. Installing the new runtime against an existing instance, reading its history or replaying an existing request leaves the journals free of new rules 11 records. Leave the layout marker in place.

```console
python -B -m t2ag_next upgrade ../t2ag-0.5.2.zip ../t2ag-runtime ../t2ag-runtime-052
```

**A default installation still stores live data in the old runtime's `instance/` folder. Never move, rename or delete that runtime while the new installation points there.** To remove this dependency, pause writes and copy the entire instance to a fresh external location such as `../t2ag-study`. Keep the original and [bind the copy in section 4](#bind-instance) using an unused runtime path.

<a id="split-legacy"></a>

### Offline Split for Legacy Single-Stream Instances

A `0.3.1` or `0.3.2a1` rules5 single-stream instance has only `transactions`. Ordinary `upgrade` does not convert it. After the cold backup, run the following from the **new release source root**. Substitute the verified language and `VERIFIED_ID` at the end. Use complete local data without links and a separate, unused destination `../t2ag-study`. The command rehearses, applies and verifies the split only on the new copy and preserves deck preferences.

```console
python -B -c "
import json, shutil, sys
from pathlib import Path
from t2ag_next.core.anki_config import legacy_deck_config, write_deck_config_if_absent
from t2ag_next.core.dualchain_migration import split_instance, verify_split
from t2ag_next.core.journal import Journal
old, study = (Path(p).resolve() for p in sys.argv[1:3])
language, expected = sys.argv[3:]
cfg = json.loads((old / 'installation.json').read_text(encoding='utf-8'))
source = (old / cfg['instance_path']).resolve(strict=True)
if study.exists() or study.is_relative_to(source) or study.is_relative_to(old):
    raise SystemExit('Choose a fresh, separate study folder')
if cfg['language'] != language or language not in ('zh', 'en') or cfg.get('instance_id', expected) != expected:
    raise SystemExit('Check the old installation')
decks = legacy_deck_config(old, source)
shutil.copytree(source, study)
with Journal(study).inspect_for_install() as snap:
    if snap['active_sessions'] or snap['instance_id'] != expected or snap['language'] not in (None, language):
        raise SystemExit('Check sessions, ID and language')
plan = split_instance(study, apply=False)
if not plan.get('dry_run') or not plan['ok'] or plan['differences'] != 0:
    raise SystemExit('Stop before split')
result = split_instance(study, apply=True)
proof = verify_split(study)
if (not result['changed'] or not proof['ok'] or proof['differences'] != 0
        or proof['legacy_sha256'] != snap['log_sha256']
        or proof['split_manifest_sha256'] != plan['split_manifest_sha256']):
    raise SystemExit('Stop before binding')
write_deck_config_if_absent(study, decks)
print(proof)
" ../t2ag-runtime ../t2ag-study en VERIFIED_ID
```

Proceed only if the receipt shows `ok=True`, `differences=0` and the original log hash and rehearsal manifest match. Check the copy in section 4 and [bind it to a new runtime](#bind-instance), skipping `init`. Keep the receipt, `legacy-transactions.jsonl` and `split-manifest.json` in storage. On error, preserve the failed copy for inspection. Resolve the cause before retrying from the unchanged original into a fresh path.

<a id="verify-upgrade"></a>

### Post-Upgrade Verification and Rollback

Check the new `installation.json` for the expected `instance_path`, `instance_id` and `language`. Enter the new runtime and omit `--instance` to test its default binding.

```console
cd ../t2ag-runtime-052
python -B -m t2ag_next identity
python -B -m t2ag_next home
python -B -m t2ag_next state --write
python -B -m t2ag_next doctor --full
```

Check the ID, decks and learning records, and resolve any WARN, FAIL or REVIEW reported by Doctor. For existing courses, compare `python -B -m t2ag_next resume COURSE_ID` with the original stopping point. Only after all checks pass and the original has remained idle, point your host at the new runtime, start a clean conversation and keep a single writer.

Return to the original runtime and original instance only when neither side has new records in any of the three streams and the old program still supports the instance. Check the instance identity, all three logs and the stopping point against the paired backup.

**Once the learning or governance log contains its first rules 11 record, including a governance registration, recovery requires a runtime that supports rules 11.** Version `0.5.0` understands the v3 layout but cannot replay that record. If either side has new records, pause writes, preserve the latest complete instance and changes from both sides, then verify all three logs and the stopping point with a compatible runtime. Never overwrite later records with an old backup, downgrade by replacing the runtime alone or open a split instance with an old single-stream program.

---

## 6. Prompt for Your AI Agent

After cloning this repository locally, you can paste this prompt into your AI agent to run a controlled installation:

> Read `INSTALL.en.md` in full. First ask me the required bilingual language question with no default and wait for my explicit choice (`zh` or `en`). Once I choose, build and verify `t2ag-0.5.2.zip` in the parent directory and install it into a new sibling `t2ag-runtime` folder (stop immediately if it already exists; never overwrite). Then run `home`, `notebook`, `state --write`, and `doctor --full` to verify, and keep this release source unless I separately authorize deleting it.
