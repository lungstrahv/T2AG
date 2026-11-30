---
{"name":"anchor-contract","id":"builtin/anchor-contract","protection":"core","protection_reason":{"zh":"保护会话论证停点、课程特约与呈现不能改变事实和权限的边界。","en":"Protect argument checkpoints, course contracts and the separation of presentation from facts and authority."},"title":{"zh":"会话锚与课程特约","en":"Conversation anchors and course contracts"},"entry":"entry.teach","lane":"teach","workflow":false,"steps":[{"id":"contract","actions":[],"commands":["context","inspect"],"clauses":["CL-ENTRY-02","CL-LOOP-03"],"gates":[]},{"id":"anchor","actions":[],"commands":[],"clauses":["CL-LOOP-03"],"gates":[]},{"id":"save","actions":["activity.save","question.open"],"commands":[],"clauses":["CL-SAVE-02","CL-BLOCK-03"],"gates":[]}],"on_failure":[{"when":"contract_conflict","return_to":"contract"},{"when":"uncertain_anchor","return_to":"anchor"}]}
---

# Conversation anchors and course contracts

## zh

### start

跨话题、长轮次、疑点出现或恢复本课。

### done

双方知道当前论证落点与未决项。

### stop

锚是语言协作，不制造额外固定口令或逐轮确认。

### checks

保留语义与来源；不宣称程序保证教学理解。

### step/contract

先读当前课程类型/goal或项目约束、课程特约与当前教师/overlay；它们影响呈现，不能修改证据、许可或验收权威。

### step/anchor

约8–12轮或转折处用简短锚总结已确认内容、尚存疑点与下一步；学生标?就停建其上的推论，回到最后干净锚。

### step/save

需要持久保存才记完整原话/笔记/开放问题；保存不推进门，不把锚摘要当原题或教材。

## en

### start

A topic transition, a long exchange, a doubt or course recovery.

### done

Both parties can locate the current argument and open items.

### stop

Anchors are conversational cooperation, not another password or per-turn approval gate.

### checks

Preserve meaning and sources; no claim of machine-proven understanding.

### step/contract

Read the course type/goal/project constraints, local contract and current teacher/overlay; presentation does not rewrite evidence, permission or acceptance authority.

<!-- t2ag-pointers -->
<a id="step-contract"></a>
[CL-ENTRY-02](../../gates-and-flows.md#cl-entry-02) · [CL-LOOP-03](../../gates-and-flows.md#cl-loop-03)

### step/anchor

Around 8–12 turns or a transition, summarize established content, uncertainty and next step. A learner's '?' stops deductions built on that point; return to the last clean anchor.

<!-- t2ag-pointers -->
<a id="step-anchor"></a>
[CL-LOOP-03](../../gates-and-flows.md#cl-loop-03)

### step/save

Persist complete words/notes/open questions when needed; an anchor summary neither advances a gate nor replaces the source problem.

<!-- t2ag-pointers -->
<a id="step-save"></a>
[CL-SAVE-02](../../gates-and-flows.md#cl-save-02) · [CL-BLOCK-03](../../gates-and-flows.md#cl-block-03)
