# One-command WorkBuddy setup for teachers (Windows).
# Installs LinkSeed CLI + skills into %USERPROFILE%\.workbuddy\skills\
#
# Usage (PowerShell):
#   irm https://linkseedcdn.lessonian.com/dist/linkseedai/install.ps1 | iex
#   # or:
#   .\install\install-workbuddy.ps1
#   .\install\install-workbuddy.ps1 -Uninstall
#
# Optional env:
#   LINKSEED_BASE_URL / LINKSEED_FALLBACK_URL / LINKSEED_VERSION
#   LINKSEED_BIN_DIR / DEST_DIR / LINKSEED_NO_SKILLS / SKIP_CLI

param(
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$DefaultBase = "https://linkseedcdn.lessonian.com/dist/linkseedai"
$BaseUrl = if ($env:LINKSEED_BASE_URL) { $env:LINKSEED_BASE_URL.TrimEnd('/') } else { $DefaultBase }
$FallbackUrl = if ($env:LINKSEED_FALLBACK_URL) { $env:LINKSEED_FALLBACK_URL.TrimEnd('/') } else { "" }
$DestBin = if ($env:LINKSEED_BIN_DIR) { $env:LINKSEED_BIN_DIR } else { Join-Path $HOME ".local\bin" }
$DestDir = if ($env:DEST_DIR) { $env:DEST_DIR } else { Join-Path $HOME ".workbuddy\skills" }
$WantVersion = if ($env:LINKSEED_VERSION) { $env:LINKSEED_VERSION } else { "" }

$Skills = @(
    "linkseed-student-growth-report",
    "linkseed-class-diagnosis-report"
)
$ConnectorSkillName = "linkseed"

$Arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "amd64" }
$Platform = "windows-$Arch"

function Say([string]$Message) { Write-Host $Message }
function Warn([string]$Message) { Write-Warning $Message }

function Retire-LegacySkill {
    $skillsRoot = [IO.Path]::GetFullPath($DestDir).TrimEnd([IO.Path]::DirectorySeparatorChar)
    $legacyPath = [IO.Path]::GetFullPath((Join-Path $skillsRoot "linkseed-team-learning-report"))
    if ((Split-Path -Parent $legacyPath) -ne $skillsRoot) { throw "旧技能路径越界" }
    if (-not (Test-Path -LiteralPath $legacyPath)) { return }
    $backupRoot = Join-Path (Split-Path -Parent $skillsRoot) ".linkseed-retired-skills"
    New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null
    $backupRoot = [IO.Path]::GetFullPath($backupRoot)
    $backupPath = [IO.Path]::GetFullPath((Join-Path $backupRoot ("team-" + [Guid]::NewGuid().ToString("N"))))
    if ((Split-Path -Parent $backupPath) -ne $backupRoot) { throw "旧技能备份路径越界" }
    Move-Item -LiteralPath $legacyPath -Destination $backupPath
    Say "      已归档旧独立team入口：$backupPath"
}

function Save-File([string]$Url, [string]$OutFile) {
    $part = "$OutFile.part"
    for ($i = 0; $i -lt 3; $i++) {
        try {
            Invoke-WebRequest -Uri $Url -OutFile $part -UseBasicParsing -TimeoutSec 300
            Move-Item -Force $part $OutFile
            return
        }
        catch {
            if ($i -eq 2) { throw "下载失败：$Url`n$($_.Exception.Message)" }
            Start-Sleep -Seconds 2
        }
    }
}

function Get-Hash([string]$Path) {
    (Get-FileHash -Algorithm SHA256 -Path $Path).Hash.ToLower()
}

if ($Uninstall) {
    Say "== 卸载 LinkSeed =="
    foreach ($name in @($Skills + $ConnectorSkillName)) {
        $target = Join-Path $DestDir $name
        if (Test-Path $target) {
            Remove-Item -Recurse -Force $target
            Say "  ✓ 移除 $target"
        }
    }
    $exe = Join-Path $DestBin "linkseed.exe"
    if (Test-Path $exe) {
        Remove-Item -Force $exe
        Say "  ✓ 移除 $exe"
    }
    Say "  完成。如需彻底清理，可手动删除 $DestBin"
    return
}

Say "=== LinkSeed × WorkBuddy 一键安装 ==="
Say "平台：$Platform"

# 1) 解析可用源
$Base = $null
$Latest = $null
foreach ($candidate in @($BaseUrl, $FallbackUrl)) {
    if (-not $candidate) { continue }
    try {
        $Latest = Invoke-RestMethod -Uri "$candidate/latest.json" -UseBasicParsing -TimeoutSec 30
        $Base = $candidate
        break
    }
    catch {
        Warn "源不可用，尝试下一个：$candidate"
    }
}
if (-not $Base) {
    throw "所有下载源均不可用。请检查网络，或设置 LINKSEED_BASE_URL 指向可用镜像。"
}
Say "源：$Base"

$Version = if ($WantVersion) { $WantVersion } else { "$($Latest.version)" }
if (-not $Version) { throw "无法从 latest.json 读取版本号" }
Say "版本：v$Version"

$VersionBase = "$Base/versions/v$Version"
$TempFiles = @()

try {
    # 2) CLI
    if ($env:SKIP_CLI -eq "1") {
        Say "[1/2] 跳过 CLI 安装（SKIP_CLI=1）"
    }
    else {
        Say "[1/2] 安装 LinkSeed CLI（$Platform）…"

        try {
            $plat = Invoke-RestMethod -Uri "$VersionBase/$Platform.json" -UseBasicParsing -TimeoutSec 30
        }
        catch {
            throw "找不到平台清单：$VersionBase/$Platform.json（v$Version 可能未发布 $Platform 包）"
        }
        if (-not $plat.file -or -not $plat.sha256) {
            throw "平台清单格式不正确：$VersionBase/$Platform.json"
        }

        Say "      下载 $($plat.file)"
        $pkg = Join-Path $env:TEMP ("linkseed-" + [guid]::NewGuid().ToString("N") + ".zip")
        $TempFiles += $pkg
        Save-File "$VersionBase/$($plat.file)" $pkg

        if ((Get-Hash $pkg) -ne $plat.sha256.ToLower()) {
            throw "校验失败：$($plat.file) 的 sha256 不匹配。请重试；若持续失败请联系管理员。"
        }

        $extract = Join-Path $env:TEMP ("linkseed-x-" + [guid]::NewGuid().ToString("N"))
        $TempFiles += $extract
        Expand-Archive -Path $pkg -DestinationPath $extract -Force

        $exe = Join-Path $extract "linkseed.exe"
        if (-not (Test-Path $exe)) { throw "安装包内容异常：缺少 linkseed.exe" }

        New-Item -ItemType Directory -Force -Path $DestBin | Out-Null
        Copy-Item -Force $exe (Join-Path $DestBin "linkseed.exe")
        Say "      ✓ $(Join-Path $DestBin 'linkseed.exe')"

        $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
        if ($env:LINKSEED_NO_PATH -ne "1" -and $userPath -notlike "*$DestBin*") {
            [Environment]::SetEnvironmentVariable("Path", "$DestBin;$userPath", "User")
            Say "      已把 $DestBin 写入用户 PATH，重开终端后生效"
        }
        $env:Path = "$DestBin;$env:Path"
    }

    # 3) Skills
    if ($env:LINKSEED_NO_SKILLS -eq "1") {
        Say "[2/2] 跳过技能安装（LINKSEED_NO_SKILLS=1）"
    }
    else {
        Say "[2/2] 安装 WorkBuddy 技能到 $DestDir …"
        New-Item -ItemType Directory -Force -Path $DestDir | Out-Null

        try {
            $sk = Invoke-RestMethod -Uri "$VersionBase/skills.json" -UseBasicParsing -TimeoutSec 30
        }
        catch {
            throw "找不到技能清单：$VersionBase/skills.json"
        }
        if (-not $sk.file -or -not $sk.sha256) {
            throw "技能清单格式不正确：$VersionBase/skills.json"
        }

        Say "      下载 $($sk.file)"
        $spkg = Join-Path $env:TEMP ("linkseed-skills-" + [guid]::NewGuid().ToString("N") + ".tar.gz")
        $TempFiles += $spkg
        Save-File "$VersionBase/$($sk.file)" $spkg

        if ((Get-Hash $spkg) -ne $sk.sha256.ToLower()) {
            throw "校验失败：$($sk.file) 的 sha256 不匹配"
        }

        $sx = Join-Path $env:TEMP ("linkseed-skills-x-" + [guid]::NewGuid().ToString("N"))
        $TempFiles += $sx
        New-Item -ItemType Directory -Force -Path $sx | Out-Null
        tar -xzf $spkg -C $sx
        if ($LASTEXITCODE -ne 0) {
            throw "解压失败。Windows 10 1803 以下系统缺少 tar，请升级系统后重试。"
        }

        foreach ($name in @($Skills + $ConnectorSkillName)) {
            $src = Join-Path $sx $name
            if (-not (Test-Path $src)) { throw "技能包中缺少 $name" }
            $dst = Join-Path $DestDir $name
            if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
            Copy-Item -Recurse -Force $src $dst
            Say "      ✓ $name"
        }
        Retire-LegacySkill
    }
}
finally {
    foreach ($item in $TempFiles) {
        if ($item -and (Test-Path $item)) {
            Remove-Item -Recurse -Force $item -ErrorAction SilentlyContinue
        }
    }
}

Write-Host @"

安装完成（LinkSeed 教师学情套件）
  - LinkSeed CLI
  - $($Skills -join ', ')
  - $ConnectorSkillName（连接器技能）

下一步：
  1) 完全退出并重新打开 WorkBuddy（或新开对话）
  2) 本机终端登录（不要把密码写进聊天）：
       linkseed auth login --base-url https://linkseedapi.lessonian.com --username <账号>
  3) 验证：linkseed auth whoami --json
  4) 在 WorkBuddy 试：「给学生 8 生成近一个月的数学学习成长报告」

"@
