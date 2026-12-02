---
name: linkseed-class-diagnosis-report
display_name: LinkSeed 班级数学学情诊断与讲评报告
display_name_en: LinkSeed Class Diagnosis Report
description: 通过 linkseed CLI 批量拉取班级成员的学习活动、作答判决硬统计、知识点、手写过程轨迹与五维信号，生成 V2 教师向班级学情诊断与讲评报告（含统一口径 KPI、进度×掌握双维矩阵、知识点分布、匿名手写错例/范例对比、多模态效能关联、全班五维分布、3+1 动态分层与分层巩固练习建议，输出宽屏 HTML、2× 高清 PNG 与 Markdown 讲评提纲）。触发词：班级学情、班级诊断、讲评提纲、班级报告、分层名单、脱敏报告。
description_zh: 通过 linkseed CLI 生成 V2 班级学情诊断报告（双维掌握矩阵、知识点分布、多模态关联、3+1 分层、匿名手写对比与 10 分钟讲评提纲）。
description_en: Aggregate a class via linkseed CLI into a V2 diagnostic report with mastery matrix, multimodal correlation, 3+1 support tiers, handwriting contrast, and debrief plan.
version: 2.1.0
author: Linkseed Academy
examples_zh:
  - "用 linkseed CLI 给班级 1（数学思维课体验班，排除用户 1 和 4）生成 V2 脱敏版班级学情诊断报告和讲评提纲。"
  - "分析学生 2、6、7、8、9、10、11、12 的近期和倍问题学情，生成 V2 班级学情诊断大图、匿名手写对比与 10 分钟讲评提纲。"
  - "用用户名 alice,bob,carol 生成脱敏版班级学情诊断报告（管理员账号）。"
examples_en:
  - "Generate a V2 anonymized class diagnosis report and debrief outline for classroom 1, excluding users 1 and 4."
  - "Analyze students 2,6,7,8,9,10,11,12 on recent ratio-word problems and produce the class diagnosis PNG with handwriting contrast."
  - "Build an anonymized class diagnosis report for usernames alice,bob,carol (admin)."
---

# LinkSeed 班级数学学情诊断与讲评报告（V2）

通过 `linkseed` CLI 把全班真实过程数据（作答判决、知识点、多模态互动、完整手写画布与五维信号）聚合成一份 **数据严谨、可追溯、直接指导“诊断 → 讲评 → 练习 → 复测”闭环** 的教师端宽屏报告。

## 路径约定（WorkBuddy）

- `<skill_root>` = 本 `SKILL.md` 所在目录的绝对路径（通常是 `~/.workbuddy/skills/linkseed-class-diagnosis-report`）。
- 所有脚本必须用 `<skill_root>/scripts/...` 调用，不要依赖当前工作目录恰好是 skill 目录。
- 报告产物写到**当前工作区**下的 `./out/`（或用户指定目录），不要写进 `<skill_root>`。
- Schema 见 @references/class-report-schema.md。

## 前置依赖

1. 本机已安装 `linkseed` CLI，且在 `PATH` 中可用（`linkseed -h`）。
2. 已登录管理员/可看全班账号：`linkseed auth whoami --json` 成功。若未登录，**只提示用户在本机终端自行登录**，不要在对话里索要或保存密码 / token：
   ```bash
   linkseed auth login --base-url https://linkseedapi.lessonian.com --username <用户名>
   ```
3. Python 3 可用（`python3`）；渲染 PNG 优先使用本机 Chrome / Chromium。
4. CLI 版本：**LinkSeed CLI v0.1.1 已发布**，`classrooms list/show` 可用（方式 A 推荐）。但按 **username 名单**（方式 C）目前受上游缺陷影响，推荐用 `--classroom-id` 或 `--user-ids`。

## 核心原则

1. **三层分母隔离，杜绝误判**：严格区分 `在册人数 / 活跃参学人数 / 有效计分样本`，0 活动学生单独列在「暂无学习记录·待督学唤醒」条，绝不混入 C 组学业帮扶名单。
2. **进度与掌握分离**：纯微课或计分要点 `< 2` 的已完结课强制标为「已完成·待练验证」，防止把“听完微课”误判为“独立掌握”。
3. **证据全链路可追溯**：Trouble Spots 挂接发生频次、涉及学生、原始错答证据与匿名手写错例；10 分钟讲评区内置匿名手写「错例 vs 范例」投屏对比。
4. **去技术化**：禁止输出 `turn_1`、`partial`、`revealed`、消息 ID 或原始 LaTeX（`$...$`、`\times`），算式统一使用 `+` `-` `×` `÷` `=`。

## 执行步骤

### 第 1 步：确认 CLI 管理员登录态

```bash
linkseed auth whoami --json
```

### 第 2 步：拉取 V2 班级数据包（确定性算好全班指标与分层）

- **方式 A（推荐，使用 CLI 班级命令）**：
  ```bash
  linkseed classrooms list --json
  python3 <skill_root>/scripts/fetch_class_data.py \
    --classroom-id <班级ID> \
    --exclude-user-ids 1,4 \
    --anonymize \
    --out ./out/class_<班级ID>_v2_bundle.json
  ```
- **方式 B（手动 ID 名单）**：
  ```bash
  python3 <skill_root>/scripts/fetch_class_data.py \
    --class-name "数学思维课体验班" \
    --grade "三年级" \
    --user-ids 2,6,7,8,9,10,11,12 \
    --anonymize \
    --out ./out/class_v2_bundle.json
  ```
- **方式 C（手动 username 名单；管理员；⚠️ 当前部署暂不可用）**：

  > 服务端 `/users/lookup` 返回 404，且 `activities list --username` 的过滤被忽略。脚本会**明确报错并拒绝生成报告**，避免混入其他学生数据。请改用方式 A / B；待上游修复后自动恢复。

  ```bash
  python3 <skill_root>/scripts/fetch_class_data.py \
    --class-name "数学思维课体验班" \
    --grade "三年级" \
    --usernames alice,bob,carol \
    --anonymize \
    --out ./out/class_v2_bundle.json
  ```

名单来源互斥：`--classroom-id` / `--roster` / `--user-ids` / `--usernames` **只能选一种**。

常用参数：
- `--from YYYY-MM-DD` / `--to YYYY-MM-DD` / `--query <关键词>`：筛选时间或专题；
- `--split-date YYYY-MM-DD`：指定全班前期 vs 近期对比的分界日期（不传则自动按日期切分）；
- `--fill-missing` / `--refresh-missing-signals`：自动补齐缺失点评或历史旧点评的五维信号；
- `--workers 4`：并发拉取活动详情（默认 4 并发）。

### 第 3 步：阅读数据包并撰写 `class_report.json`

通读 `<class_v2_bundle.json>` 中的 `totals`、`lesson_matrix`、`knowledge_mastery`、`multimodal_correlation`、`five_dimensions`、`growth_comparison`、`support_groups`、`evidence_samples`，按 @references/class-report-schema.md 撰写 `./out/class_v2_report.json`：

- 尊重脚本已算出的硬指标、矩阵 6 态和 3+1 分层归组；
- `trouble_spots` 务必引用 `evidence_samples` 中的真实错答与匿名手写 URL；
- `push_recommendations` 面向非技术教师，只写教学层面的练习安排，**不要在报告正文中出现任何 CLI 命令行细节**。

### 第 4 步：渲染宽屏 HTML、2× 高清 PNG 与 Markdown 讲评提纲

```bash
python3 <skill_root>/scripts/render_class_report.py \
  --data ./out/class_v2_bundle.json \
  --report ./out/class_v2_report.json \
  --out-dir ./out
```

输出文件：
- `<班级名>-学情诊断报告.html`（1180px 宽屏投屏级报告）
- `<班级名>-学情诊断报告.png`（Chrome 优先，2× 高清全高大图）
- `<班级名>-教研讲评提纲.md`（完整备课与复测验收清单）

渲染完成后务必目视检查 PNG，确认全高无裁切、手写对比图清晰、未参学学生已与 C 组分离。
