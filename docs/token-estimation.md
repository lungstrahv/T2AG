# Token 估算：先规划，后核实

[English guide](token-estimation.en.md)。实际执行记录可另用 `cost-summary --input <file>` 汇总；宿主调用与 token 缺测保持 unknown，不能以估算补成实际值。

`token-estimate` 是离线、只读的规划工具。普通课堂无需先运行它；准备长任务、多 agent 分工或比较两套上下文方案时按需调用。它不读取 instance、不扫描整个项目、不联网，也不把估计写进 campaign 的实际消耗。

## 先看一份文本的量级

在安装目录运行：

```console
python -m t2ag_next token-estimate --file docs/runtime-entry.md
python -m t2ag_next token-estimate --file instructions.txt --file lesson.txt
```

首版没有内置模型 tokenizer。文本按 UTF-8 字节数构造很宽的 `ceil(bytes / 6)` 至 `bytes` 情景范围，明确标为 `uncalibrated`。这是方便比较上下文体量的经验假设，不是精确 token 数、统计置信区间或安全上下界；中文、代码、数学、稀有字符的分词都可能不同。空文本为零。文件正文不会出现在报告中。

只有提供的文本计入小计；宿主指令、工具定义、图片、消息封装和未来生成默认未知，不能把这个小计当成整个对话的成本。要更准，应传入同模型、同类任务的实测范围，或在后续适配器中接入匹配的 tokenizer / 服务商完整请求计数。

## 多 agent 和多轮调用一起估

保存以下 JSON 为 `estimate-plan.json`，然后运行：

```console
python -m t2ag_next token-estimate --plan estimate-plan.json
```

```json
{
  "budget_tokens": 50000,
  "stages": [
    {
      "name": "主 agent：两次调用",
      "calls": [2, 2],
      "input_tokens": [8000, 10000],
      "input_basis": "演示假设；实际使用时替换为同模型同类任务的记录或完整请求计数",
      "additional_input_tokens": [0, 0],
      "output_tokens": [1000, 2000]
    },
    {
      "name": "两名复审 agent：每人两次调用，合计四次",
      "calls": [4, 4],
      "input_tokens": [4000, 6000],
      "input_basis": "演示假设；每次已含各自上下文",
      "additional_input_tokens": [0, 0],
      "output_tokens": [500, 1000]
    }
  ]
}
```

例子的合计为 **36,000–52,000 token**，所以对 50,000 预算提示 `may_exceed`。并行可能缩短等待，但各 agent 的调用仍然相加。

每阶段表示所有参与者的**总调用次数**；输入和输出范围表示**每一次调用**。上下文随轮次增长时拆成不同阶段，或用能覆盖增长的每次输入范围；重试也要计入次数。不要只乘 agent 个数，忘记每人后续轮次重新输入的历史。

阶段支持三选一：`input_tokens: [low, high]` 加 `input_basis`；`files: ["lesson.txt"]`；或 `text: "..."`。计划内文件相对于计划文件所在目录解析。`calls` 默认 `[1, 1]`。`additional_input_tokens` 是未包含在上述输入中的宿主上下文等范围；未提供就是未知，明确确认输入已经完整才填写 `[0, 0]`。`output_tokens` 应包括可见输出、推理和其他生成 token，缺省同样未知。

结果的 `modeled_*` 只累计已声明部分。任何未知项都会使 `coverage` 为 `partial`；即使已知小计低于预算，也不会报“预算充足”。`within_declared_scenario` 只表示这组假设内未超预算，估算命令本身不阻断学习、删减关键证据或授予新权限。

## 与实际用量对账

总用量 = 各次调用的输入 + 输出。缓存输入是输入的子集，推理 token 是输出的子集，不能再加一遍。输入缓存可能降低价格，但不能直接从总 token 中扣除。

执行后才以宿主或服务商真实 usage 核对估计。T2AG 学生实例不登记资源预算或累计计数（旧 campaign 记录只保留可读）；它也没有自动观察所有宿主模型调用。缺失的 usage 保持未知，估计不能当实际数填入。后续校准应按任务类型、模型、推理设置、上下文体量记录样本量和误差；样本不足时保留宽范围，不假装具有统计精度。

本版不自动校准、不计算货币账单或订阅 reset，不包含在线计数适配器。使用服务商输入计数接口会发送请求内容，须在明确选择该集成后再做，默认离线。服务商输入计数能计算已构造请求的输入；未来输出和后续工具返回仍须估算。

参考：[OpenAI 请求 token 计数](https://developers.openai.com/api/docs/guides/token-counting)、[usage 的缓存/推理子集口径](https://developers.openai.com/api/docs/guides/agents-api/observability)。

## 二期计划与成本汇总

旧计划和旧版 `cost-summary` 输入继续可用。需要二期估算时可在计划顶层传入工厂导出的 calibration JSON，或给阶段加入以下字段。

| 阶段字段 | 含义 |
|---|---|
| `corpus` | 调用方标注完整文本范围，选择 `chinese_teaching`、`latex_math`、`json`、`code` 或 `mixed`。同一文件组共用声明。混合文本使用 `mixed`。 |
| `history_turns` | 每轮新增的输入区间列表，默认 `[[0,0]]`。当前轮及此前声明的增量累积加入本轮每个调用。先前输出、工具结果或消息包装会实际回填时，把对应 token 写入首次回填那轮的增量，后续轮自动继承。 |
| `fanout` | 每轮共享同一计划范围的 agent 数量区间，默认 `[1,1]`。 |
| `cached_input_per_call` | 每次调用的缓存子集区间，缺测时为空。总量已含缓存。 |

二期中 `calls` 表示每轮每 agent 的调用数。输入基线为每调用的固定范围，历史增量应只声明一次。不同子代理使用不同载荷时分开列阶段。未来输出仍须用 `output_tokens` 声明区间。缺省使预算覆盖不完整。带缓存子集的结果另报 `modeled_cached_input_tokens` 与 `cache_coverage`。

例如，两名复审者各进行三轮，每轮各调用两次，固定输入为 10，历史新增输入分别为 1、3、5，三个轮次的每次输入依次为 11、14、19。总调用 12 次，总输入 176。若每次输出为 1、缓存输入为 2，则总用量为 188，缓存子集为 24。

### 工厂校准输入

只使用选定语料的范围匹配 `density[corpus].exact`。以样本 min/max 密度乘当前文本 UTF-8 字节数，向外取整，结果标为 `estimated / sample_based`。各语料与混合样本各自使用对应区间。应由调用者确认来源、模型和计数范围适用。实测样本极值仅描述样本范围，未来内容仍可能偏离。

工厂汇总的可见载荷估算分位数来自原有的 1–6 UTF-8 字节/token 假设。当前实测样本为空，二期消费该汇总时沿用宽区间并标 `uncalibrated`，实测覆盖返回 `unknown`。取得同模型同文本范围用量后才可对真实留出样本回测。

### 二期成本记录

`cost_summary_v2(records, calibration=...)` 汇总调用方提供的用量。CLI 二期输入以顶层 `"schema": "t2ag.cost-summary.v2"` 区分。示例记录如下。

~~~json
{
  "anchor": {"anchor_kind":"lesson_block","anchor_id":"course/lesson/block","ext":{}},
  "phase": "handout_guided",
  "usage": {
    "status":"exact","source":"host usage","evidence_ref":"response/42",
    "input_tokens":250,"output_tokens":70,"cached_input_tokens":100,"reasoning_tokens":20
  },
  "confirmed_units": 1
}
~~~

锚点还可传 `sub_ref`、`mode_tag` 与开放 `ext`。项目、实践或自由提问可使用任意非空锚点类别和 ID。阶段可为 `opening_source`、`handout_guided`、`stepwise_qa`、`after_class_discussion`、`closing_review`，缺测可留空。一个记录的计数和确认量应使用同一范围。调用方提供不重复的记录。

`exact` 接受有来源和证据引用的非负整数，`estimated` 接受整数区间，`unknown` 不携带数字。前两类必须同时提供输入和输出。子集与确认量可以留空。`confirmed_units` 填当前记录新增的确认量。单个讲读块的中间轮填 0，实际确认轮填 1。同一阶段与证据档内，同一 `anchor_id` 的理解确认仅计一次，所有调用成本仍相加。统计按阶段、锚点类别、用量状态分开，两教学模式只比较 `lesson_block` 的同类确认量。缺确认量或分母为零时，单位成本留空。该指标仅描述成本。

## 被动采集宿主真实 Token 用量（`host-usage`）

在不修改宿主程序且不要求教学 agent 在课中自报的前提下，可通过只读本地宿主日志汇总真实 `exact` 用量，并在需要时幂等写入实例 `telemetry.jsonl`：

~~~console
python -m t2ag_next --instance <abs> host-usage --host {codex,antigravity,claude,all} [--codex-home <dir>] [--antigravity-home <dir>] [--claude-home <dir>] [--since <ISO>] [--apply]
~~~

- **默认只读预览**：不带 `--apply` 时只返回候选记录数 `candidate_spans`、已存在数 `already_recorded`、待追加数 `would_append`、按 `host` / `thread_role` / `anchor` 分组统计、`unattributed` 计数、交叉核对差额与 `latest_rate_limits`（仅限 Codex 配额快照，只作报告展示，绝不写入实例）。
- **被动匹配与继承**：通过命令参数 `--instance`（M1）或已提交事务回执 `request_id`（M2，`persistence == "committed"` / `replayed == true`）关联线程，并沿父子线程链路（含 Codex `guardian_review`、Antigravity `invoke_subagent` / `swarm_worker` 与 Claude Code `isSidechain` / `agentId` / `parentUuid` 子代理链）递归继承归属。
- **Claude Code 与 Anthropic 缓存口径（`claude_code.v1`）**：只读扫描 `--claude-home`（默认 `~/.claude/projects`）下的 `.jsonl` 会话与子代理日志。按 Anthropic 非重叠字段换算为统一口径：`input_tokens = uncached_input_tokens + cache_read_input_tokens + cache_creation_input_tokens`、`cached_input_tokens = cache_read_input_tokens`、`output_tokens = output_tokens`（未缓存输入与 `cache_creation_input_tokens` 保留在 `ext.host_usage`）；同一 `message.id` 在流式输出中多次出现时仅保留最终完整 usage，不重复累计。
- **时间切片近似归因（`time_slice_v1`）**：Token 计数来自宿主真实精确记录（`exact`），锚点按完成时间落入 `session` 开场（`opening`）、`block` 展示窗口或参与后的 `after_close`；未匹配线程与会话外调用不导入。加 `--apply` 时按 `request_id` 幂等追加，`HOST_LOG_FORMAT` / `HOST_USAGE_INPUT` 校验失败时整批拒绝且零写入。
- **效率视图扩展**：`read token-efficiency` 新增 `by_thread_role`（拆列 `user` / `subagent` / `guardian_review` / `swarm_worker` / `unknown`）与 `session_coverage`（统计 session 的 `exact` 覆盖状态）。
