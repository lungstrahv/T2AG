# Install, Initialize & Upgrade T2AG 0.5.0rc1 / 安装、初始化与升级指南

> 返回总入口 / Overview: [`README.md`](README.md) · 中文导览: [`zh/README.md`](zh/README.md) · English Guide: [`en/README.md`](en/README.md) · **English Install Guide**: [`INSTALL.en.md`](INSTALL.en.md)

---

## 1. 必答双语选择契约 / Required No-Default Language Choice

在执行任何安装或初始化写入前，Agent 或操作者必须明确选择版本语言：
Before writing any installation or instance files, explicitly choose the edition language:

```text
Choose your language / 选择你的语言：
1. 中文 (zh)
2. English (en)
```

- **There is no default language / 语言无默认值**：绝不根据对话语言、操作系统区域或环境变量自动猜测；未明确选择 `zh` 或 `en` 前不执行写入。
- **目标已存在即停止 / Never overwrite existing targets**：所有打包输出路径（`<path-to-package.zip>`）与安装目录（`<path-to-runtime>`）必须尚不存在。程序拒绝合并或覆盖已有目录，保护既有学习数据。

---

## 2. 环境要求与零第三方依赖说明 / Prerequisites

- **Python 3.11+**（支持 Windows、macOS、Linux）。
- **纯标准库核心 / Standard-library core**：日常上课、三链账本读写、可读笔记本生成、全仓自检（`doctor`）、三宿主 Token 归因（`host-usage`）与打包安装均**只需 Python 标准库，无需安装任何第三方包**。
- **按需可选扩展 / Optional extras**（仅在需要对应功能时于虚拟环境中安装）：
  - `pip install ".[pdf]"`：用于本地 PDF 教材页面光栅化预热与版面坐标提取；
  - `pip install ".[okf]"`：启用基于 `PyYAML` 的 OKF 0.2 知识包结构校验与导出。

---

## 3. 净室打包与安装 / Cleanroom Build & Installation

下载或克隆本发行源仓库后，建议将运行环境安装到**发行源目录之外**的新目录（不把发行源本身当作日常运行目录）。

### Windows (PowerShell)

在发行源根目录执行（将 `--language zh` 换为 `--language en` 即安装英文版）：

```powershell
# 1. 从当前发行源构建并校验候选运行包
python -B -m t2ag_next package . ..\t2ag-0.5.0rc1.zip
python -B -m t2ag_next package-verify ..\t2ag-0.5.0rc1.zip

# 2. 安装到全新的运行目录（会自动初始化绑定实例并配置默认教师 T001 与牌组）
python -B -m t2ag_next install ..\t2ag-0.5.0rc1.zip ..\t2ag-runtime --language zh

# 3. 进入新运行目录完成首次健康核验与可读笔记本生成
Set-Location ..\t2ag-runtime
python -B -m t2ag_next home
python -B -m t2ag_next notebook
python -B -m t2ag_next state --write
python -B -m t2ag_next doctor --full
```

### macOS / Linux (Bash / Zsh)

在发行源根目录执行（将 `--language zh` 换为 `--language en` 即安装英文版；纯英文安装步骤见 [`INSTALL.en.md`](INSTALL.en.md)）：

```bash
# 1. 从当前发行源构建并校验候选运行包
python3 -B -m t2ag_next package . ../t2ag-0.5.0rc1.zip
python3 -B -m t2ag_next package-verify ../t2ag-0.5.0rc1.zip

# 2. 安装到全新的运行目录（显式选择 zh 或 en）
python3 -B -m t2ag_next install ../t2ag-0.5.0rc1.zip ../t2ag-runtime --language zh

# 3. 进入新运行目录，生成可读笔记本并运行健康自检
cd ../t2ag-runtime
python3 -B -m t2ag_next home
python3 -B -m t2ag_next notebook
python3 -B -m t2ag_next state --write
python3 -B -m t2ag_next doctor --full
```

`notebook` 刷新 Markdown 阅读页，`state --write` 则刷新 Doctor 检查的机器派生快照。两者都保留账本事实。

安装完成后，`<path-to-runtime>/installation.json` 会记录所选语言、`instance_path`、`instance_id` 以及运行包 SHA-256 指纹；同目录下的 [`AGENTS.md`](AGENTS.md) 即为 AI Agent 的日常启动入口。

---

## 4. 独立实例初始化与绑定 / Standalone Instance

在 **0.5.0rc1 发行源根目录**执行第 3 节的打包和验包两条命令，已有该验包结果可复用。以下示例适用于 PowerShell 和 Bash/Zsh，在 macOS/Linux 上将 `python` 换为 `python3`。按实际位置替换路径，含空格的路径加引号。每条命令成功后再继续。

**仅创建全新实例**时，在尚不存在的独立路径执行一次。已有数据或第 5 节的迁移副本跳过此步，切勿再次初始化。

```console
python -B -m t2ag_next --instance ../t2ag-study init --language zh
```

从实例逻辑根目录读取 `instance_id` 和 `data.language`，与预期学生及原安装记录核对。始终传根目录，切勿传 `_store/`。

```console
python -B -m t2ag_next --instance ../t2ag-study identity
python -B -m t2ag_next --instance ../t2ag-study inspect student current
```

临时使用时，每次显式传 `--instance ../t2ag-study` 即可。要设为默认实例，请先停写并备份已有数据，再用下方命令创建**全新运行目录**。单改旧 `installation.json` 的 `instance_path` 会留下旧 ID，升级时可能报 `INSTANCE_IDENTITY`。绑定空实例不会迁移已有进度。

<a id="bind-instance"></a>

### 将已核验的三链实例绑定到新安装

将末尾的 `VERIFIED_ID` 替换为上面核验过的 ID，`zh` 换成已明确选择且与记录相符的 `zh` 或 `en`。旧资料缺语言字段时核对原安装语言。确认实例根下 `anki-decks.json` 的 Inbox、Roots 牌组正确。配置缺失时先从可信备份恢复或核实原牌组后配置，切勿直接套用新实例默认值。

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
" ../t2ag-0.5.0rc1.zip ../t2ag-study ../t2ag-runtime-050rc1 zh VERIFIED_ID
```

核对回执后执行[切换前核验](#verify-upgrade)。保留原安装和原实例。

---

<a id="upgrade-backup"></a>

## 5. 安全升级与成对备份指南 / Safe Upgrade & Paired Backup

### 升级前四步准备 / Pre-Upgrade Checklist

1. 正常执行 `session.close` 保存活动课堂停点，停止所有写入和同步，直至切换完成。
2. 从 **0.5.0rc1 发行源根目录**执行下方检查。将 `../t2ag-runtime` 换成旧运行目录。按 JSON 解析其 `installation.json`，绝对 `instance_path` 直接使用，相对路径以旧运行目录为基准。核对实际路径、安装与账本的 ID 和语言，并确认 `active_sessions` 为空。若旧安装没有 ID，按可信原记录核对账本 ID。信息冲突或布局异常时停止。
3. 把旧运行目录和上一步定位的**完整实例根目录**成对冷备到独立位置，核实账本、附件和牌组配置。备份里的绝对路径仍指向原件，演练时显式指定副本，勿直接运行备份中的默认命令。
4. 按第 3 节从新版源码打包并验包。根据流清单选择下方一条路线。三链先在另一份完整副本上演练，用新版源码执行 `python -B -m t2ag_next --instance ../study-copy state --write` 再执行 `python -B -m t2ag_next --instance ../study-copy doctor --full`，有课程时再用同一路径执行 `resume COURSE_ID` 核对停点。单链按下方脚本在副本上演练。全程保留原件和冷备。

**备份含私有明文数据。** 完整实例包含学习记录、原件、个人决定及可能存在的对话片段，普通目录副本或 ZIP 不会自动加密。限制备份访问，按需要使用受保护或加密的存储，并与公开源码、提交目录分开管理。个人决定的条目删除不会清除外部整目录快照、宿主记录或他人已收到的副本。请按本人保留与删除要求单独管理这些副本。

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

### 三链实例就地保留数据 / Upgrade Command

`0.3.2`、`0.3.3`、`0.3.4` 使用 rules6 三链布局（`transactions`、`governance`、`telemetry`）。这些实例可直接升级到 `0.5.0rc1`（Journal v4、checker 2、rules10）。在**新版发行源根目录**运行以下命令。它会复用已登记的实例，必要时补存经核验的牌组配置，不拆链、不搬数据，也不自动切换使用入口。

**首次规则 10 写入会启用旧程序保护。** 程序在同一实例写锁内、追加规则 10 账本记录前发布 `t2ag.instance-layout.v3` 标记，课堂保存、治理登记、个人决定等均适用。原存储位置不变，`personal` 标记为 `unused` 或 `enabled`。仅读取及回放已有请求不升级标记。v3 会阻止旧程序接手该实例的后续写入。不要手工删除或降回旧布局标记。

```console
python -B -m t2ag_next upgrade ../t2ag-0.5.0rc1.zip ../t2ag-runtime ../t2ag-runtime-050rc1
```

**默认安装的数据仍在旧目录的 `instance/` 下。只要新安装仍指向这里，就不能移动、改名或删除旧目录。** 如需解除依赖，停写后将完整实例复制到独立的新位置（如 `../t2ag-study`），保留原件，改走[第 4 节绑定](#bind-instance)，另选未使用的运行目录。

<a id="split-legacy"></a>

### 旧单链离线拆分 / Legacy Split

`0.3.1` 或 `0.3.2a1` 的 rules5 单链只有 `transactions`。普通 `upgrade` 不转换格式。完成冷备后，在**新版发行源根目录**执行下方命令，按上方检查结果替换末尾语言和 `VERIFIED_ID`。目标 `../t2ag-study` 必须是独立、尚不存在的普通目录路径。使用本地无链接的完整数据。脚本只在新副本上预演、拆链和复核，并保留原牌组配置。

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
" ../t2ag-runtime ../t2ag-study zh VERIFIED_ID
```

仅当回执 `ok=True`、`differences=0`，原链哈希和预演清单均匹配，才按第 4 节核对副本并[绑定新安装](#bind-instance)，跳过 `init`。保存回执和存储区内的 `legacy-transactions.jsonl`、`split-manifest.json`。如遇错误，保留现场，排查后用新路径从未变动的原件重新复制。

<a id="verify-upgrade"></a>

### 切换前核验与回退 / Post-Upgrade Verification

确认新 `installation.json` 的 `instance_path`、`instance_id`、`language` 与预期一致，再进入新运行目录，不带 `--instance` 验证默认绑定。

```console
cd ../t2ag-runtime-050rc1
python -B -m t2ag_next identity
python -B -m t2ag_next home
python -B -m t2ag_next state --write
python -B -m t2ag_next doctor --full
```

核对 ID、牌组和学习记录，并解决 Doctor 报出的 WARN、FAIL 或 REVIEW。有课程时再用 `python -B -m t2ag_next resume COURSE_ID` 对照原停点。全部通过且原实例在演练期间没有新增写入，才将宿主指向新运行目录，另开干净对话，只从一处写入。

**只有双方均无新增记录，且原程序与原实例仍兼容时，才可在核验失败后直接回到原运行目录与原实例。** 若共享实例已启用 v3，勿用旧程序强行打开。无增量时可核对未变动的装前成对备份。任一侧已有新增记录（包括治理登记）时立即停写，保全最新完整实例和两边增量，使用能解释规则 10 及 v3 布局的兼容程序恢复，核对后再切换。不得以旧备份覆盖后续记录，也不得仅靠替换旧程序降版。旧单链程序不能读写拆分后的实例。安装或语言选择不授权删除任何原件。

---

## 6. 给 AI Agent 的自动安装提示词 / Prompt for Your AI Agent

将本仓库克隆到本地后，你可以直接对 AI Agent 发送以下指令完成受控安装：

> 请完整阅读当前目录的 `INSTALL.md`。先严格向我展示无默认值的中英双语语言选择问题并等待我明确回复 `zh` 或 `en`。在我确认语言后，在当前仓库父目录下构建并校验 `t2ag-0.5.0rc1.zip`，再安装到同级尚不存在的 `t2ag-runtime` 目录中（若已存在则立即停止并报告，严禁覆盖）。安装完成后运行 `home`、`notebook`、`state --write` 与 `doctor --full` 验证结果，未经我单独明确授权不得删除本发行源目录。

> Read `INSTALL.md` in full. First ask me the required bilingual language question with no default and wait for my explicit choice (`zh` or `en`). Once I choose, build and verify `t2ag-0.5.0rc1.zip` in the parent directory and install it into a new sibling `t2ag-runtime` folder (stop immediately if it already exists; never overwrite). Then run `home`, `notebook`, `state --write`, and `doctor --full` to verify, and keep this release source unless I separately authorize deleting it.
