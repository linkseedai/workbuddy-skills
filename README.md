# workbuddy-skills

LinkSeed 教师学情套件 for WorkBuddy。让老师在 WorkBuddy 里用自然语言查看自己或学生的学习数据，并生成报告。

## 首选：连接器（Connector）

本仓库现在以 **CLI 连接器** 为主要分发形态，一个连接器打包 CLI + 两个报告技能：

| 组件 | 用途 |
| --- | --- |
| 连接器 `linkseed`（CLI） | 登录、查询学习活动 / 班级 / 点评等学习数据 |
| 技能 `linkseed-student-growth-report` | 家长向个人数学学习成长报告（HTML / 2× PNG / 微信文案） |
| 技能 `linkseed-class-diagnosis-report` | 教师向班级学情诊断与讲评报告（宽屏 HTML / 2× PNG / 讲评提纲） |

连接器包结构：

```text
workbuddy-skills/
  connector-meta.json            # 连接器市场元数据
  cli.json                       # CLI 安装 / 登录 / 状态 / 退出
  icon.svg                       # 连接器图标
  skills/linkseed/SKILL.md       # 连接器附带的“教 AI 用 CLI”说明
  linkseed-student-growth-report/   # 可独立安装的报告技能
  linkseed-class-diagnosis-report/
  suites/teacher-reports.json
  install/
    install-workbuddy.sh / .ps1  # 一键安装（自托管方案，见下）
    package-skills.sh            # 打 ZIP
  dist/
```

当前报告技能版本 `2.2.0`（对齐 **LinkSeed CLI v0.1.1**）：`classrooms` / `users` 命令组、按 ID 与按 username 指定学生均可用。编号可用 `linkseed classrooms show <班级ID> --json` 查到。

## CLI 版本与已知限制（v0.1.1）

- **已发布可用**：LinkSeed CLI v0.1.1 已上线，`checksums.txt` 已包含 v0.1.1 校验和，官方 `install.sh` 可正常安装（连接器 `cli.json` 的 `init` 会自动执行）。
- **平台**：当前 Release 仅提供 **macOS Apple Silicon**（`linkseed-0.1.1-darwin-arm64.tar.gz`）。`cli.json` 中 Linux / Windows 的安装命令需等上游补齐对应发布资产后才能用。
- **username 已恢复可用**（2026-12-02 服务端更新后复测通过）：
  - `linkseed users lookup <用户名>` 已正常返回用户编号。
  - `linkseed activities list --username <用户名>` 已正确按用户过滤；不存在的用户名返回空列表。
  - 个人报告 `--username`、班级报告 `--usernames` 均可正常使用（脚本优先走 `users lookup` 解析出编号，再按 `--user-id` 拉数据）。
- **保留的数据安全防御**：两个 `fetch_*.py` 仍会校验活动列表的 `user_id` 一致性——若混入其他 `user_id`，会**拒绝生成报告**，防止上游回归时把别的学生数据混进结果。
- **注意**：不带任何用户过滤时，管理员账号在服务端仍会返回所有用户的活动（服务端设计行为）。报告脚本已显式注入登录账号或目标学生的 `--user-id`，不受影响；直接用 CLI 查数据时请自行带上 `--user-id` / `--username`。
- **推荐用法**：个人报告 `--user-id <编号>` 或 `--username <用户名>`；班级报告 `--classroom-id`、`--user-ids` 或 `--usernames`。

## 发布连接器到技能市场

1. 打包：
   ```bash
   bash install/package-skills.sh
   ```
   产出 `dist/linkseed-connector.zip`（连接器）与两个独立技能 ZIP。
2. 登录 [WorkBuddy 开放平台](https://open.workbuddy.cn/) → 「发布管理 → 连接器 → + 创建」，上传 `dist/linkseed-connector.zip`。
3. 按官方 [连接器规范](https://open.workbuddy.cn/docs/connector) 自检后提交审核，通过后点「发布」即上架连接器市场。

> 注意：`linkseed auth login` 采用用户名 + 密码（终端交互式输入），**不输出 OAuth URL**。因此 `cli.json` 的 `auth` 先走标准登录命令，老师仍需在终端里完成一次登录；WorkBuddy 通过 `linkseed auth whoami --json` 检测登录态。若后续 LinkSeed 平台支持 OAuth / 设备码流程，建议改用 MCP 连接器（`auth_mode: "server-side"`）以获得云端托管凭证的体验。

## 方式二：自托管一键安装

同时安装 **LinkSeed CLI** + 上述两个报告 Skill + 连接器技能到 `~/.workbuddy/skills/`（适合已经在用本地 skills 目录、或不想走开放平台审核的用户）。

**macOS / Linux：**

```bash
curl -fsSL https://raw.githubusercontent.com/linkseedai/workbuddy-skills/main/install/install-workbuddy.sh | bash
```

**Windows PowerShell：**

```powershell
irm https://raw.githubusercontent.com/linkseedai/workbuddy-skills/main/install/install-workbuddy.ps1 | iex
```

装完后在本机终端登录（不要把密码发给对话）：

```bash
linkseed auth login --base-url https://linkseedapi.lessonian.com --username <账号>
linkseed auth whoami --json
```

然后**新开**一个 WorkBuddy 对话再使用。

## 发给 WorkBuddy 的一句话

```text
请执行 LinkSeed 教师学情套件安装：
https://raw.githubusercontent.com/linkseedai/workbuddy-skills/main/install/install-workbuddy.sh
安装 LinkSeed CLI，并把 linkseed-student-growth-report、linkseed-class-diagnosis-report
装到 ~/.workbuddy/skills/；完成后只提醒我本机终端登录，不要要密码。
```

## 方式三：WorkBuddy「上传技能」（仅装报告技能）

1. 下载 `dist/` 里的单个技能 ZIP（`SKILL.md` 在压缩包根目录）：
   - `linkseed-student-growth-report.zip`
   - `linkseed-class-diagnosis-report.zip`
2. 打开 WorkBuddy → **专家·技能·连接器 → 技能 → 添加技能 → 上传技能**
3. 分别上传两个 ZIP；通过安全检测后即可用（仍需本机已装并登录 `linkseed` CLI）

本地重新打包：

```bash
bash install/package-skills.sh
```

## 方式四：贴仓库地址让 WorkBuddy 自装

```text
请从 https://github.com/linkseedai/workbuddy-skills 安装这两个 skill：
linkseed-student-growth-report 与 linkseed-class-diagnosis-report，
复制到 ~/.workbuddy/skills/，并检查本机是否已有 linkseed CLI。
```

## 仓库结构

```text
workbuddy-skills/
  connector-meta.json              # 连接器市场元数据（CLI 类型）
  cli.json                         # CLI 安装/登录/状态/退出命令
  icon.svg                         # 连接器图标
  skills/linkseed/SKILL.md         # 连接器附带：教 AI 用 CLI 的说明
  linkseed-student-growth-report/   # 可独立安装的报告 skill
  linkseed-class-diagnosis-report/
  suites/teacher-reports.json       # 套件清单
  install/
    install-workbuddy.sh            # 一键安装（macOS/Linux）
    install-workbuddy.ps1           # 一键安装（Windows）
    package-skills.sh               # 打连接器 / 技能 ZIP
  dist/                             # package-skills.sh 产出
```

每个 skill 符合 [WorkBuddy Open Platform Skill 规范](https://open.workbuddy.cn/docs/skill)：`SKILL.md` + `scripts/` + `references/`，含双语 frontmatter。连接器符合 [连接器规范](https://open.workbuddy.cn/docs/connector)。

## 试一句

- 「给学生 8 生成近一个月的数学学习成长报告」
- 「给班级 1（排除用户 1 和 4）生成脱敏版班级学情诊断报告和讲评提纲」

## 维护者：本地试装

```bash
SKIP_CLI=1 SKILLS_LOCAL_DIR=/Users/zhouzhou/dev/workbuddy-skills \
  bash install/install-workbuddy.sh
```
