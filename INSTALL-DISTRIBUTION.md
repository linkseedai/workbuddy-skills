# LinkSeed 中国大陆安装分发规范（OSS + CDN）

> 版本：v0.1（草案） · 适用范围：WorkBuddy 连接器、LinkSeed CLI、技能包
> 目标读者：发布、运维、连接器维护者

---

## 0. 目标（先对齐）

**任何一位中国大陆境内的用户，在电信 / 联通 / 移动 / 教育网 / 企业代理等常见网络下，用一条命令完成 Connector + CLI + 技能的安装。全程不依赖 GitHub，不需要代理，不需要 git，不需要 Homebrew。**

验收口径：

| 指标 | 目标值 |
| --- | --- |
| 安装成功率（分运营商统计） | ≥ 99% |
| P95 端到端耗时（10 Mbps 家庭宽带） | ≤ 60 s |
| 单包体积 | ≤ 30 MB |
| 首次失败后 | 自动切源重试，无需用户干预 |
| 用户需手动完成的步骤 | 只有登录 |

---

## 1. 现在为什么会卡

问题不在“源码托管”，而在**老师机器上的每一个下载请求都落在 GitHub 域名**：

| 位置 | 当前地址 | 失败原因 |
| --- | --- | --- |
| 引导脚本 | `raw.githubusercontent.com/.../install-workbuddy.sh` | raw 域国内间歇性不可达 |
| CLI 安装脚本 | `raw.githubusercontent.com/linkseedai/cli/main/install.sh` | 同上 |
| CLI 二进制 | `github.com/.../releases/download/v0.1.1/...` | Release 资源跳转到 objects 域，限速严重 |
| 技能仓库 | `git clone github.com/linkseedai/workbuddy-skills.git` | 强依赖 git，clone 全历史慢 |
| **连接器初始化** | `cli.json` 的 `init` 命令 | **WorkBuddy 直接执行它**，只改脚本不改这里等于没改 |

最后一行是最容易漏的：`cli.json` 才是连接器的安装入口，优先级高于 `install/` 目录。

---

## 2. 设计原则

1. **单一入口域名**：所有产物只暴露 `linkseedcdn.lessonian.com/dist/linkseedai`，用户不需要知道 OSS、CDN、Gitee 的存在。
2. **版本不可变**：`/versions/vX.Y.Z/` 一旦发布永不覆盖，缓存可以永久化。
3. **清单可变**：只有 `latest.json` 允许改，用于发布、回滚、灰度。
4. **多源回退**：主源 → 备源 → 兜底源，按顺序自动切换。
5. **完整性校验**：sha256 保证产物完整。minisign 签名尚未启用。
6. **失败可读**：任何错误都要告诉用户“哪个源、哪个文件、下一步做什么”，不要只抛 curl 退出码。

---

## 3. 域名与存储配置

### 3.1 域名

```
linkseedcdn.lessonian.com        CNAME → CDN 加速域名
分发根路径                        /dist/linkseedai
```

- 大陆节点加速 + 自有域名 => **必须完成 ICP 备案**。`lessonian.com` 已在用，新增子域按现有主体备案即可，通常 1–3 周。
- 未完成备案前，可临时使用云厂商默认域名（如 `bucket-xxx.cos.ap-shanghai.myqcloud.com/dist/linkseedai`）过渡，但**不要长期使用**：无限速保障、无 CDN、域名不可控。
- **路径深度固定为 `/dist/linkseedai`**，所有缓存规则、鉴权规则都要带上这个前缀，不要再改。

### 3.2 Bucket 权限

推荐 **私有读 + CDN 回源鉴权**：

- 对象存储 Bucket 设为私有，禁止公网直取；
- CDN 回源时携带 OSS/COS 鉴权（阿里云「私有 Bucket 回源」、腾讯云「回源鉴权」）；
- 对外只有 CDN 域名可用，避免原始域名被刷。

如果为了省事用公共读，至少加**用量封顶 + 告警**，防止被恶意刷流量。

### 3.3 缓存策略

| 路径 | Cache-Control | 理由 |
| --- | --- | --- |
| `/dist/linkseedai/versions/*` | `public, max-age=31536000, immutable` | 版本不可变，永久缓存 |
| `/dist/linkseedai/latest.json` | `public, max-age=60, s-maxage=60` | 发布/回滚要能分钟级生效 |
| `/dist/linkseedai/install.sh`、`/dist/linkseedai/install.ps1` | `public, max-age=300` | 入口脚本允许迭代 |
| `/dist/linkseedai/keys/*` | `public, max-age=3600` | 公钥 |

用 CDN 的**路径规则**配置，同时给对象写 `Cache-Control` 元数据做兜底。

### 3.4 必须开启的开关

- **Range 透传**：开启 Range 回源，否则断点续传失效，弱网下 12 MB 的包很容易前功尽弃。
- **HTTPS 强制**：HTTP 301 到 HTTPS，TLS 1.2+。
- **HTTP/2**：可以开，但必须允许降级 HTTP/1.1。部分校园网/企业代理对 HTTP/2 支持有问题，会报 `PROTOCOL_ERROR`。
- **IPv6**：尽量给域名配 AAAA。教育网存在纯 IPv6 出口的场景。
- **CORS**：如果未来有网页端调用，加 `Access-Control-Allow-Origin: *`。

### 3.5 千万不要做的事

> **不要开 Referer 防盗链。**
> `curl` 请求不带 Referer，一旦开启白名单，所有脚本安装会直接 403。
> 需要防刷就用「用量封顶 + 告警 + 限速」，不要用 Referer。

---

## 4. 对象存储目录规范

```
/dist/linkseedai/
├── install.sh                      引导脚本（macOS / Linux）
├── install.ps1                     引导脚本（Windows）
├── latest.json                     当前稳定版清单
├── latest.json.minisig             清单签名（未启用）
├── keys/
│   └── linkseed.pub                minisign 公钥（未启用）
└── versions/
    └── v0.1.1/
        ├── darwin-arm64.json       单平台清单（供脚本解析）
        ├── darwin-amd64.json
        ├── linux-amd64.json
        ├── windows-amd64.json
        ├── skills.json             技能包清单
        ├── checksums.txt
        ├── linkseed-darwin-arm64.tar.gz
        ├── linkseed-darwin-amd64.tar.gz
        ├── linkseed-linux-amd64.tar.gz
        ├── linkseed-windows-amd64.zip
        └── skills.tar.gz
```

把清单拆成「单平台 / 技能包」两个独立小文件，是为了让安装脚本用 `sed` 就能解析，**不必依赖 jq 或 python3**（老师机器上不一定有）。

`v0.1.1` 实际发布 macOS 双架构，版本目录含 7 个文件：

```
v0.1.1/
├── darwin-arm64.json
├── darwin-amd64.json
├── skills.json
├── checksums.txt
├── linkseed-0.1.1-darwin-arm64.tar.gz
├── linkseed-0.1.1-darwin-amd64.tar.gz
└── skills.tar.gz
```

Linux、Windows 清单在对应产物就绪后加入同一版本目录。不要上传指向空文件的清单，安装器会返回 404。

---

## 5. 产物规范

### 5.1 命名

```
linkseed-<version>-<os>-<arch>.tar.gz
```

- `os`：`darwin` | `linux` | `windows`
- `arch`：`arm64` | `amd64`
- 包内只放一个可执行文件 `linkseed` 和 `LICENSE`，不要套一层目录。

**必须同时提供 `darwin-arm64` 和 `darwin-amd64`**，Intel Mac 存量仍然不少。

### 5.2 校验与签名

`checksums.txt` 用 GNU 格式，保证 `shasum -a 256 -c` 可直接用：

```
f5cf2958...  linkseed-0.1.1-darwin-arm64.tar.gz
```

安装器只校验 sha256。签名属预留能力，当前未实现：

| 项 | 状态 |
| --- | --- |
| 清单签名 `latest.json.minisig` | 未生成 |
| 公钥上传 `/keys/linkseed.pub` | 未上传 |
| 安装器验签 | 无此逻辑 |

启用时执行：

```bash
minisign -Sm latest.json -s ~/.minisign/linkseed.key
# 产出 latest.json.minisig
```

公钥指纹要**硬编码进安装脚本**。这样即使 CDN 被劫持换了清单，签名也对不上。

### 5.3 平台签名

| 平台 | 要求 | 说明 |
| --- | --- | --- |
| macOS | Developer ID Application 签名 | 未签名二进制在 Apple Silicon 上可能被直接拒绝执行 |
| macOS | 公证（notarize） | 通过 `curl` 下载不带 quarantine，通常可直接运行；但用户若用浏览器下载再解压就会被 Gatekeeper 拦，公证能兜住 |
| Windows | Authenticode（可选） | 减少 SmartScreen「未知发布者」警告 |

### 5.4 技能包

`skills.tar.gz` 顶层直接放三个目录，解压即用：

```
linkseed/
linkseed-student-growth-report/
linkseed-class-diagnosis-report/
```

复用现有 `install/package-skills.sh` 的排除规则：`__pycache__`、`*.pyc`、`.DS_Store`。

---

## 6. latest.json 规范

```json
{
  "schema": 1,
  "channel": "stable",
  "version": "0.1.1",
  "released_at": "2026-12-02T12:00:00Z",
  "base_url": "https://linkseedcdn.lessonian.com/dist/linkseedai/versions/v0.1.1/",
  "min_bootstrap": "1.0.0"
}
```

单平台清单 `darwin-arm64.json`：

```json
{
  "file": "linkseed-darwin-arm64.tar.gz",
  "sha256": "f5cf2958cbae9d969e01a8ddabcb149248976bc65cea846df58cac94292647c0",
  "size": 11769418
}
```

技能包清单 `skills.json`（结构同上，安装脚本用同样的解析逻辑）：

```json
{
  "file": "skills.tar.gz",
  "sha256": "3f2a…",
  "size": 1048576
}
```

### 发布与回滚

- **发布**：先上传 `versions/v0.1.1/` 全部产物并校验通过，**最后**才覆盖 `latest.json`。顺序反了会出现清单指向不存在文件的窗口期。
- **回滚**：把 `latest.json` 指回旧版本，刷新 CDN，60 秒内生效，产物不用动。
- **灰度**：内测群用 `LINKSEED_VERSION=0.1.1` 指定版本安装；稳定后再改 `latest.json`。不建议在 CDN 层做按比例分流，脚本侧一个环境变量足够。

---

## 7. 安装脚本规范

### 7.1 执行流程

```
1  解析环境变量与参数
2  探测平台（uname -s / uname -m）
3  按顺序尝试源，取 latest.json
4  从 latest.json 读 version 字段，读不到则换下一个源
5  取单平台清单，下载产物到临时目录
6  校验 sha256，失败则换下一个源重试
7  写入 ~/.local/bin/linkseed（先写 .tmp 再 mv，保证原子性）
8  安装技能到 ~/.workbuddy/skills/（先备份旧目录，失败回滚）
9  检查 PATH，打印后续步骤
```

### 7.2 环境变量

| 变量 | 用途 |
| --- | --- |
| `LINKSEED_BASE_URL` | 覆盖主源，供企业内网镜像使用 |
| `LINKSEED_VERSION` | 锁定版本，用于灰度与回滚 |
| `LINKSEED_SKILLS_DIR` | 覆盖技能安装目录 |
| `LINKSEED_NO_SKILLS=1` | 只装 CLI，不动技能 |
| `HTTPS_PROXY` | 透传系统代理，不要覆盖 |

### 7.3 必须做到的细节

- **幂等**：重复执行结果一致；已是最新版直接跳过下载并提示。
- **卸载**：支持 `--uninstall`，删除二进制与技能目录，先确认再删。
- **临时文件**：`trap 'rm -rf "$TMP"' EXIT`，失败不留垃圾。
- **原子替换**：技能目录先 `mv` 成 `.bak`，新目录解压成功再删除备份；解压失败则回滚。
- **降级重试**：HTTP/2 失败后用 `--http1.1` 再试一次。
- **错误文案**要具体，例如：
  `下载失败：linkseedcdn.lessonian.com/dist/linkseedai/versions/v0.1.1/linkseed-darwin-arm64.tar.gz（HTTP 503）。已自动切换备源，若仍失败请检查网络或联系管理员。`

---

## 8. 当前实现

### 8.1 `cli.json`

连接器初始化只装 CLI，不重复写技能目录（技能由连接器包自带）：

```json
"init": {
  "darwin": "curl -fsSL https://linkseedcdn.lessonian.com/dist/linkseedai/install.sh | LINKSEED_NO_SKILLS=1 bash",
  "linux":  "curl -fsSL https://linkseedcdn.lessonian.com/dist/linkseedai/install.sh | LINKSEED_NO_SKILLS=1 bash",
  "win32":  "powershell -NoProfile -Command \"$env:LINKSEED_NO_SKILLS='1'; irm https://linkseedcdn.lessonian.com/dist/linkseedai/install.ps1 | iex\""
}
```

### 8.2 `install/install-workbuddy.sh`

- 默认 `LINKSEED_BASE_URL=https://linkseedcdn.lessonian.com/dist/linkseedai`，可用 `LINKSEED_FALLBACK_URL` 加备源。
- 先拉 `latest.json` 取版本，再按平台取 `versions/v{版本}/{平台}.json`。
- sha256 校验通过后，先写 `.tmp` 再 `mv`，原子替换二进制。
- 技能优先用仓库内目录（开发态），否则下载 `skills.tar.gz`；旧目录改名 `.bak`，失败回滚。
- 不接触密码，只打印登录命令。
- 支持 `--uninstall`。

### 8.3 `install/install-workbuddy.ps1`

- 行为与 macOS 版对齐，装到 `%USERPROFILE%\.local\bin`，写入**用户** PATH（不碰系统 PATH）。
- CLI 用 `Expand-Archive` 解 zip；技能用系统自带 `tar`（Windows 10 1803+）。

### 8.4 文档与技能说明

- `README.md`：安装命令、方式四均指向 CDN。
- `skills/linkseed/SKILL.md`、`skills/linkseed/references/upstream-readme.md`：安装命令同步。
- 仓库内已不含任何 `raw.githubusercontent.com` 安装地址（历史对比表除外）。

---

## 9. 技能分发：建议收敛到 CLI 子命令

当前技能靠安装脚本单独下载，多一个失败点。建议 CLI 增加：

```bash
linkseed skills install     # 从 {base_url}/skills.tar.gz 安装
linkseed skills update      # 检查并更新
linkseed skills list
```

这样安装脚本只需要：装 CLI → 调 `linkseed skills install`。技能更新也不必重装 CLI。

在 CLI 支持之前，脚本里直接下 `skills.tar.gz` 即可，本文档附录脚本已包含该逻辑。

---

## 10. CI 流水线

触发：推送 `v*` tag。

| 步骤 | 要点 |
| --- | --- |
| 1. 构建 | macOS runner 出 darwin 双架构，Linux runner 出 linux，Windows runner 出 windows |
| 2. 签名 | macOS `codesign` + `notarytool`；Windows 可选 `signtool` |
| 3. 校验 | 解包后执行 `linkseed --version` 冒烟 |
| 4. 生成 | `checksums.txt`、各平台 json、`latest.json` |
| 5. 上传 | **先** `versions/vX.Y.Z/*`，**后** `latest.json` |
| 6. 刷新 | 只刷新 `/dist/linkseedai/latest.json`、`install.sh`、`install.ps1`；`versions/*` 不刷 |
| 7. 回验 | 从公网域名重新下载一遍，比对 sha256 |

第 7 步不要省。曾经出现过上传成功但 CDN 回源 404 的情况，只有从公网拉一遍才能发现。

---

## 11. 验收测试矩阵

| 维度 | 用例 | 通过标准 |
| --- | --- | --- |
| 运营商 | 电信 / 联通 / 移动 | 各 3 台，成功率 100% |
| 特殊网络 | 教育网、纯 IPv6、企业 HTTP 代理 | 能完成安装，或在代理下明确提示 |
| macOS | Apple Silicon / Intel | 双架构包均可执行 |
| Windows | Win10 22H2 / Win11 | PowerShell 5.1 与 7 均可 |
| 全新机器 | 无 git、无 Homebrew、无 python3 | 安装成功 |
| 重复安装 | 连跑两次 | 第二次幂等，不重复下载 |
| 弱网 | 限速 1 Mbps + 中途断网 | 自动续传或重试后成功 |
| 磁盘 | `$HOME` 只读 | 报错可读，不产生半成品 |
| 卸载 | `--uninstall` | 二进制与技能目录均清除 |

命令层面至少覆盖两种：

```bash
# 方式一：直接执行
curl -fsSL https://linkseedcdn.lessonian.com/dist/linkseedai/install.sh | bash

# 方式二：先下载再执行（推荐写进文档，用户更放心）
curl -fsSL https://linkseedcdn.lessonian.com/dist/linkseedai/install.sh -o install.sh
sh install.sh
```

---

## 12. 上线 Checklist

- [ ] `linkseedcdn.lessonian.com` 备案通过，CNAME 指向 CDN，路径前缀 `/dist/linkseedai` 已在 CDN 规则中生效
- [ ] Bucket 私有读，CDN 回源鉴权配置完成
- [ ] 缓存规则按第 3.3 节配置，`latest.json` 已单独设短缓存
- [ ] Range 透传、HTTPS 强制、HTTP/1.1 回退均开启
- [ ] Referer 防盗链确认**关闭**
- [ ] `v0.1.1` 的 macOS 双架构产物上传完成，`checksums.txt` 校验通过
- [ ] Linux、Windows 产物补齐后加入同一版本目录
- [ ] （可选）`latest.json` 签名完成，公钥指纹写入脚本
- [ ] `cli.json` 三条 `init` 命令已切换到 CDN 域名
- [ ] `install-workbuddy.sh` / `.ps1` 已改造并自测
- [ ] README 安装说明更新
- [ ] 三运营商各 3 台真机验收通过
- [ ] 监控与用量告警上线
- [ ] 保留 GitHub 源 30 天作为兜底，之后再评估下线

---

## 13. 常见坑

1. **开了 Referer 防盗链** → `curl` 403，全军覆没。
2. **`latest.json` 缓存设太长** → 发布了，用户还装到旧版。
3. **CDN 未透传 Range** → 断点续传失效，弱网必挂。
4. **HTTP/2 被中间设备打断** → 报 `PROTOCOL_ERROR`，需降级 1.1 重试。
5. **用 OSS 默认域名长期分发** → 限速、无加速、随时可能被限制。
6. **`curl` 没加 `--fail`** → 404 的 HTML 被当成脚本执行，报错莫名其妙。
7. **`set -e` 不管管道** → 必须 `set -o pipefail`，否则 `curl | tar` 失败不中断。
8. **覆盖安装不备份技能目录** → 用户自己改过的技能被清空。
9. **只发 arm64 包** → Intel Mac 直接失败。
10. **路径不加引号** → 用户名带空格或中文时目录错乱。
11. **先更新 `latest.json` 后传产物** → 出现指向 404 的窗口期。
12. **版本目录被覆盖** → 永久缓存被污染，用户拿到新旧混合的文件。

---

## 附录 A：安装脚本

完整实现已在仓库内，本规范以代码为准：

- macOS / Linux：`install/install-workbuddy.sh`
- Windows：`install/install-workbuddy.ps1`

两个脚本行为一致：

| 行为 | 实现方式 |
| --- | --- |
| 取版本 | 先拉 `latest.json`，或读 `LINKSEED_VERSION` |
| 多源回退 | `LINKSEED_BASE_URL` → `LINKSEED_FALLBACK_URL` |
| 选产物 | 读 `versions/v{版本}/{平台}.json` |
| 下载 | curl `--retry 3`，失败降级 `--http1.1` 重试 |
| 校验 | sha256 与清单比对，不一致直接失败 |
| 装 CLI | 先写 `.tmp` 再 `mv`，保证原子替换 |
| 装技能 | 旧目录先改名 `.bak`，成功后删除；失败回滚 |
| 登录 | 不处理密码，只打印终端命令 |

本地开发可直接跑：

```bash
bash install/install-workbuddy.sh            # 自动使用仓库内的技能目录
SKIP_CLI=1 bash install/install-workbuddy.sh
bash install/install-workbuddy.sh --uninstall
```

---

## 附录 B：发布命令

发布已由 `install/publish.sh` 实现。日常发布执行：

```bash
bash install/publish.sh              # 打包、上传、刷 CDN、验收
bash install/publish.sh --build-only # 只出产物
bash install/publish.sh --dry-run    # 只打印动作
```

以下为等价手工命令，用于排查或改造 CI。

```bash
VERSION=0.1.1
BASE="https://linkseedcdn.lessonian.com/dist/linkseedai"
BUCKET="oss://linkseedoss/dist/linkseedai"
OUT="dist/versions/v${VERSION}"
PLATFORMS="darwin-arm64"
CLI_SRC="/Users/zhouzhou/dev/linkseed-api/dist/cli-release"

# 1. 连接器包与单个技能 ZIP
bash install/package-skills.sh

# 2. 技能包
mkdir -p "$OUT"
tar -czf "$OUT/skills.tar.gz" -C skills \
  linkseed linkseed-student-growth-report linkseed-class-diagnosis-report

# 3. 平台清单
for p in $PLATFORMS; do
  case "$p" in
    windows-*) f="linkseed-${VERSION}-${p}.zip" ;;
    *)         f="linkseed-${VERSION}-${p}.tar.gz" ;;
  esac
  cp "${CLI_SRC}/${f}" "$OUT/$f"
  printf '{"file":"%s","sha256":"%s","size":%s}\n' \
    "$f" "$(shasum -a 256 "$OUT/$f" | cut -d' ' -f1)" \
    "$(stat -f%z "$OUT/$f")" > "$OUT/${p}.json"
done

# 4. 技能清单与总校验
printf '{"file":"skills.tar.gz","sha256":"%s","size":%s}\n' \
  "$(shasum -a 256 "$OUT/skills.tar.gz" | cut -d' ' -f1)" \
  "$(stat -f%z "$OUT/skills.tar.gz")" > "$OUT/skills.json"

( cd "$OUT" && shasum -a 256 *.tar.gz *.zip > checksums.txt )

# 5. 版本清单
cat > dist/latest.json <<EOF
{"schema":1,"channel":"stable","version":"${VERSION}",
 "released_at":"$(date -u +%Y-%m-%dT%H:%M:%SZ)",
 "base_url":"${BASE}/versions/v${VERSION}/"}
EOF

# 6. 上传：先产物，后脚本，最后清单
ossutil cp -r "$OUT/" "${BUCKET}/versions/v${VERSION}/" --region cn-shanghai
ossutil cp install/install-workbuddy.sh  "${BUCKET}/install.sh"  --region cn-shanghai
ossutil cp install/install-workbuddy.ps1 "${BUCKET}/install.ps1" --region cn-shanghai
ossutil cp dist/latest.json "${BUCKET}/latest.json" --region cn-shanghai

# 7. 刷新入口缓存
for k in latest.json install.sh install.ps1; do
  aliyun cdn RefreshObjectCaches --ObjectPath "${BASE}/${k}" --ObjectType File
done
```

> `publish.sh` 在上传后逐个下载比对 sha256，手工命令没有这一步，执行后需自行校验。
> 签名未启用。`publish.sh` 不生成也不上传 `.minisig` 文件。
