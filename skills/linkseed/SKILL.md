---
name: linkseed
description: 通过 linkseed CLI 访问 LinkSeed 学习平台，查询登录账号自己或（管理员）指定学生的学习数据，并生成个人学习成长报告、班级学情诊断报告或团队学情对比。触发词：linkseed、学情、学习数据、成长报告、班级诊断、讲评提纲、作答判决、知识点、手写轨迹、五维信号。
version: 1.3.0
author: Linkseed Academy
---

# LinkSeed 连接器（CLI）

本连接器把 `linkseed` CLI 接入 WorkBuddy，让老师用自然语言查询自己或学生的学习数据，并驱动下面三个报告技能产出可视化报告：

- **个人成长报告**：`linkseed-student-growth-report`
- **班级学情诊断报告**：`linkseed-class-diagnosis-report`
- **团队学情对比**：`linkseed-team-learning-report`

## 路径约定

- `<skill_root>` = 本 `SKILL.md` 所在目录（`skills/linkseed/`）。
- 完整 CLI 命令与字段语义见 @references/upstream-readme.md（`linkseed` CLI 的上游 README），需要精确语义时加载它。

## CLI 版本与安装

- 目标版本 **LinkSeed CLI v0.1.1**（已发布，含 `classrooms` / `users` 命令组）。
- 官方安装：`curl -fsSL https://linkseedcdn.lessonian.com/dist/linkseedai/install.sh | LINKSEED_NO_SKILLS=1 bash`（国内 CDN，无需代理）。
- 当前 Release 仅提供 **macOS Apple Silicon**（`darwin-arm64`）二进制；Linux / Windows 需等上游补齐发布包。

个人报告 V3 要求 CLI 支持 `activities show <id> --report-evidence --json`，且服务端返回原始证据。团队学情对比要求 `linkseed learning --help` 中含 snapshot、compare，服务端支持 timeline 接口。功能缺失时说明需要升级 CLI 或后端；按各报告技能的入口执行取数及导出。

## 登录与状态

- 登录态检查（幂等、无副作用，可被频繁调用）：
  ```bash
  linkseed auth whoami --json
  ```
  成功返回 JSON（含 `token_type`、`user_id` 等）且退出码为 `0`。
- 未登录时，**只提示用户在本机终端自行登录**，绝不在对话里索要或保存密码 / token：
  ```bash
  linkseed auth login --base-url https://linkseedapi.lessonian.com --username <用户名>
  ```
  密码由 CLI 在终端里单独询问（不回显）。
- 退出登录：`linkseed auth logout`

## 常用命令速查

| 命令 | 作用 |
| --- | --- |
| `linkseed auth whoami --json` | 查看当前登录用户（不打印凭证） |
| `linkseed activities list` | 列出学习活动，可按 `--status` / `--query` / `--limit` 筛选；管理员用 `--user-id <编号>` 看他人 |
| `linkseed activities show <编号>` | 查看活动状态、点评、消息统计（`--messages` 看对话，`--json` 看笔迹坐标） |
| `linkseed activities export <编号>` | 把一门课导出为完整 Markdown |
| `linkseed activities evaluation generate <编号>` | 生成 / 重新生成课程点评 |
| `linkseed classrooms list` | 列出当前账号可见班级（管理员可看全部） |
| `linkseed classrooms show <班级编号>` | 查看班级详情与成员学习统计（管理员，可用来查学生编号） |
| `linkseed users lookup <用户名>` | 按用户名查应用用户编号（管理员） |

- **按 ID 或按 username 均可**（服务端更新后 username 已恢复）：`activities list --user-id <编号>` 与 `activities list --username <用户名>` 都能正确过滤；报告脚本优先用 `users lookup` 解析编号，再按 ID 拉数据。
- 不知道学生编号时，用 `linkseed classrooms show <班级编号> --json` 取成员 ID，或用 `linkseed users lookup <用户名> --json` 按用户名查。
- 不带任何用户过滤时，管理员账号在服务端会拿到所有人的活动（服务端设计行为）；报告脚本会自动补上目标用户的 `--user-id`。直接用 CLI 查询时请自行带 `--user-id` / `--username`。
- 报告脚本仍保留 `user_id` 一致性防御：若活动列表混入其他用户的数据会拒绝生成报告，防止上游回归时串数据。
- 除 `activities export` 外，以上命令均可加 `--json`。

## 数据访问边界

- 普通账号只能访问**自己的**数据；管理员（`can_view_any_user`）才能查看指定学生或班级。
- 老师查看“自己或学生的学习数据”时，严格遵守登录账号的权限，不越权、不猜测结果。

## 产出报告

当用户要的是可视化报告而非原始数据时，调用对应技能：

- 个人报告 → 按 `linkseed-student-growth-report` 的 SKILL.md 执行
- 班级报告 → 按 `linkseed-class-diagnosis-report` 的 SKILL.md 执行
- 两个时间窗或快照的团队对比 → 按 `linkseed-team-learning-report` 的 SKILL.md 执行

## 失败处理

- 未登录 → 提示用户终端登录后重试，不要索要密码。
- 退出码非 `0` → 读出错误行（如 `{"status": 401, "detail": "..."}`）判断原因：`401` 凭证失效、`404` 活动/用户不存在、`403/409/422` 权限或内容问题。
