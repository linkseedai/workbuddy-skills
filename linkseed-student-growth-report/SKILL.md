---
name: linkseed-student-growth-report
display_name: LinkSeed 个人数学学习成长报告
display_name_en: LinkSeed Student Growth Report
description: 通过 linkseed CLI 拉取单个学生的学习活动、作答判决硬统计、知识点、手写过程轨迹与课程点评，支持自动补齐缺失点评与五维信号，生成 V2 家长向数学学习成长报告（含知识点四态地图、双层五维雷达图、前后期进步对比、三步解题过程还原与双轨可执行任务单，输出 HTML、2× 高清长图 PNG 与微信转发文案）。触发词：学习成长报告、个人报告、家长报告、成长长图、微信转发文案、学生报告。
description_zh: 通过 linkseed CLI 生成 V2 个人数学成长报告（知识点地图、双层五维雷达、进步对比、三步解题过程与可执行任务单）。
description_en: Pull one student's learning data via linkseed CLI and render a V2 evidence-based parent math growth report.
version: 2.1.0
author: Linkseed Academy
examples_zh:
  - "帮我用 linkseed CLI 生成学生 9 最近的数学学习成长报告，输出 V2 高清长图和微信转发文案。"
  - "给学生用户名 alice 生成近一个月的学习成长报告（管理员账号）。"
  - "给学生 8 生成近一个月的学习成长报告，如果发现已完结但没生成点评的课，顺手补齐点评再汇总。"
examples_en:
  - "Generate a V2 math growth report for student 9 with a high-res long PNG and WeChat share text."
  - "Build last-month growth report for username alice (admin)."
  - "Build last-month growth report for student 8; fill missing course evaluations first."
---

# LinkSeed 个人数学学习成长报告（V2）

用 `linkseed` CLI 把一位学生在某段时间内的真实学习轨迹（课程进度、知识点、`tutor_answer_judgments` 硬统计、典型纠错过程与手写留痕、单课点评与五维信号）整理成一份 **大字人话 + 小字硬据** 的家长向成长报告。

## 路径约定（WorkBuddy）

- `<skill_root>` = 本 `SKILL.md` 所在目录的绝对路径（通常是 `~/.workbuddy/skills/linkseed-student-growth-report`）。
- 所有脚本必须用 `<skill_root>/scripts/...` 调用，不要依赖当前工作目录恰好是 skill 目录。
- 报告产物写到**当前工作区**下的 `./out/`（或用户指定目录），不要写进 `<skill_root>`。
- Schema 见 @references/report-schema.md。

## 前置依赖

1. 本机已安装 `linkseed` CLI，且在 `PATH` 中可用（`linkseed -h`）。
2. 已登录：`linkseed auth whoami --json` 成功。若未登录，**只提示用户在本机终端自行登录**，不要在对话里索要或保存密码 / token：
   ```bash
   linkseed auth login --base-url https://linkseedapi.lessonian.com --username <用户名>
   ```
3. Python 3 可用（`python3`）；渲染 PNG 优先使用本机 Chrome / Chromium。
4. CLI 版本：**LinkSeed CLI v0.1.1 已发布**（含 `classrooms` / `users` 命令组），官方 `install.sh` 可直接安装。但按 **username** 指定学生目前受上游缺陷影响（见「按用户名」小节），**推荐始终用 `--user-id` 数字编号**；编号可用 `linkseed classrooms show <班级ID> --json` 查到。

## 核心原则

1. **证据优先，绝不编造**：顶部 KPI、知识点四态、五维雷达档位与置信度、前后期进步对比均由 `fetch_student_data.py` 确定性计算，严禁虚构考试分数、排名或未观察到的结论。
2. **全类型家长友好**：大字用生活化语言，30 秒读懂核心结论与家庭行动；原始计分比、课次来源保留在小字角标中；严禁在正文出现 `未按要求作答`、`护栏触发`、`turn_1`、`partial`、`revealed` 或原始 LaTeX（`$...$`、`\times`）。
3. **精炼去重**：全篇收敛为 7 大模块，不再重复复述同一优点或短板，也不堆砌十几行流水账。

## 执行步骤

### 第 1 步：检查 CLI 登录状态

```bash
linkseed auth whoami --json
```

若未登录，按「前置依赖」提示用户在终端登录后重试。

### 第 2 步：拉取 V2 学生数据包（确定性算好全部指标）

按 **用户 ID**（推荐已有编号时）：

```bash
python3 <skill_root>/scripts/fetch_student_data.py \
  --user-id <学生ID> \
  --out ./out/student_<学生ID>_bundle.json
```

按 **用户名**（管理员；与 `--user-id` 互斥）：

> ⚠️ **当前部署暂不可用（CLI v0.1.1 已知上游缺陷）**：服务端 `/users/lookup` 返回 404，且 `activities list --username` 的过滤被忽略（会返回全部用户的活动）。脚本遇到这种情况会**明确报错并拒绝生成报告**，以免把其他学生的数据混进一个人的报告。请改用 `--user-id`；待上游修复后此路径自动恢复。

```bash
# 仅在上游 /users/lookup 已启用后可用
linkseed users lookup <用户名> --json

python3 <skill_root>/scripts/fetch_student_data.py \
  --username <用户名> \
  --out ./out/student_<用户名>_bundle.json
```

不传 `--user-id` / `--username` 时，脚本会**显式锁定当前登录用户的编号**拉数据（不再依赖服务端默认行为，避免管理员账号串到全班数据）。

常用参数：
- `--user-id` 与 `--username` **只能二选一**；当前部署请优先 `--user-id`（精确可靠）；
- `--from 2026-10-01` / `--to 2026-11-23` / `--query <关键词>`：筛选范围；
- `--split-date 2026-11-10`：显式指定前期 vs 近期的分界日期（不传则自动按日期中点分期，单期自动降级）；
- `--fill-missing`：自动为“已完结但尚无点评”的活动调用 `linkseed activities evaluation generate <id>`；
- `--refresh-missing-signals`：对历史旧点评中缺少 `dimension_signals` 的课程自动重跑补齐；
- `--cli-cmd "linkseed"`：默认即可；仅当 `linkseed` 不在 `PATH` 时再改。

### 第 3 步：阅读数据包并编写 `report.json`

通读 `<bundle.json>` 中的 `knowledge_mastery`、`radar_profile`、`growth_comparison`、`process_highlights`、`action_candidates` 与各课 `evaluation_summary`，按 @references/report-schema.md 编写 `./out/student_<学生ID>_report.json`：

- `executive_summary`：2 句话写清“最大优势 + 近期变化 + 下步首要动作”；
- `topic_plain_intro`：1 句 ≤45 字大白话科普本阶段数学内容；
- `process_stories`：基于 `bundle["process_highlights"]` 润色 1–2 个三步过程故事（`① 最初卡点 → ② 老师点拨 → ③ 自己改对`），保留真实 `pen_image_url`（无图填 `null`）；
- `child_tasks`：基于 `bundle["action_candidates"]` 润色 2–3 张具体任务卡（含耗时与过关标准）；
- `parent_scripts`：只写 **2 条** 零门槛陪练动作，每条必须配可直接照念的 `quote` 一句话问法。

### 第 4 步：渲染 V2 HTML、2× 高清 PNG 与微信文案

```bash
python3 <skill_root>/scripts/render_report.py \
  --data ./out/student_<学生ID>_bundle.json \
  --report ./out/student_<学生ID>_report.json \
  --out-dir ./out
```

输出文件：
- `<学生称呼>-学习成长报告.html`
- `<学生称呼>-学习成长报告.png`（Chrome 优先，自动精确测量全高，2× 视网膜清晰度）
- `<学生称呼>-学习成长报告-微信转发文案.txt`

渲染完成后务必目视检查 PNG，确认全高无裁切、无文字重叠、无工程黑话。

### 第 5 步（可选演示闭环）：按任务卡一键派课

家长或老师确认 `child_tasks` 后，可直接调用 `linkseed course relearn <课程编号> --json` 或 `linkseed course create --learning-plan-id <学案编号> --course-mode tutoring --json` 形成“诊断 → 报告 → 派课”闭环。
