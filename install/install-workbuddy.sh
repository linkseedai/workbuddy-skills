#!/usr/bin/env bash
# One-command WorkBuddy setup for teachers (macOS / Linux).
#
#   1) Install / refresh LinkSeed CLI from the CDN
#   2) Install LinkSeed skills into ~/.workbuddy/skills/
#
# Usage:
#   curl -fsSL https://linkseedcdn.lessonian.com/dist/linkseedai/install.sh | bash
#   curl -fsSL https://linkseedcdn.lessonian.com/dist/linkseedai/install.sh -o install.sh
#   bash install.sh
#   bash install.sh --uninstall
#
# Optional env:
#   LINKSEED_BASE_URL      覆盖主源（企业内网镜像）
#   LINKSEED_FALLBACK_URL  备用源
#   LINKSEED_VERSION       锁定版本，默认取 latest.json
#   LINKSEED_BIN_DIR       二进制目录，默认 ~/.local/bin
#   DEST_DIR               技能目录，默认 ~/.workbuddy/skills
#   SKILLS_LOCAL_DIR       本地技能仓库（开发用）
#   LINKSEED_NO_SKILLS=1   只装 CLI
#   SKIP_CLI=1             只装技能
set -euo pipefail

DEFAULT_BASE="https://linkseedcdn.lessonian.com/dist/linkseedai"
BASE_URL="${LINKSEED_BASE_URL:-$DEFAULT_BASE}"
FALLBACK_URL="${LINKSEED_FALLBACK_URL:-}"
DEST_BIN="${LINKSEED_BIN_DIR:-${HOME}/.local/bin}"
DEST_DIR="${DEST_DIR:-${HOME}/.workbuddy/skills}"
WANT_VERSION="${LINKSEED_VERSION:-}"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

SKILLS=(
  "linkseed-student-growth-report"
  "linkseed-class-diagnosis-report"
)
CONNECTOR_SKILL_NAME="linkseed"

say()  { printf '%s\n' "$*"; }
warn() { printf '! %s\n' "$*" >&2; }
die()  { printf '\n安装失败：%s\n' "$*" >&2; exit 1; }

need_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "缺少命令：$1"
}

# 先走默认 HTTP 版本，失败再降级 HTTP/1.1（部分校园网 / 企业代理会打断 HTTP/2）
http_get() {
  local url="$1" out="$2"
  curl -fSL --connect-timeout 10 --max-time 300 \
       --retry 3 --retry-delay 2 "$url" -o "$out" 2>/dev/null && return 0
  warn "重试（HTTP/1.1）：$url"
  curl -fSL --http1.1 --connect-timeout 10 --max-time 300 \
       --retry 2 --retry-delay 1 "$url" -o "$out"
}

# 从扁平 JSON 取字符串字段，避免依赖 jq / python3
json_str() {
  sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" "$2" | head -1
}

sha256_of() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    die "缺少 shasum / sha256sum，无法校验下载文件。"
  fi
}

detect_platform() {
  case "$(uname -s)" in
    Darwin) OS=darwin ;;
    Linux)  OS=linux ;;
    *) die "暂不支持的系统：$(uname -s)。Windows 请使用 install.ps1。" ;;
  esac
  case "$(uname -m)" in
    arm64|aarch64) ARCH=arm64 ;;
    x86_64|amd64)  ARCH=amd64 ;;
    *) die "暂不支持的架构：$(uname -m)" ;;
  esac
  PLATFORM="${OS}-${ARCH}"
}

# 依次尝试主源与备源，成功时输出可用 base（去掉末尾斜杠）
resolve_base() {
  local base
  for base in "$BASE_URL" "$FALLBACK_URL"; do
    [ -n "$base" ] || continue
    base="${base%/}"
    if http_get "${base}/latest.json" "${TMP}/latest.json" >/dev/null 2>&1; then
      printf '%s' "$base"
      return 0
    fi
    warn "源不可用，尝试下一个：${base}"
  done
  return 1
}

install_cli() {
  local base="$1"
  local vbase="${base}/versions/v${VERSION}"

  say "[1/2] 安装 LinkSeed CLI（${PLATFORM}）…"

  if ! http_get "${vbase}/${PLATFORM}.json" "${TMP}/platform.json"; then
    die "找不到平台清单：${vbase}/${PLATFORM}.json（v${VERSION} 可能未发布 ${PLATFORM} 包）"
  fi

  local file sha
  file="$(json_str file "${TMP}/platform.json")"
  sha="$(json_str sha256 "${TMP}/platform.json")"
  [ -n "$file" ] && [ -n "$sha" ] || die "平台清单格式不正确：${vbase}/${PLATFORM}.json"

  say "      下载 ${file}"
  http_get "${vbase}/${file}" "${TMP}/cli.pkg" || die "下载失败：${vbase}/${file}"

  local actual
  actual="$(sha256_of "${TMP}/cli.pkg")"
  [ "$actual" = "$sha" ] || die "校验失败：${file} 的 sha256 不匹配。请重试；若持续失败请联系管理员。"

  mkdir -p "${TMP}/cli" "${DEST_BIN}"
  tar -xzf "${TMP}/cli.pkg" -C "${TMP}/cli"
  [ -f "${TMP}/cli/linkseed" ] || die "安装包内容异常：缺少 linkseed"

  cp "${TMP}/cli/linkseed" "${DEST_BIN}/.linkseed.$$.tmp"
  chmod 755 "${DEST_BIN}/.linkseed.$$.tmp"
  mv -f "${DEST_BIN}/.linkseed.$$.tmp" "${DEST_BIN}/linkseed"

  say "      ✓ ${DEST_BIN}/linkseed"
}

# 本地开发时可直接用仓库里的技能目录，省一次下载
local_skills_root() {
  local root
  if [ -n "${SKILLS_LOCAL_DIR:-}" ]; then
    root="${SKILLS_LOCAL_DIR}"
  else
    local script_dir
    script_dir="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)" || return 1
    root="$(cd "${script_dir}/.." 2>/dev/null && pwd)" || return 1
  fi
  [ -f "${root}/linkseed-student-growth-report/SKILL.md" ] || return 1
  [ -f "${root}/skills/linkseed/SKILL.md" ] || return 1
  printf '%s' "${root}"
}

# 原子替换目录，失败回滚旧版本
replace_dir() {
  local src="$1" dst="$2"
  local bak="${dst}.bak.$$"

  rm -rf "$bak"
  if [ -e "$dst" ]; then
    mv "$dst" "$bak"
  fi

  if cp -R "$src" "$dst"; then
    rm -rf "$bak"
  else
    rm -rf "$dst"
    if [ -e "$bak" ]; then
      mv "$bak" "$dst"
    fi
    die "写入失败：${dst}"
  fi
}

install_skills() {
  local base="$1"
  say "[2/2] 安装 WorkBuddy 技能到 ${DEST_DIR} …"
  mkdir -p "${DEST_DIR}"

  local src_root=""
  if src_root="$(local_skills_root)"; then
    say "      使用本地技能目录：${src_root}"
  else
    local vbase="${base}/versions/v${VERSION}"

    if ! http_get "${vbase}/skills.json" "${TMP}/skills.json"; then
      die "找不到技能清单：${vbase}/skills.json"
    fi
    local file sha
    file="$(json_str file "${TMP}/skills.json")"
    sha="$(json_str sha256 "${TMP}/skills.json")"
    [ -n "$file" ] && [ -n "$sha" ] || die "技能清单格式不正确：${vbase}/skills.json"

    say "      下载 ${file}"
    http_get "${vbase}/${file}" "${TMP}/skills.pkg" || die "下载失败：${vbase}/${file}"

    local actual
    actual="$(sha256_of "${TMP}/skills.pkg")"
    [ "$actual" = "$sha" ] || die "校验失败：${file} 的 sha256 不匹配"

    mkdir -p "${TMP}/skills"
    tar -xzf "${TMP}/skills.pkg" -C "${TMP}/skills"
    src_root="${TMP}/skills"
  fi

  local name
  for name in "${SKILLS[@]}" "${CONNECTOR_SKILL_NAME}"; do
    local source_dir="${src_root}/${name}"
    if [ "$name" = "$CONNECTOR_SKILL_NAME" ] && [ -d "${src_root}/skills/${name}" ]; then
      source_dir="${src_root}/skills/${name}"
    fi
    [ -d "$source_dir" ] || die "技能包中缺少 ${name}"
    replace_dir "$source_dir" "${DEST_DIR}/${name}"
    say "      ✓ ${name}"
  done
  # Retire the old separate entry only after both replacements succeeded; preserve user files.
  local legacy_path="${DEST_DIR}/linkseed-team-learning-report"
  if [ -d "$legacy_path" ]; then
    local backup_root="$(dirname "$DEST_DIR")/.linkseed-retired-skills"
    mkdir -p "$backup_root"
    local backup_path
    backup_path="$(mktemp -d "$backup_root/team.XXXXXX")"
    mv "$legacy_path" "$backup_path/skill"
    say "      已归档旧独立team入口：$backup_path/skill"
  fi
}

print_next() {
  cat <<EOF

安装完成（LinkSeed 教师学情套件）
  - LinkSeed CLI
  - ${SKILLS[*]}
  - ${CONNECTOR_SKILL_NAME}（连接器技能）

下一步：
  1) 完全退出并重新打开 WorkBuddy（或新开对话），让技能被重新扫描
  2) 在本机终端登录（不要把密码写进聊天）：
       linkseed auth login --base-url https://linkseedapi.lessonian.com --username <账号>
  3) 验证：
       linkseed auth whoami --json
  4) 在 WorkBuddy 里试一句：
       「给学生 8 生成近一个月的数学学习成长报告」
       「给班级 1 生成脱敏版班级学情诊断报告和讲评提纲」

EOF

  case ":${PATH}:" in
    *":${DEST_BIN}:"*) ;;
    *)
      warn "请把 ${DEST_BIN} 加入 PATH 后重开终端："
      say  "  export PATH=\"${DEST_BIN}:\$PATH\""
      ;;
  esac
}

uninstall() {
  say "== 卸载 LinkSeed =="
  local name
  for name in "${SKILLS[@]}" "${CONNECTOR_SKILL_NAME}"; do
    if [ -d "${DEST_DIR}/${name}" ]; then
      rm -rf "${DEST_DIR:?}/${name}"
      say "  ✓ 移除 ${DEST_DIR}/${name}"
    fi
  done
  if [ -f "${DEST_BIN}/linkseed" ]; then
    rm -f "${DEST_BIN:?}/linkseed"
    say "  ✓ 移除 ${DEST_BIN}/linkseed"
  fi
  say "  完成。如需彻底清理，可手动删除 ${DEST_BIN}"
}

main() {
  if [ "${1:-}" = "--uninstall" ]; then
    uninstall
    return 0
  fi

  need_cmd curl
  detect_platform

  say "=== LinkSeed × WorkBuddy 一键安装 ==="
  say "平台：${PLATFORM}"

  local base
  base="$(resolve_base)" || die "所有下载源均不可用。请检查网络，或设置 LINKSEED_BASE_URL 指向可用镜像。"
  say "源：${base}"

  VERSION="${WANT_VERSION:-$(json_str version "${TMP}/latest.json")}"
  [ -n "${VERSION}" ] || die "无法从 latest.json 读取版本号"
  say "版本：v${VERSION}"

  if [ "${SKIP_CLI:-0}" = "1" ]; then
    say "[1/2] 跳过 CLI 安装（SKIP_CLI=1）"
  else
    install_cli "${base}"
  fi

  if [ "${LINKSEED_NO_SKILLS:-0}" = "1" ]; then
    say "[2/2] 跳过技能安装（LINKSEED_NO_SKILLS=1）"
  else
    install_skills "${base}"
  fi

  print_next
}

main "$@"
