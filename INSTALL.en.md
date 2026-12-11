# Install, Initialize & Upgrade T2AG 0.3.4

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
python -B -m t2ag_next package . ..\t2ag-0.3.4.zip
python -B -m t2ag_next package-verify ..\t2ag-0.3.4.zip

# 2. Install into a brand-new runtime directory (initializes the bound instance, default teacher T001, and Anki decks)
python -B -m t2ag_next install ..\t2ag-0.3.4.zip ..\t2ag-runtime --language en

# 3. Enter the installed runtime, build readable notebook pages, and verify with Doctor
Set-Location ..\t2ag-runtime
python -B -m t2ag_next home
python -B -m t2ag_next notebook
python -B -m t2ag_next doctor --full
```

### macOS / Linux (Bash / Zsh)

Run from the root of this repository (swap `en` for `zh` for the Chinese edition):

```bash
# 1. Build and verify the runtime archive from the release source
python3 -B -m t2ag_next package . ../t2ag-0.3.4.zip
python3 -B -m t2ag_next package-verify ../t2ag-0.3.4.zip

# 2. Install into a brand-new runtime directory (explicitly choosing en or zh)
python3 -B -m t2ag_next install ../t2ag-0.3.4.zip ../t2ag-runtime --language en

# 3. Enter the installed runtime, build readable notebook pages, and verify with Doctor
cd ../t2ag-runtime
python3 -B -m t2ag_next home
python3 -B -m t2ag_next notebook
python3 -B -m t2ag_next doctor --full
```

After installation, `<path-to-runtime>/installation.json` stores your chosen language, `instance_path`, `instance_id`, and package SHA-256 digest. Point your AI agent (Codex, Claude Code, or Antigravity) at `<path-to-runtime>`, where [`AGENTS.md`](AGENTS.md) serves as its startup guide.

---

## 4. Standalone Instance (Separate Program and Study Folder)

If you want your personal study folder at an independent path `<path-to-instance>` (for example on a separate drive or outside a sync folder), initialize it directly with `--instance`:

```console
python -B -m t2ag_next --instance <path-to-instance> init --language en
python -B -m t2ag_next --instance <path-to-instance> home --language en
python -B -m t2ag_next --instance <path-to-instance> notebook --language en
python -B -m t2ag_next --instance <path-to-instance> doctor --full
```

Then point `"instance_path"` in `<path-to-runtime>/installation.json` to `<path-to-instance>`, or pass `--instance <path-to-instance>` explicitly on each command. Always pass the logical instance root—**never pass the internal `_store/` subdirectory**.

---

## 5. Safe Upgrade & Paired Backup

`upgrade` switches side by side without modifying your past study history or deleting the previous runtime directory.

### Pre-Upgrade Checklist

1. **Close any active class**: Confirm no classroom write is pending; if a lesson session is open, run `session.close` first so your stopping point is saved.
2. **Make a paired cold backup**: Copy both your **old `runtime/` folder** and your **complete `instance/` folder** together into a separate backup archive (such as `<path-to-backup>/2026xxxx-before-034/`), checking `installation.json` and `anki-decks.json`.
3. **Build and verify the candidate archive**: Package `t2ag-0.3.4.zip` from the 0.3.4 source and run `package-verify`.
4. **Rehearse on a copy (recommended)**: Before a major version jump, test `doctor --full` and `resume <course>` on a copy of your instance first.

### Upgrade Command

```console
python -B -m t2ag_next upgrade <path-to-0.3.4.zip> <path-to-old-runtime> <path-to-new-unused-runtime>
```

### Post-Upgrade Checks & Compatibility

```console
cd <path-to-new-unused-runtime>
python -B -m t2ag_next home
python -B -m t2ag_next doctor --full
```

- **Ledger compatibility**: `0.3.4` keeps `Journal v4 / checker 2 / CURRENT = 6 (rules6)`, so upgrading from `0.3.2` or `0.3.3` requires zero ledger migration.
- **Upgrading from `0.3.1` or `0.3.2a1`**: If your instance still uses an older single-stream `rules5` ledger, follow the [English User Guide](docs/user-guide.en.md) and [`docs/entry-external.md`](docs/entry-external.md) after closing class and backing up to perform the lossless three-stream split. Keep the archived single-stream log intact and never restore an older backup over newer study records.
- **Keep previous installs until verified**: Retain `<path-to-old-runtime>` and your paired backup until the new runtime is running smoothly. Choosing a language or running `install` never authorizes deleting an older runtime or the release source directory.

---

## 6. Prompt for Your AI Agent

After cloning this repository locally, you can paste this prompt into your AI agent to run a controlled installation:

> Read `INSTALL.en.md` in full. First ask me the required bilingual language question with no default and wait for my explicit choice (`zh` or `en`). Once I choose, build and verify `t2ag-0.3.4.zip` in the parent directory and install it into a new sibling `t2ag-runtime` folder (stop immediately if it already exists; never overwrite). Then run `home`, `notebook`, and `doctor --full` to verify, and keep this release source unless I separately authorize deleting it.
