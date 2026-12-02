#!/usr/bin/env bash
# One-command WorkBuddy setup for teachers:
#   1) Install / refresh LinkSeed CLI
#   2) Install first-wave LinkSeed Skills into ~/.workbuddy/skills/
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/linkseedai/workbuddy-skills/main/install/install-workbuddy.sh | bash
#   # or from a local checkout:
#   bash install/install-workbuddy.sh
#
# Optional env:
#   SKILLS_GIT_URL    Skills repo (default: linkseedai/workbuddy-skills)
#   SKILLS_GIT_REF    Git ref (default: main)
#   SKILLS_LOCAL_DIR  Local skills repo root (skips git clone)
#   SKIP_CLI=1        Skip CLI install
#   DEST_DIR          Override WorkBuddy skills dir
set -euo pipefail

SKILLS_GIT_URL="${SKILLS_GIT_URL:-https://github.com/linkseedai/workbuddy-skills.git}"
SKILLS_GIT_REF="${SKILLS_GIT_REF:-main}"
CLI_INSTALL_URL="${CLI_INSTALL_URL:-https://raw.githubusercontent.com/linkseedai/cli/main/install.sh}"
DEST_DIR="${DEST_DIR:-${HOME}/.workbuddy/skills}"
REPO_ROOT=""
TMP=""

SKILLS=(
  "linkseed-student-growth-report"
  "linkseed-class-diagnosis-report"
)

# Connector skill lives under skills/linkseed/ and is installed as "linkseed".
CONNECTOR_SKILL_SRC="skills/linkseed"
CONNECTOR_SKILL_NAME="linkseed"

say() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

need_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "缺少命令：$1"
}

cleanup() {
  if [ -n "${TMP}" ] && [ -d "${TMP}" ]; then
    rm -rf "${TMP}"
  fi
}
trap cleanup EXIT

install_cli() {
  if [ "${SKIP_CLI:-0}" = "1" ]; then
    say "[1/3] 跳过 LinkSeed CLI 安装（SKIP_CLI=1）"
    return 0
  fi
  say "[1/3] 安装 / 更新 LinkSeed CLI …"
  need_cmd curl
  curl -fsSL "$CLI_INSTALL_URL" | sh
  export PATH="${HOME}/.local/bin:${PATH}"
  if ! command -v linkseed >/dev/null 2>&1; then
    die "linkseed 未出现在 PATH。请把 ~/.local/bin 加入 PATH 后重开终端。"
  fi
  say "      CLI 就绪：$(command -v linkseed)"
}

fetch_skills() {
  if [ -n "${SKILLS_LOCAL_DIR:-}" ]; then
    say "[2/3] 使用本地 Skills 目录：${SKILLS_LOCAL_DIR}"
    REPO_ROOT="${SKILLS_LOCAL_DIR}"
  else
    # Prefer the checkout that contains this script when run from a clone.
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    CANDIDATE_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
    if [ -f "${CANDIDATE_ROOT}/linkseed-student-growth-report/SKILL.md" ] \
      && [ -f "${CANDIDATE_ROOT}/linkseed-class-diagnosis-report/SKILL.md" ]; then
      say "[2/3] 使用当前仓库：${CANDIDATE_ROOT}"
      REPO_ROOT="${CANDIDATE_ROOT}"
    else
      say "[2/3] 拉取 Skills（${SKILLS_GIT_URL}@${SKILLS_GIT_REF}）…"
      need_cmd git
      TMP="$(mktemp -d)"
      if ! git clone --depth 1 --branch "$SKILLS_GIT_REF" "$SKILLS_GIT_URL" "$TMP/repo" 2>/dev/null; then
        git clone --depth 1 "$SKILLS_GIT_URL" "$TMP/repo"
      fi
      REPO_ROOT="$TMP/repo"
    fi
  fi
  for name in "${SKILLS[@]}"; do
    [ -f "$REPO_ROOT/$name/SKILL.md" ] || die "仓库中找不到 skill：$name/SKILL.md"
  done
  [ -f "$REPO_ROOT/$CONNECTOR_SKILL_SRC/SKILL.md" ] || die "仓库中找不到连接器技能：$CONNECTOR_SKILL_SRC/SKILL.md"
}

install_skills() {
  say "[3/3] 安装到 WorkBuddy：$DEST_DIR"
  mkdir -p "$DEST_DIR"
  for name in "${SKILLS[@]}"; do
    rm -rf "${DEST_DIR:?}/$name"
    mkdir -p "$DEST_DIR/$name"
    tar -C "$REPO_ROOT/$name" \
      --exclude='__pycache__' --exclude='.DS_Store' --exclude='*.pyc' \
      -cf - . | tar -C "$DEST_DIR/$name" -xf -
    say "      ✓ $name"
  done
  # Install the connector's skill so the AI knows how to drive the CLI.
  rm -rf "${DEST_DIR:?}/$CONNECTOR_SKILL_NAME"
  mkdir -p "$DEST_DIR/$CONNECTOR_SKILL_NAME"
  tar -C "$REPO_ROOT/$CONNECTOR_SKILL_SRC" \
    --exclude='__pycache__' --exclude='.DS_Store' --exclude='*.pyc' \
    -cf - . | tar -C "$DEST_DIR/$CONNECTOR_SKILL_NAME" -xf -
  say "      ✓ ${CONNECTOR_SKILL_NAME}（连接器技能）"
}

print_next() {
  cat <<EOF

安装完成（WorkBuddy 教师学情套件）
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
}

main() {
  say "=== LinkSeed × WorkBuddy 一键安装 ==="
  install_cli
  fetch_skills
  install_skills
  print_next
}

main "$@"
