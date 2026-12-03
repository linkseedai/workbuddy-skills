#!/usr/bin/env bash
# 发布 LinkSeed 分发包到阿里云 OSS + CDN。
#
# 用法：
#   bash install/publish.sh              # 完整发布
#   bash install/publish.sh --build-only # 只生成产物，不上传
#   bash install/publish.sh --dry-run    # 上传前打印动作，不写对象
#
# 环境变量：
#   BUCKET      默认 linkseedoss
#   REGION      默认 cn-shanghai
#   VERSION     默认读 linkseed-api/cli/pyproject.toml
#   PLATFORMS   默认 darwin-arm64 darwin-amd64（当前只发 macOS 双架构）
#   CLI_SRC     CLI 产物目录
#   BASE_URL    分发入口，用于生成清单与刷新 CDN
#   PREFIX      OSS 前缀，默认 dist/linkseedai
#   FORCE=1     允许覆盖已发布的同名版本（默认拒绝）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUCKET="${BUCKET:-linkseedoss}"
REGION="${REGION:-cn-shanghai}"
BASE_URL="${BASE_URL:-https://linkseedcdn.lessonian.com/dist/linkseedai}"
PREFIX="${PREFIX:-dist/linkseedai}"
PLATFORMS="${PLATFORMS:-darwin-arm64 darwin-amd64}"
CLI_SRC="${CLI_SRC:-/Users/zhouzhou/dev/linkseed-api/dist/cli-release}"
CLI_VERSION_FILE="${CLI_VERSION_FILE:-/Users/zhouzhou/dev/linkseed-api/cli/pyproject.toml}"

MODE=full
case "${1:-}" in
  --build-only) MODE=build ;;
  --dry-run)    MODE=dryrun ;;
  --help|-h)    sed -n '2,20p' "$0"; exit 0 ;;
  "")           ;;
  *)            printf '未知参数：%s\n' "$1" >&2; exit 2 ;;
esac

SKILLS=(linkseed-student-growth-report linkseed-class-diagnosis-report linkseed-team-learning-report)
CONNECTOR_SKILL=linkseed

# 技能包用固定时间戳打包。同一内容必须产出同一 sha256，否则重发会漂移。
pack_skills() {
  STAGE_DIR="$1" TAR_OUT="$2" python3 - <<'PY'
import gzip, io, os, tarfile

stage = os.environ["STAGE_DIR"]
out = os.environ["TAR_OUT"]
mtime = int(os.environ.get("SOURCE_DATE_EPOCH", "315532800"))  # 1980-01-01

rels = []
for root, dirs, files in os.walk(stage):
    dirs.sort()
    files.sort()
    rels.extend(os.path.relpath(os.path.join(root, n), stage) for n in dirs + files)
rels.sort()

buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tf:
    for rel in rels:
        path = os.path.join(stage, rel)
        info = tf.gettarinfo(path, arcname="./" + rel)
        info.mtime = mtime
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        if info.isreg():
            with open(path, "rb") as fh:
                tf.addfile(info, fh)
        else:
            tf.addfile(info)

with open(out, "wb") as raw:
    with gzip.GzipFile(filename="", mode="wb", compresslevel=9, mtime=0, fileobj=raw) as gz:
        gz.write(buf.getvalue())
PY
}

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s ==\n' "$*"; }
die()  { printf '\n发布中止：%s\n' "$*" >&2; exit 1; }

# 元数据策略。版本目录永久不可变；入口文件短缓存，便于回滚。
cache_for() {
  case "$1" in
    versions/*) printf 'public, max-age=31536000, immutable' ;;
    latest.json) printf 'public, max-age=60' ;;
    *) printf 'public, max-age=300' ;;
  esac
}

type_for() {
  case "$1" in
    *.json|*.sh|*.ps1|*.txt) printf 'text/plain; charset=utf-8' ;;
    *.tar.gz) printf 'application/gzip' ;;
    *) printf 'application/octet-stream' ;;
  esac
}

detect_version() {
  [ -n "${VERSION:-}" ] && return 0
  [ -f "$CLI_VERSION_FILE" ] || die "找不到版本号来源：$CLI_VERSION_FILE。请设置 VERSION。"
  VERSION="$(sed -n 's/^version[[:space:]]*=[[:space:]]*"\(.*\)"/\1/p' "$CLI_VERSION_FILE" | head -1)"
  [ -n "$VERSION" ] || die "无法从 $CLI_VERSION_FILE 读取版本号。请设置 VERSION。"
}

step "准备"
detect_version
OUT="${ROOT}/dist/versions/v${VERSION}"
say "版本      ${VERSION}"
say "平台      ${PLATFORMS}"
say "bucket    ${BUCKET} (${REGION})"
say "前缀      ${PREFIX}"
say "产物目录  ${OUT}"

rm -rf "$OUT"
mkdir -p "$OUT"

# 1. 技能包。根目录必须含 4 个技能目录，安装脚本按目录名解压。
#    连接器技能在仓库里是 skills/linkseed，包内必须落到根 linkseed。
step "打技能包"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

[ -f "${ROOT}/skills/${CONNECTOR_SKILL}/SKILL.md" ] || die "缺少 skills/${CONNECTOR_SKILL}/SKILL.md"
cp -R "${ROOT}/skills/${CONNECTOR_SKILL}" "${STAGE}/${CONNECTOR_SKILL}"
for s in "${SKILLS[@]}"; do
  [ -f "${ROOT}/${s}/SKILL.md" ] || die "缺少 ${s}/SKILL.md"
  cp -R "${ROOT}/${s}" "${STAGE}/${s}"
done

find "$STAGE" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
find "$STAGE" -name '.DS_Store' -delete 2>/dev/null || true
find "$STAGE" -name '*.pyc' -delete 2>/dev/null || true

pack_skills "$STAGE" "${OUT}/skills.tar.gz"
say "  skills.tar.gz  $(du -h "${OUT}/skills.tar.gz" | cut -f1)  sha256 $(shasum -a 256 "${OUT}/skills.tar.gz" | cut -c1-12)…"
say "  包内顶层：$(tar -tzf "${OUT}/skills.tar.gz" | awk -F/ '{print $2}' | sort -u | tr '\n' ' ')"

# 2. CLI 包。按平台逐个校验存在性。
step "收集 CLI 包"
MISSING=()
for p in $PLATFORMS; do
  case "$p" in
    windows-*) f="linkseed-${VERSION}-${p}.zip" ;;
    *)         f="linkseed-${VERSION}-${p}.tar.gz" ;;
  esac
  if [ -f "${CLI_SRC}/${f}" ]; then
    cp "${CLI_SRC}/${f}" "${OUT}/${f}"
    say "  ✓ ${f}  $(du -h "${OUT}/${f}" | cut -f1)"
  else
    MISSING+=("${f}")
  fi
done
[ ${#MISSING[@]} -eq 0 ] || die "缺少 CLI 包：${MISSING[*]}。在 ${CLI_SRC} 生成后重试。"

# 3. 清单。扁平 JSON，安装脚本用 sed 解析。
step "生成清单"
for p in $PLATFORMS; do
  case "$p" in
    windows-*) f="linkseed-${VERSION}-${p}.zip" ;;
    *)         f="linkseed-${VERSION}-${p}.tar.gz" ;;
  esac
  printf '{"file":"%s","sha256":"%s","size":%s}\n' \
    "$f" "$(shasum -a 256 "${OUT}/${f}" | cut -d' ' -f1)" \
    "$(stat -f%z "${OUT}/${f}")" > "${OUT}/${p}.json"
  say "  ✓ ${p}.json"
done

printf '{"file":"skills.tar.gz","sha256":"%s","size":%s}\n' \
  "$(shasum -a 256 "${OUT}/skills.tar.gz" | cut -d' ' -f1)" \
  "$(stat -f%z "${OUT}/skills.tar.gz")" > "${OUT}/skills.json"
say "  ✓ skills.json"

( cd "$OUT" && shasum -a 256 *.tar.gz *.zip 2>/dev/null > checksums.txt ) || true
say "  ✓ checksums.txt"

printf '{"schema":1,"channel":"stable","version":"%s","released_at":"%s","base_url":"%s/versions/v%s/"}\n' \
  "$VERSION" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$BASE_URL" "$VERSION" > "${ROOT}/dist/latest.json"
say "  ✓ latest.json"

# 4. 上传清单。先产物，再入口脚本，最后 latest.json。
PRODUCTS=()
for p in $PLATFORMS; do
  case "$p" in
    windows-*) PRODUCTS+=("${p}.json" "linkseed-${VERSION}-${p}.zip") ;;
    *)         PRODUCTS+=("${p}.json" "linkseed-${VERSION}-${p}.tar.gz") ;;
  esac
done
PRODUCTS+=("skills.json" "skills.tar.gz" "checksums.txt")

ENTRIES=("install.sh" "install.ps1")

if [ "$MODE" = build ]; then
  step "完成"
  say "产物已生成，未上传。"
  find "$OUT" -type f | sed "s|^${ROOT}/|  |"
  exit 0
fi

# 5. 预检。缺凭证时提前失败，避免传到一半。
step "预检"
command -v ossutil >/dev/null || die "缺少 ossutil。"
ossutil ls "oss://${BUCKET}/" --limited-num 1 --region "$REGION" >/dev/null 2>&1 ||
  die "无法访问 oss://${BUCKET}。检查凭证与权限：ossutil config"

DRY=()
[ "$MODE" = dryrun ] && DRY=(--dry-run)

# 版本目录发布后不可变。重复发布会改变 sha256，导致已缓存的清单与包不匹配。
if ossutil stat "oss://${BUCKET}/${PREFIX}/versions/v${VERSION}/checksums.txt" \
     --region "$REGION" >/dev/null 2>&1; then
  if [ "${FORCE:-0}" = "1" ]; then
    say "  ! v${VERSION} 已存在，FORCE=1，将覆盖"
  else
    die "v${VERSION} 已发布。换版本号，或用 FORCE=1 覆盖。"
  fi
fi
say "  ✓ 版本目录可写"

put() {
  local local_path="$1" key="$2"
  say "  → ${key}"
  ossutil cp "$local_path" "oss://${BUCKET}/${PREFIX}/${key}" \
    --force --region "$REGION" \
    --cache-control "$(cache_for "$key")" \
    --content-type "$(type_for "$key")" ${DRY[@]+"${DRY[@]}"} >/dev/null
}

# 6. 上传产物
step "上传产物"
for f in "${PRODUCTS[@]}"; do put "${OUT}/${f}" "versions/v${VERSION}/${f}"; done

# 7. 上传入口脚本
step "上传入口脚本"
put "${ROOT}/install/install-workbuddy.sh"  "install.sh"
put "${ROOT}/install/install-workbuddy.ps1" "install.ps1"

# 8. 最后上传 latest.json。提前上传会造成清单指向空目录的窗口。
step "上传清单"
put "${ROOT}/dist/latest.json" "latest.json"

[ "$MODE" = dryrun ] && { say ""; say "演练结束，未写入对象。"; exit 0; }

# 9. 刷新 CDN。只刷入口三个文件，版本目录靠 immutable 缓存。
#    latest.json 只有 60 秒缓存，边缘节点会自动回源，因此刷新失败不阻断发布。
step "刷新 CDN"
ENTRY_URLS=()
for k in latest.json install.sh install.ps1; do ENTRY_URLS+=("${BASE_URL}/${k}"); done

if command -v aliyun >/dev/null; then
  FAILED=0
  for u in "${ENTRY_URLS[@]}"; do
    if aliyun cdn RefreshObjectCaches --ObjectPath "$u" --ObjectType File >/dev/null 2>&1; then
      say "  ✓ ${u##*/}"
    else
      say "  ! ${u##*/} 未刷新"
      FAILED=$((FAILED + 1))
    fi
  done
  if [ "$FAILED" -gt 0 ] && [ -f "${ROOT}/install/refresh_cdn.py" ]; then
    say "  回退到直连 OpenAPI"
    python3 "${ROOT}/install/refresh_cdn.py" "${ENTRY_URLS[@]}" || say "  ! 回退同样失败"
  fi
elif [ -f "${ROOT}/install/refresh_cdn.py" ]; then
  python3 "${ROOT}/install/refresh_cdn.py" "${ENTRY_URLS[@]}" || say "  ! 刷新失败"
else
  say "  ! 无可用刷新工具，请在控制台手动刷新 3 个入口文件"
fi
say "  说明：latest.json 缓存 60 秒，未刷新也会在 1 分钟内回源。"

# 10. 验收。比对下载内容与本地 sha256。
step "验收"
FAIL=0
for f in "${PRODUCTS[@]}"; do
  local_sha="$(shasum -a 256 "${OUT}/${f}" | cut -d' ' -f1)"
  remote_sha="$(curl -fsSL --max-time 60 "${BASE_URL}/versions/v${VERSION}/${f}" 2>/dev/null | shasum -a 256 | cut -d' ' -f1)"
  if [ "$local_sha" = "$remote_sha" ]; then
    say "  ✓ ${f}"
  else
    say "  ✗ ${f} 不一致（本地 ${local_sha:0:12} / 远端 ${remote_sha:0:12}）"
    FAIL=1
  fi
done

v="$(curl -fsSL --max-time 30 "${BASE_URL}/latest.json" | sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')"
[ "$v" = "$VERSION" ] && say "  ✓ latest.json → v${v}" || { say "  ✗ latest.json 指向 v${v}，期望 v${VERSION}"; FAIL=1; }

step "结果"
if [ "$FAIL" -eq 0 ]; then
  say "发布成功：${BASE_URL}/install.sh"
  say "本机可验证：HOME=\$(mktemp -d) bash <(curl -fsSL ${BASE_URL}/install.sh)"
else
  die "验收失败。CDN 缓存可能尚未刷新，等待 60 秒后重试验收。"
fi
