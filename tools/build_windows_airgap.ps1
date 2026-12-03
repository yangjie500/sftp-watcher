param(
    [ValidatePattern('^\d+\.\d+\.\d+$')]
    [string]$PythonVersion = "3.11.9",
    [ValidatePattern('^[a-fA-F0-9]{64}$')]
    [string]$PythonSha256 = "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b",
    [ValidatePattern('^\d+\.\d+\.\d+(\.\d+)?$')]
    [string]$GitVersion = "2.56.1.2",
    [ValidatePattern('^[a-fA-F0-9]{64}$')]
    [string]$GitSha256 = "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28"
)

$ErrorActionPreference = "Stop"

function Invoke-CheckedCommand {
    param(
        [string]$Executable,
        [string[]]$Arguments
    )

    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable failed with exit code $LASTEXITCODE"
    }
}

function Get-VerifiedArchive {
    param(
        [string]$Uri,
        [string]$Destination,
        [string]$ExpectedSha256
    )

    Invoke-WebRequest -Uri $Uri -OutFile $Destination
    $ActualSha256 = (Get-FileHash -Path $Destination -Algorithm SHA256).Hash
    if ($ActualSha256 -ne $ExpectedSha256) {
        Remove-Item -LiteralPath $Destination -Force
        throw "SHA-256 mismatch for $Uri. Expected $ExpectedSha256; got $ActualSha256."
    }
}

if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw "Build this bundle on Windows using AMD64 CPython."
}

$Root = Resolve-Path "."
if ($Root.Path -ne (Resolve-Path (Join-Path $PSScriptRoot "..")).Path) {
    throw "Run this script from the repository root."
}
foreach ($RequiredPath in @("pyproject.toml", "uv.lock", "alembic.ini", "alembic")) {
    if (-not (Test-Path $RequiredPath)) {
        throw "Required build input is missing: $RequiredPath"
    }
}

# Hosted runners can expose several installations; use the first match on PATH.
# Passing all matches to the string parameter would join them into an invalid path.
$Python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$Uv = (Get-Command uv -CommandType Application | Select-Object -First 1).Source
$PythonInfo = Invoke-CheckedCommand $Python @(
    "-c",
    "import json, platform, struct, sys; print(json.dumps(dict(version=platform.python_version(), implementation=platform.python_implementation(), machine=platform.machine(), bits=struct.calcsize('P') * 8, executable=sys.executable)))"
) | ConvertFrom-Json
if ($PythonInfo.version -ne $PythonVersion -or
    $PythonInfo.implementation -ne "CPython" -or
    $PythonInfo.machine -notin @("AMD64", "x86_64") -or
    $PythonInfo.bits -ne 64) {
    throw "Build Python must be AMD64 CPython $PythonVersion; found $($PythonInfo.version) $($PythonInfo.machine) $($PythonInfo.bits)-bit."
}
$Python = $PythonInfo.executable
Invoke-CheckedCommand $Python @("-m", "pip", "--version")
Invoke-CheckedCommand $Uv @("--version")

$Bundle = Join-Path $Root "dist/windows-airgap"
$PythonDir = Join-Path $Bundle "python"
$GitDir = Join-Path $Bundle "git"
$SitePackages = Join-Path $Bundle "app/Lib/site-packages"
$Wheelhouse = Join-Path $Bundle "wheelhouse"
$Requirements = Join-Path $Bundle "requirements.txt"

if (Test-Path $Bundle) {
    Remove-Item -Recurse -Force $Bundle
}
New-Item -ItemType Directory -Force $PythonDir, $GitDir, $SitePackages, $Wheelhouse | Out-Null

# Keep runtime dependencies pinned and hashed; build tools remain separate.
Invoke-CheckedCommand $Uv @(
    "export", "--locked", "--no-dev", "--no-default-groups", "--no-emit-project",
    "--format", "requirements.txt", "--output-file", $Requirements,
    "--python", $Python, "--no-python-downloads"
)
Invoke-CheckedCommand $Python @(
    "-m", "pip", "--isolated", "download", "--dest", $Wheelhouse,
    "--only-binary=:all:", "--require-hashes", "--no-deps", "-r", $Requirements
)
Invoke-CheckedCommand $Uv @(
    "build", "--wheel", "--out-dir", $Wheelhouse,
    "--python", $Python, "--no-python-downloads"
)

# The wheelhouse is recreated for each build, so stale application wheels cannot win.
$Wheels = @(Get-ChildItem -Path $Wheelhouse -Filter "sftp_watcher-*.whl")
if ($Wheels.Count -ne 1) {
    throw "Expected exactly one application wheel; found $($Wheels.Count)."
}
$Wheel = $Wheels[0]

Invoke-CheckedCommand $Python @(
    "-m", "pip", "--isolated", "install", "--no-index", "--find-links", $Wheelhouse,
    "--target", $SitePackages, "--only-binary=:all:", "--require-hashes",
    "--no-deps", "--no-compile", "-r", $Requirements
)
Invoke-CheckedCommand $Python @(
    "-m", "pip", "--isolated", "install", "--no-index", "--no-deps",
    "--no-compile", "--target", $SitePackages, $Wheel.FullName
)

$EmbeddedZip = "python-$PythonVersion-embed-amd64.zip"
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersion/$EmbeddedZip"
$EmbeddedZipPath = Join-Path $Bundle $EmbeddedZip

# Pin the digest of the archive fetched from python.org; update with PythonVersion.
Get-VerifiedArchive -Uri $PythonUrl -Destination $EmbeddedZipPath -ExpectedSha256 $PythonSha256
Expand-Archive -Path $EmbeddedZipPath -DestinationPath $PythonDir
Remove-Item -LiteralPath $EmbeddedZipPath -Force

# Pin the standard AMD64 MinGit ZIP, not the experimental BusyBox variant.
# Checksum source: https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.2
# Update GitVersion and GitSha256 together after reviewing the upstream release.
$GitParts = $GitVersion.Split('.')
$GitRevision = if ($GitParts.Count -eq 4) { $GitParts[3] } else { "1" }
$GitRelease = "$($GitParts[0]).$($GitParts[1]).$($GitParts[2]).windows.$GitRevision"
$GitArchiveName = "MinGit-$GitVersion-64-bit.zip"
$GitUrl = "https://github.com/git-for-windows/git/releases/download/v$GitRelease/$GitArchiveName"
$GitArchivePath = Join-Path $Bundle $GitArchiveName
Get-VerifiedArchive -Uri $GitUrl -Destination $GitArchivePath -ExpectedSha256 $GitSha256
Expand-Archive -Path $GitArchivePath -DestinationPath $GitDir
Remove-Item -LiteralPath $GitArchivePath -Force

# Keep the complete distribution, including helpers, certificates, and licenses.
$GitExecutable = Join-Path $GitDir "cmd/git.exe"
if (-not (Test-Path -LiteralPath $GitExecutable -PathType Leaf)) {
    throw "MinGit archive does not contain cmd/git.exe."
}
$ActualGitVersion = Invoke-CheckedCommand $GitExecutable @("--version")
if ($ActualGitVersion -ne "git version $GitRelease") {
    throw "Unexpected bundled Git version: $ActualGitVersion"
}

# Exercise the bundled executable without a remote service or credentials.
$GitSmokeDir = Join-Path $Bundle "git-smoke-test"
$GitSmokeRemote = Join-Path $GitSmokeDir "remote.git"
$GitSmokeWork = Join-Path $GitSmokeDir "work"
$GitSmokeHooks = Join-Path $GitSmokeDir "empty-hooks"
New-Item -ItemType Directory -Force $GitSmokeHooks | Out-Null
try {
    Invoke-CheckedCommand $GitExecutable @("init", "--bare", $GitSmokeRemote)
    Invoke-CheckedCommand $GitExecutable @("init", "--initial-branch=main", $GitSmokeWork)
    Set-Content -Path (Join-Path $GitSmokeWork "smoke.txt") -Value "Bundled Git smoke test" -Encoding ASCII
    Invoke-CheckedCommand $GitExecutable @("-C", $GitSmokeWork, "add", "smoke.txt")
    Invoke-CheckedCommand $GitExecutable @(
        "-C", $GitSmokeWork, "-c", "user.name=Bundle Smoke Test",
        "-c", "user.email=bundle-test@example.invalid", "-c", "core.hooksPath=$GitSmokeHooks",
        "commit", "--no-gpg-sign", "-m", "Test bundled Git"
    )
    Invoke-CheckedCommand $GitExecutable @(
        "-C", $GitSmokeWork, "-c", "core.hooksPath=$GitSmokeHooks",
        "push", "--no-signed", $GitSmokeRemote, "HEAD:refs/heads/main"
    )
    $LocalCommit = Invoke-CheckedCommand $GitExecutable @("-C", $GitSmokeWork, "rev-parse", "HEAD")
    $RemoteCommit = Invoke-CheckedCommand $GitExecutable @("--git-dir=$GitSmokeRemote", "rev-parse", "refs/heads/main")
    if ($LocalCommit -ne $RemoteCommit) {
        throw "Bundled Git smoke test pushed an unexpected commit."
    }
}
finally {
    if (Test-Path $GitSmokeDir) {
        Remove-Item -Recurse -Force $GitSmokeDir
    }
}

$PthFiles = @(Get-ChildItem -Path $PythonDir -Filter "python*._pth")
if ($PthFiles.Count -ne 1) {
    throw "Expected exactly one embedded Python ._pth file."
}
$PthFile = $PthFiles[0]
$PythonVersionParts = $PythonVersion -split "\."
$PythonZipName = "python$($PythonVersionParts[0])$($PythonVersionParts[1]).zip"

@"
$PythonZipName
.
..\app\Lib\site-packages
import site
"@ | Set-Content -Path $PthFile.FullName -Encoding ASCII

Copy-Item "alembic.ini" $Bundle
Copy-Item "alembic" $Bundle -Recurse

@"
@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
"%~dp0python\python.exe" -m alembic -c "%~dp0alembic.ini" upgrade head
exit /b %errorlevel%
"@ | Set-Content -Path (Join-Path $Bundle "migrate-db.bat") -Encoding ASCII

@"
@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
call "%~dp0migrate-db.bat"
if errorlevel 1 (
    echo Database migration failed; watcher was not started. 1>&2
    exit /b 1
)
if not exist "%~dp0git\cmd\git.exe" (
    echo Bundled Git is missing. Extract the complete application bundle. 1>&2
    exit /b 1
)
set "PATH=%~dp0git\cmd;%PATH%"
"%~dp0python\python.exe" -m sftp_watcher --env-file "%~dp0.env"
exit /b %errorlevel%
"@ | Set-Content -Path (Join-Path $Bundle "run-sftp-watcher.bat") -Encoding ASCII

@"
@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
"%~dp0python\python.exe" -m sftp_watcher.db_admin %*
exit /b %errorlevel%
"@ | Set-Content -Path (Join-Path $Bundle "sftp-watcher-db.bat") -Encoding ASCII

Copy-Item (Join-Path $PSScriptRoot "windows_bundle_smoke.py") $Bundle
Invoke-CheckedCommand (Join-Path $PythonDir "python.exe") @(
    (Join-Path $Bundle "windows_bundle_smoke.py"),
    "--bundle", $Bundle, "--expected-python", $PythonVersion
)

Compress-Archive `
    -Path (Join-Path $Bundle "*") `
    -DestinationPath "dist/sftp-watcher-windows-airgap.zip" `
    -Force
