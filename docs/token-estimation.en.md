# Token estimates and actual usage

`token-estimate` is an offline, read-only planning tool. Use it when comparing context sizes or planning a long task with several agents; ordinary learning does not require it. It does not read an instance, scan the project, contact a provider or write estimates into actual campaign usage. [中文](token-estimation.md) · [User guide](user-guide.en.md)

## Estimate supplied text

From the source or installed runtime directory:

```console
python -m t2ag_next token-estimate --file docs/runtime-entry.md
python -m t2ag_next token-estimate --file instructions.txt --file lesson.txt
```

There is no built-in model tokenizer. The initial heuristic uses UTF-8 bytes to form a broad scenario range from `ceil(bytes / 6)` to `bytes`, labeled `uncalibrated`. It is a comparison aid, not an exact count, confidence interval or guaranteed bound. Languages, code, mathematics and unusual characters tokenize differently. Empty text counts as zero. Reports do not echo file contents.

Only the supplied text enters the subtotal. Host instructions, tool definitions, images, message wrappers and future generation remain unknown unless explicitly modeled. A subtotal is not a complete conversation cost. Prefer measurements for the same model and task, or a compatible tokenizer/provider count of the complete request, when available.

## Model calls across agents and turns

Save this synthetic scenario as `estimate-plan.json`:

```json
{
  "budget_tokens": 50000,
  "stages": [
    {
      "name": "Main agent: two calls",
      "calls": [2, 2],
      "input_tokens": [8000, 10000],
      "input_basis": "Example assumption; replace with comparable measurements or full request counts",
      "additional_input_tokens": [0, 0],
      "output_tokens": [1000, 2000]
    },
    {
      "name": "Two reviewers: two calls each, four calls total",
      "calls": [4, 4],
      "input_tokens": [4000, 6000],
      "input_basis": "Example assumption; includes each call's complete context",
      "additional_input_tokens": [0, 0],
      "output_tokens": [500, 1000]
    }
  ]
}
```

```console
python -m t2ag_next token-estimate --plan estimate-plan.json
```

The declared total is **36,000–52,000 tokens**, yielding `may_exceed` for a 50,000-token budget. Parallel execution can shorten waiting, but all agents' calls still count.

`calls` is the total across participants in a stage. Input and output ranges are **per call**. Split stages when context grows, or choose a range that covers that growth. Include retries and repeated history; multiplying only by the number of agents misses later turns.

A stage chooses one input source: `input_tokens: [low, high]` with `input_basis`, `files: ["lesson.txt"]`, or `text: "..."`. Plan-file paths are relative to that plan's directory. `calls` defaults to `[1, 1]`. `additional_input_tokens` models host context absent from the chosen input; omission is unknown. Use `[0, 0]` only when that input is explicitly complete. `output_tokens` includes visible output, reasoning and other generated tokens; omission is also unknown.

`modeled_*` totals only declared components. Any unknown component leaves `coverage: partial`; a low subtotal cannot establish that the whole task fits the budget. `within_declared_scenario` means only that the given assumptions fit. An estimate does not authorize work, discard essential evidence or block learning by itself.

## Reconcile measurements after execution

Actual token usage is the sum of each call's input and output. Cached input is a subset of input, and reasoning is a subset of output; do not add either twice. A pricing discount for cached input is not a reduction in total tokens.

`cost-summary --input <file>` reports actual execution records separately from host invocation and token measurements and from optional estimates. Missing measurements stay `unknown`; known subtotals do not stand in for a complete total. Learner instances no longer record resource budgets or cumulative counters (old campaign records stay readable), and T2AG does not automatically observe every host/model call. Never fill actual usage with estimated values.

Calibrate by task type, model, reasoning setting and context size, retaining sample size and observed error. Small samples do not support claims of statistical precision. This version does not automatically calibrate, calculate bills or subscription resets, or include an online counting adapter. Any future provider counting integration must be explicitly chosen because it sends request content. A count of a constructed input still cannot determine future outputs or tool returns.

## Passive host usage collection (`host-usage`)

Without modifying host apps or asking classroom agents to self-report live usage, `host-usage` passively reads local Codex, Antigravity, and Claude Code session logs for `exact` counts and can idempotently append them to `telemetry.jsonl`:

```console
python -m t2ag_next --instance <abs> host-usage --host {codex,antigravity,claude,all} [--codex-home <dir>] [--antigravity-home <dir>] [--claude-home <dir>] [--since <ISO>] [--apply]
```

- **Read-only preview by default**: Without `--apply`, reports `candidate_spans`, `already_recorded`, `would_append`, subtotals by `host` / `thread_role` / `anchor`, `unattributed` counts, Codex cross-check mismatches, and `latest_rate_limits` (surfaced in the preview/command output only; never written to the instance).
- **Two-tier matching & inheritance**: Matches threads via explicit `--instance` CLI invocations (M1) or committed `request_id` receipts (M2) and inherits across recursive parent-child trees (including Codex `guardian_review`, Antigravity `invoke_subagent` / `swarm_worker`, and Claude Code `isSidechain` / `agentId` / `parentUuid` subagents).
- **Claude Code & Anthropic cache accounting basis (`claude_code.v1`)**: Passively scans `--claude-home` (default `~/.claude/projects`) `.jsonl` session and subagent logs. Maps Anthropic's non-overlapping fields into the shared span schema: `input_tokens = uncached_input_tokens + cache_read_input_tokens + cache_creation_input_tokens`, `cached_input_tokens = cache_read_input_tokens`, and `output_tokens = output_tokens` (retaining `uncached_input_tokens` and `cache_creation_input_tokens` under `ext.host_usage`). Repeated streaming chunks sharing the same `message.id` are deduplicated to the final complete usage without double-counting.
- **Time-slice attribution (`time_slice_v1`)**: Token counts are `exact` from host logs while anchors are approximated by event completion time (`opening`, `block`, or participating `after_close`); unmatched or outside-session calls stay unimported. Adding `--apply` idempotently deduplicates by `request_id`, and malformed logs abort atomically before writing.
- **Efficiency read view**: `read token-efficiency` adds `by_thread_role` (`user`, `subagent`, `guardian_review`, `swarm_worker`, `unknown`) and `session_coverage` (`none`, `partial`, `full`, `unknown`).
