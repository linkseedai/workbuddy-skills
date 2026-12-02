# workbuddy-skills

LinkSeed 教师学情套件。含 1 个连接器和 2 个报告技能。

## 1. 组件

| 类型 | 名称 | 用途 |
| --- | --- | --- |
| 连接器 | `linkseed` | 登录 LinkSeed，查询学习数据 |
| 技能 | `linkseed-student-growth-report` | 生成学生成长报告 |
| 技能 | `linkseed-class-diagnosis-report` | 生成班级诊断报告 |

## 2. 安装

macOS 或 Linux，执行：

```bash
curl -fsSL https://linkseedcdn.lessonian.com/dist/linkseedai/install.sh | bash
```

Windows，打开 PowerShell，执行：

```powershell
irm https://linkseedcdn.lessonian.com/dist/linkseedai/install.ps1 | iex
```

安装器执行 3 个步骤：

1. 安装 CLI 到 `~/.local/bin`。
2. 安装 3 个技能到 `~/.workbuddy/skills/`。
3. 校验每个文件的 sha256。

## 3. 登录

在本机终端执行。不要在对话里输入密码。

```bash
linkseed auth login --base-url https://linkseedapi.lessonian.com --username <账号>
linkseed auth whoami --json
```

关闭 WorkBuddy。重新打开 WorkBuddy。

## 4. 发布到 OSS

分发根路径固定：

```text
https://linkseedcdn.lessonian.com/dist/linkseedai
```

### 4.1 上传清单

发布 4 组文件：

| 本地路径 | OSS 路径 |
| --- | --- |
| `install/install-workbuddy.sh` | `dist/linkseedai/install.sh` |
| `install/install-workbuddy.ps1` | `dist/linkseedai/install.ps1` |
| `dist/versions/v<版本>/` | `dist/linkseedai/versions/v<版本>/` |
| `dist/latest.json` | `dist/linkseedai/latest.json` |

第 4 组必须最后上传。`install/publish.sh` 已按此顺序实现。

安装器只校验 sha256，不校验签名。发布流程不生成 `.minisig` 文件。

### 4.2 版本目录

`versions/v<版本>/` 的文件数随平台数变化。当前发 macOS 双架构，含 7 个文件：

| 文件 | 说明 |
| --- | --- |
| `darwin-arm64.json` | 平台清单 |
| `darwin-amd64.json` | 平台清单 |
| `linkseed-<版本>-darwin-arm64.tar.gz` | CLI 包 |
| `linkseed-<版本>-darwin-amd64.tar.gz` | CLI 包 |
| `skills.json` | 技能包清单 |
| `skills.tar.gz` | 技能包 |
| `checksums.txt` | 全部产物的 sha256 |

每增加一个平台，多 2 个文件：`<平台>.json` 和 CLI 包。

### 4.3 步骤

1. 配置凭证。只需一次。

```bash
ossutil config
```

`aliyun configure` 仅用于刷新 CDN。可跳过。

2. 发布。

```bash
bash install/publish.sh
```

脚本按顺序执行 7 个动作：

| 顺序 | 动作 |
| --- | --- |
| 1 | 打 `skills.tar.gz` |
| 2 | 检查 CLI 包。缺包则中止 |
| 3 | 生成平台清单、`skills.json`、`checksums.txt`、`latest.json` |
| 4 | 检查 bucket 权限 |
| 5 | 上传产物 |
| 6 | 上传入口脚本 |
| 7 | 上传 `latest.json` |

上传后，脚本刷新 CDN，再下载每个文件比对 sha256。任一不一致则报错退出。

刷新 CDN 需要 `cdn:RefreshObjectCaches` 权限。无权限时脚本跳过刷新。`latest.json` 缓存 60 秒，未刷新也会在 1 分钟内回源。

3. 只生成产物，不上传。

```bash
bash install/publish.sh --build-only
```

4. 演练。打印上传动作，不写对象。

```bash
bash install/publish.sh --dry-run
```

5. 更换 bucket 或增加平台。

```bash
BUCKET=mybucket PLATFORMS="darwin-arm64 darwin-amd64" bash install/publish.sh
```

### 4.4 禁止操作

- 不要开 Referer 防盗链。`curl` 不带 Referer。开启后安装返回 403。
- 不要覆盖已发布的版本目录。版本目录永久缓存。
- 不要给 `latest.json` 设长缓存。回滚需要分钟级生效。

脚本检测到同名版本已发布时会中止。确实需要覆盖时加 `FORCE=1`，同时要接受已缓存清单与新包不匹配的风险。

```bash
FORCE=1 bash install/publish.sh
```

## 5. 发布连接器到市场

1. 生成连接器包。
2. 打开 [WorkBuddy 开放平台](https://open.workbuddy.cn/)。进入「发布管理 → 连接器 → + 创建」。
3. 上传 `dist/linkseed-connector.zip`。
4. 提交审核。审核通过后发布。

## 6. 版本限制

- 当前 CLI 版本 `v0.1.1`。
- 当前 CDN 有 `darwin-arm64` 与 `darwin-amd64` 包。Linux、Windows 报「找不到平台清单」。
- 报告脚本校验 `user_id` 一致性。数据混入其他学生时，拒绝生成报告。
- 登录采用终端交互式输入。`linkseed auth login` 不输出 OAuth URL。

## 7. 调试

```bash
SKIP_CLI=1 SKILLS_LOCAL_DIR=/Users/zhouzhou/dev/workbuddy-skills bash install/install-workbuddy.sh
bash install/install-workbuddy.sh --uninstall
```
