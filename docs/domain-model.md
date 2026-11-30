# Domain model

| Term | Meaning and owner |
|---|---|
| Student declaration | An attributed statement; missing facts stay missing. Preferences do not authorize future transitions. |
| Course | Owns completion semantics: Mastery, Project or Praxis. A Mastery learning mode is not a course type. |
| Course activity | A stable namespaced Lesson, Exercise or explicitly new Adhoc `activity` object. It is distinct from an Activity Record (AR). Old classroom questions were not automatically standalone Adhoc objects. |
| Source page | Immutable source version, physical page index, printed label and verified content, with raw provenance. |
| Teaching block | A teacher's arrangement mapped to source excerpts and their roles; it does not rename the original textbook. |
| Scope / preparation / scan | Current selected material, advance preparation and actual session consumption. They are separate evidence. |
| Criterion / answer / judgment | Frozen basis, actual submission and attributed evaluation. History is not silently regraded. |
| Ticket | Single current-session permission bound to its target and content. Consumed or revoked permission remains history. |
| Cursor | The exact position, waiting gate, pending wording and next action. It is committed with the learning transition. |
| Checkpoint / completion | Arrival or understanding evidence versus a type-specific completion node; neither automatically closes the course. |
| Pending close | Complete presented review and proposed outcome, bound by digest to one activity and an actual student decision. |
| Activity Record (AR) | A general record of a student's activity, browsed under `10_学生/活动记录_AR/`. This release enables only its reading subtype; the broader term does not claim other activity types are implemented. |
| Reading AR | The currently supported low-governance AR subtype, organized by reading intent and able to span books without creating a course. Its reading entrance is `10_学生/活动记录_AR/阅读/`. The internal kind `reading`, `reading.*` actions and `read reading <id>` remain compatible; this directory change does not rename identities or stored facts. |
| Engagement (EG) | Sustained real-world engagement with its own governance boundaries, browsed under `10_学生/持续实践_EG/`. It retains its own identity and records rather than acquiring course progress from its location. |
| Group / binding | A group owns membership, calendar, budgets and closing conditions. An elastic R binds one Project/Praxis course to one group with idle/active/paused/closed lifecycle and zero budget weight. Explicit shared rituals are distinct; neither type awards course progress. |
| Thought / reflection / pattern | Learner wording, evidence-based reflection and a refutable hypothesis for future use. |
| Journal / projection | Durable authoritative transaction sequence versus replaceable derived views. |
| Access surface / execution host | Phone or desktop interface versus the host executing actions. Changing the interface does not create a new learning-state authority. |
| Independent exchange | An explicitly enabled compatibility path for evidence produced outside the authoritative instance; not the default mobile workflow. |
| Language rule / decision gate / program check | Guidance for semantic behavior, a condition for a transition, and executable verification of decidable facts. A gate and a program are complementary axes, not mutually exclusive rule categories. |
| Protection level | A maintenance classification: `00_元治理` manages the lifecycle of rules and procedures; `10_核心流程` retains and maintains core procedures; `20_常规流程` covers routine procedures. Topics sit within each level. A level alone neither authorizes execution nor proves a program enforces a rule. |
| Skill origin / status | Independent attributes: origin is `builtin`, `custom` or `legacy`; status records the item's current standing. Built-in procedures are supplied by product source and installation, not automatically registered custom governance rules. Zero active custom rules does not mean there are no rules. A legacy reference remains historical even when filed under its evidenced former protection level. |
| Unclassified historical navigation / governance records | `未分级` holds historical navigation that genuinely lacks a level marker; it is not a fourth protection level. `90_治理记录` (top level, outside skills) exposes actual issue, evolution, ADR and suggestion records, independently of the three protection levels. |
| Migration package | A frozen source snapshot, with byte evidence and explicit semantic mappings; it does not issue new permission. |
| Legacy migration archive | `_旧版迁移档案/` is a derived reading entrance for imported legacy provenance, mappings and retained originals. It is generated only when migration data exists, not in an unmigrated new instance. It is not a general history or backup folder; original bytes remain in the authoritative internal storage. |

Changing these meanings requires a recorded decision and updated consumers. An index or flow diagram is a navigation aid, not a second rule body.
