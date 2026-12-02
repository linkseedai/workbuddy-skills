# One-command WorkBuddy setup for teachers (Windows).
# Installs LinkSeed CLI + first-wave skills into %USERPROFILE%\.workbuddy\skills\
#
# Usage (PowerShell):
#   irm https://raw.githubusercontent.com/linkseedai/workbuddy-skills/main/install/install-workbuddy.ps1 | iex
#   # or:
#   .\install\install-workbuddy.ps1
#
# Optional env:
#   $env:SKILLS_GIT_URL, $env:SKILLS_GIT_REF, $env:SKILLS_LOCAL_DIR
#   $env:SKIP_CLI=1, $env:DEST_DIR

$ErrorActionPreference = "Stop"

$SkillsGitUrl = if ($env:SKILLS_GIT_URL) { $env:SKILLS_GIT_URL } else { "https://github.com/linkseedai/workbuddy-skills.git" }
$SkillsGitRef = if ($env:SKILLS_GIT_REF) { $env:SKILLS_GIT_REF } else { "main" }
$CliInstallUrl = if ($env:CLI_INSTALL_URL) { $env:CLI_INSTALL_URL } else { "https://raw.githubusercontent.com/linkseedai/cli/main/install.ps1" }
$DestDir = if ($env:DEST_DIR) { $env:DEST_DIR } else { Join-Path $HOME ".workbuddy\skills" }

$Skills = @(
  "linkseed-student-growth-report",
  "linkseed-class-diagnosis-report"
)

$ConnectorSkillSrc = "skills/linkseed"
$ConnectorSkillName = "linkseed"

function Say([string]$Message) { Write-Host $Message }

Say "=== LinkSeed × WorkBuddy 一键安装 ==="

# 1) CLI
if ($env:SKIP_CLI -eq "1") {
  Say "[1/3] 跳过 LinkSeed CLI 安装（SKIP_CLI=1）"
} else {
  Say "[1/3] 安装 / 更新 LinkSeed CLI …"
  Invoke-RestMethod $CliInstallUrl | Invoke-Expression
  $env:Path = "$HOME\.local\bin;$env:Path"
  if (-not (Get-Command linkseed -ErrorAction SilentlyContinue)) {
    throw "linkseed 未出现在 PATH。请把 %USERPROFILE%\.local\bin 加入 PATH 后重开终端。"
  }
  Say ("      CLI 就绪：" + (Get-Command linkseed).Source)
}

# 2) Skills source
$tmp = $null
try {
  if ($env:SKILLS_LOCAL_DIR) {
    Say "[2/3] 使用本地 Skills 目录：$($env:SKILLS_LOCAL_DIR)"
    $repoRoot = $env:SKILLS_LOCAL_DIR
  } else {
    $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
    $candidateRoot = Resolve-Path (Join-Path $scriptDir "..")
    $localA = Join-Path $candidateRoot "linkseed-student-growth-report\SKILL.md"
    $localB = Join-Path $candidateRoot "linkseed-class-diagnosis-report\SKILL.md"
    if ((Test-Path $localA) -and (Test-Path $localB)) {
      Say "[2/3] 使用当前仓库：$candidateRoot"
      $repoRoot = "$candidateRoot"
    } else {
      Say "[2/3] 拉取 Skills（${SkillsGitUrl}@${SkillsGitRef}）…"
      $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("linkseed-skills-" + [guid]::NewGuid().ToString("N"))
      New-Item -ItemType Directory -Path $tmp | Out-Null
      $repoRoot = Join-Path $tmp "repo"
      git clone --depth 1 --branch $SkillsGitRef $SkillsGitUrl $repoRoot
      if ($LASTEXITCODE -ne 0) {
        git clone --depth 1 $SkillsGitUrl $repoRoot
      }
    }
  }

  foreach ($name in $Skills) {
    $skillMd = Join-Path $repoRoot (Join-Path $name "SKILL.md")
    if (-not (Test-Path $skillMd)) {
      throw "仓库中找不到 skill：$name/SKILL.md"
    }
  }
  $connectorSkillMd = Join-Path $repoRoot (Join-Path $ConnectorSkillSrc "SKILL.md")
  if (-not (Test-Path $connectorSkillMd)) {
    throw "仓库中找不到连接器技能：$ConnectorSkillSrc/SKILL.md"
  }

  # 3) Install into WorkBuddy
  Say "[3/3] 安装到 WorkBuddy：$DestDir"
  New-Item -ItemType Directory -Force -Path $DestDir | Out-Null
  foreach ($name in $Skills) {
    $src = Join-Path $repoRoot $name
    $dst = Join-Path $DestDir $name
    if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
    Copy-Item -Recurse -Force $src $dst
    Get-ChildItem -Recurse -Force $dst -Filter "__pycache__" -Directory -ErrorAction SilentlyContinue |
      Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Say "      ✓ $name"
  }
  # Install the connector's skill so the AI knows how to drive the CLI.
  $connectorSrc = Join-Path $repoRoot $ConnectorSkillSrc
  $connectorDst = Join-Path $DestDir $ConnectorSkillName
  if (Test-Path $connectorDst) { Remove-Item -Recurse -Force $connectorDst }
  New-Item -ItemType Directory -Force -Path $connectorDst | Out-Null
  Copy-Item -Recurse -Force (Join-Path $connectorSrc "*") $connectorDst
  Say "      ✓ $ConnectorSkillName（连接器技能）"
}
finally {
  if ($tmp -and (Test-Path $tmp)) {
    Remove-Item -Recurse -Force $tmp
  }
}

Write-Host @"

安装完成（WorkBuddy 教师学情套件）
  - LinkSeed CLI
  - $($Skills -join ', ')
  - $ConnectorSkillName（连接器技能）

下一步：
  1) 完全退出并重新打开 WorkBuddy（或新开对话）
  2) 本机终端登录：
       linkseed auth login --base-url https://linkseedapi.lessonian.com --username <账号>
  3) 验证：linkseed auth whoami --json
  4) 在 WorkBuddy 试：「给学生 8 生成近一个月的数学学习成长报告」

"@
