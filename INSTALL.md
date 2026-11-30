# Install, Initialize & Upgrade T2AG 0.3.4 / 安装、初始化与升级指南

> 返回总入口 / Overview: [`README.md`](README.md) · 中文导览: [`zh/README.md`](zh/README.md) · English Guide: [`en/README.md`](en/README.md)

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
- **纯标准库核心 / Standard-library core**：日常上课、三链账本读写、可读笔记本生成、全仓自检（`doctor`）、双宿主 Token 归因（`host-usage`）与打包安装均**只需 Python 标准库，无需安装任何第三方包**。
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
python -B -m t2ag_next package . ..\t2ag-0.3.4.zip
python -B -m t2ag_next package-verify ..\t2ag-0.3.4.zip

# 2. 安装到全新的运行目录（会自动初始化绑定实例并配置默认教师 T001 与牌组）
python -B -m t2ag_next install ..\t2ag-0.3.4.zip ..\t2ag-runtime --language zh

# 3. 进入新运行目录完成首次健康核验与可读笔记本生成
Set-Location ..\t2ag-runtime
python -B -m t2ag_next home
python -B -m t2ag_next notebook
python -B -m t2ag_next doctor --full
```

### macOS / Linux (Bash / POSIX Shell)

Run from the root of this release source repository (replace `en` with `zh` for the Chinese edition):

```bash
# 1. Build and verify the runtime archive from the cleanroom source
python3 -B -m t2ag_next package . ../t2ag-0.3.4.zip
python3 -B -m t2ag_next package-verify ../t2ag-0.3.4.zip

# 2. Install into a new unused runtime directory (explicitly choosing en or zh)
python3 -B -m t2ag_next install ../t2ag-0.3.4.zip ../t2ag-runtime --language en

# 3. Enter the installed runtime, build readable pages, and run Doctor
cd ../t2ag-runtime
python3 -B -m t2ag_next home
python3 -B -m t2ag_next notebook
python3 -B -m t2ag_next doctor --full
```

安装完成后，`<path-to-runtime>/installation.json` 会记录所选语言、`instance_path`、`instance_id` 以及运行包 SHA-256 指纹；同目录下的 [`AGENTS.md`](AGENTS.md) 即为 AI Agent 的日常启动入口。

---

## 4. 独立实例初始化（程序与数据分置）/ Standalone Instance Initialization

如果你希望将个人实例存放在独立磁盘或同步文件夹外侧的专有位置（例如 `<path-to-instance>`），可直接通过 `--instance` 初始化：

If you prefer keeping your personal instance at an independent path `<path-to-instance>` separate from the runtime folder:

```console
python -B -m t2ag_next --instance <path-to-instance> init --language zh
python -B -m t2ag_next --instance <path-to-instance> home --language zh
python -B -m t2ag_next --instance <path-to-instance> notebook --language zh
python -B -m t2ag_next --instance <path-to-instance> doctor --full
```

随后可将 `<path-to-runtime>/installation.json` 中的 `"instance_path"` 指向该 `<path-to-instance>`，或在每次调用 CLI 时显式传入 `--instance <path-to-instance>`（注意：始终传入实例逻辑根目录，**切勿传入内部 `_store` 子目录**）。

---

## 5. 安全升级与成对备份指南 / Safe Upgrade & Paired Backup

T2AG 的 `upgrade` 采用**并存式无损切换**：新运行目录指向既有实例，不改写历史学习事务，也不删除旧运行目录。

### 升级前四步准备 / Pre-Upgrade Checklist
1. **停课归档 / Close active classroom session**：确认当前无未决课堂写入，若存在活动会话先正常执行 `session.close` 保存停点。
2. **成对冷备份 / Paired backup**：将**旧 `runtime` 目录**与**完整 `instance` 目录**成对复制到独立的备份归档目录（如 `<path-to-backup>/2026xxxx-before-033/`），核实 `installation.json` 与 `anki-decks.json`。
3. **构建并验包 / Build & verify candidate**：从 0.3.4 发行源构建 `t2ag-0.3.4.zip` 并跑通 `package-verify`。
4. **演练副本（推荐）/ Rehearse on a copy**：重大跨版本切换前，先在实例副本上跑通 `doctor --full` 与 `resume <course>`。

### 执行升级命令 / Upgrade Command

```console
python -B -m t2ag_next upgrade <path-to-0.3.4.zip> <path-to-old-runtime> <path-to-new-unused-runtime>
```

### 升级后核验与版本兼容性说明 / Post-Upgrade Verification & Compatibility

```console
cd <path-to-new-unused-runtime>
python -B -m t2ag_next home
python -B -m t2ag_next doctor --full
```

- **账本兼容性 / Ledger compatibility**：`0.3.4` 保持 `Journal v4 / checker 2 / CURRENT = 6 (rules6)`，与 `0.3.2` / `0.3.3` 三链多流账本完全零迁移兼容，可直接无损切换。
- **从更早单链版本升级 / Upgrading from 0.3.1 or 0.3.2a1**：若原实例仍为旧单链 `rules5`，请参照 [中文使用指南](docs/user-guide.zh.md) / [English User Guide](docs/user-guide.en.md) 与 [`entry-external.md`](docs/entry-external.md) 在停课备份后执行保全型三链拆分（原单链封存保留，切勿用旧单链备份覆盖后续新学习增量）。
- **保留历史安装 / Retain prior installations**：确认新运行目录正常上课前，保留 `<path-to-old-runtime>` 与成对备份；安装或语言选择绝不构成删除旧目录或删除发行源的授权。

---

## 6. 给 AI Agent 的自动安装提示词 / Prompt for Your AI Agent

将本仓库克隆到本地后，你可以直接对 AI Agent 发送以下指令完成受控安装：

> 请完整阅读当前目录的 `INSTALL.md`。先严格向我展示无默认值的中英双语语言选择问题并等待我明确回复 `zh` 或 `en`。在我确认语言后，在当前仓库父目录下构建并校验 `t2ag-0.3.4.zip`，再安装到同级尚不存在的 `t2ag-runtime` 目录中（若已存在则立即停止并报告，严禁覆盖）。安装完成后运行 `home`、`notebook` 与 `doctor --full` 验证结果，未经我单独明确授权不得删除本发行源目录。

> Read `INSTALL.md` in full. First ask me the required bilingual language question with no default and wait for my explicit choice (`zh` or `en`). Once I choose, build and verify `t2ag-0.3.4.zip` in the parent directory and install it into a new sibling `t2ag-runtime` folder (stop immediately if it already exists; never overwrite). Then run `home`, `notebook`, and `doctor --full` to verify, and keep this release source unless I separately authorize deleting it.
