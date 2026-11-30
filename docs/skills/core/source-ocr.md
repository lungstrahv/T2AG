---
{"name":"source-ocr","id":"builtin/source-ocr","protection":"core","protection_reason":{"zh":"保护来源原件、校对版本与教学读源证据，替代图不冒充原图或扫描。","en":"Protect originals, corrected versions and teaching-source evidence; substitute figures do not become originals or scans."},"title":{"zh":"教材页与 OCR 校对","en":"Source pages and OCR correction"},"entry":"entry.teach","lane":"teach","workflow":false,"steps":[{"id":"original","actions":[],"commands":["evidence","assets inspect","assets prewarm"],"clauses":["CL-SOURCE-01"],"gates":["g-source"]},{"id":"correct","actions":["ocr.capture","ocr.correct","ocr.verify","page.from_ocr"],"commands":[],"clauses":["CL-SOURCE-01"],"gates":["g-source"]},{"id":"student-figure","actions":["illustration.record"],"commands":["illustration","illustration-export"],"clauses":["CL-SOURCE-01"],"gates":["g-source"]},{"id":"consume","actions":["scope.create","lessonmap.create","preparation.create","scan.record"],"commands":[],"clauses":["CL-SOURCE-01","CL-GUIDE-03"],"gates":["g-source"]}],"on_failure":[{"when":"symbols_or_layout_uncertain","return_to":"original"},{"when":"verification_missing","return_to":"correct"}]}
---

# Source pages and OCR correction

## zh

### start

当前 Scope 缺可读或已核验来源。

### done

当前页原件、校对与本会话消费证据可打开。

### stop

同法失败无新证据就换方法；不自动安装大模型或重建环境。

### checks

来源身份/页版本/Scope覆盖；不重跑全教材。

### step/original

先保留原 PDF/图/结构化文本；可抽取的原文优先。图形、公式或布局不明时看整页，不能自行降为纯文本；当历史迁入 verified_text 与原书扫描 PNG 并存时，切块备课前须对照原书 PNG 版面核对小节标题、定理顺序与例题编号，严禁仅凭纯文本切块漏题。

### step/correct

保留 raw OCR，逐行核对漏字、数学符号、上下标、表格、小节与例题序；未知标明，版本差异先登记新 page 再备课，不静默用教师改写替教材。

### step/student-figure

识别图号后，尽可能按来源重建供学生打开的教学替代图；同时保留 LaTeX/TikZ 与 HTML/SVG 两种源，缺项留 draft，不产 PDF、不冒充原图。以文档/页与原图号归属，按章_节_图号_描述命名；旧图按精确 blob 接回，课堂只引用。illustration 查看入口，illustration-export 写新目录；学生图不替代教师整页图，也不计 scan。

### step/consume

来源页/Scope/地图/准备分开，当前会话实际读源后再 scan。校对变更让旧准备失效；图缓存可重建，核验文本和源文件不可作缓存删。

## en

### start

The current Scope lacks readable or verified source evidence.

### done

Current originals, corrections and session-consumption evidence are accessible.

### stop

Change approach after repeated failure without new evidence; do not automatically install large models or rebuild the environment.

### checks

Check source identity, page version and current Scope; do not reread the whole textbook.

### step/original

Preserve the PDF/image/structured original; prefer extractable source text. Inspect the whole page for figures, formulas or unknown layout; when migrated verified_text coexists with original scanned PNGs, cross-check the PNG page layout for section headings, theorem order and example numbering before block preparation so no textbook item is omitted.

<!-- t2ag-pointers -->
<a id="step-original"></a>
[CL-SOURCE-01](../../gates-and-flows.md#cl-source-01) · [g-source](../../gates-and-flows.md#g-source)

### step/correct

Retain raw OCR and check missing words, symbols, indices, tables, page order and example numbering; supersede mismatched page text before preparing blocks, and preserve uncertainty instead of silently rewriting the source.

<!-- t2ag-pointers -->
<a id="step-correct"></a>
[CL-SOURCE-01](../../gates-and-flows.md#cl-source-01) · [g-source](../../gates-and-flows.md#g-source)

### step/student-figure

Where feasible, reconstruct a source-attributed teaching substitute for the learner, retaining both LaTeX/TikZ and HTML/SVG sources. Keep missing formats as draft; produce no PDF or original-image claim. Own it by document/page/figure label, using chapter_section_figure_description names, and retain exact legacy blobs. Inspect with illustration, export to a new directory with illustration-export; the student figure replaces neither the teacher's whole-page image nor scan evidence.

<!-- t2ag-pointers -->
<a id="step-student-figure"></a>
[CL-SOURCE-01](../../gates-and-flows.md#cl-source-01) · [g-source](../../gates-and-flows.md#g-source)

### step/consume

Keep source page, Scope, map and preparation separate; scan follows actual current-session reading. Corrections invalidate old preparation; only rebuildable images are cache.

<!-- t2ag-pointers -->
<a id="step-consume"></a>
[CL-SOURCE-01](../../gates-and-flows.md#cl-source-01) · [CL-GUIDE-03](../../gates-and-flows.md#cl-guide-03) · [g-source](../../gates-and-flows.md#g-source)
