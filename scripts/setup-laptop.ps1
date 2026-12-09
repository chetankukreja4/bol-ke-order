# Set up a second Windows computer (a laptop) to work on Bol-ke-Order.
# Run in PowerShell:
#   powershell -ExecutionPolicy Bypass -File setup-laptop.ps1 -Kit D:\laptop-kit
# -Kit  : the private folder copied from the main PC (pendrive). It is never in git:
#         .env, ssh\oracle_bko, data\, claude-memory\, shop-data\, launch.json
# -Root : where the code goes (default C:\scaler). Safe to run again: it only adds what is missing.
param(
    [Parameter(Mandatory = $true)][string]$Kit,
    [string]$Root = "C:\scaler"
)
# Continue: in Windows PowerShell 5.1 a native tool writing to stderr (git clone does) would
# otherwise stop the script. Each native step checks its exit code instead.
$ErrorActionPreference = "Continue"
function Must($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
if (-not (Test-Path $Kit)) { throw "Kit folder not found: $Kit" }

Step "1. Tools (Git, Python 3.12, GitHub CLI)"
foreach ($t in @(@("git", "Git.Git"), @("py", "Python.Python.3.12"), @("gh", "GitHub.cli"))) {
    if (Have $t[0]) { Write-Host "$($t[0]) already there" }
    else { winget install -e --id $t[1] --accept-source-agreements --accept-package-agreements; Refresh-Path }
}
Refresh-Path

Step "2. Code"
New-Item -ItemType Directory -Force $Root | Out-Null
$repo = Join-Path $Root "bol-ke-order"
if (-not (Test-Path (Join-Path $repo ".git"))) { git clone -q https://github.com/chetankukreja4/bol-ke-order.git $repo 2>&1 | Out-Host; Must "git clone" }
else { git -C $repo checkout -q main 2>&1 | Out-Host; git -C $repo pull -q 2>&1 | Out-Host; Must "git pull" }

Step "3. Python packages and the Hindi voice"
if (-not (Test-Path (Join-Path $repo ".venv"))) {
    # 3.12 matches the Docker image; any newer Python 3 also works (the main PC runs 3.14)
    $ver = "-3"
    py -3.12 -c "pass" 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) { $ver = "-3.12" }
    py $ver -m venv (Join-Path $repo ".venv"); Must "python venv"
}
$py = Join-Path $repo ".venv\Scripts\python.exe"
& $py -m pip install -q --upgrade pip 2>&1 | Out-Null
& $py -m pip install -q -r (Join-Path $repo "requirements.txt"); Must "pip install"
if (-not (Test-Path (Join-Path $repo "models\hi_IN-pratham-medium.onnx"))) {
    Push-Location $repo; & $py scripts/get_voice.py models; Pop-Location
}

Step "4. Private files from the kit (keys, local orders, shop data)"
function Copy-IfMissing($from, $to) {
    if (-not (Test-Path $from)) { Write-Host "not in kit: $from"; return }
    if (Test-Path $to) { Write-Host "kept existing: $to"; return }
    New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null
    Copy-Item -Recurse $from $to; Write-Host "copied: $to"
}
Copy-IfMissing (Join-Path $Kit ".env") (Join-Path $repo ".env")
Copy-IfMissing (Join-Path $Kit "data") (Join-Path $repo "data")
Copy-IfMissing (Join-Path $Kit "shop-data") (Join-Path $HOME "Downloads\bko-shop-data")
$launch = Join-Path $Kit "launch.json"
if ((Test-Path $launch) -and -not (Test-Path (Join-Path $Root ".claude\launch.json"))) {
    # the main PC's paths (E:/scaler) become this computer's
    New-Item -ItemType Directory -Force (Join-Path $Root ".claude") | Out-Null
    (Get-Content $launch -Raw).Replace("E:/scaler", ($Root -replace "\\", "/")) |
        Set-Content -Encoding utf8 (Join-Path $Root ".claude\launch.json")
    Write-Host "copied: launch.json (paths changed to $Root)"
}

Step "5. SSH key for the Oracle server (ssh bko)"
$ssh = Join-Path $HOME ".ssh"
New-Item -ItemType Directory -Force $ssh | Out-Null
$key = Join-Path $ssh "oracle_bko"
Copy-IfMissing (Join-Path $Kit "ssh\oracle_bko") $key
if (Test-Path $key) {
    # OpenSSH refuses a key other users can read
    icacls $key /inheritance:r /grant:r "$($env:USERNAME):(R)" | Out-Null
    $cfg = Join-Path $ssh "config"
    if (-not ((Test-Path $cfg) -and (Select-String -Quiet -Path $cfg -Pattern "^Host bko$"))) {
        Add-Content -Encoding ascii $cfg "`nHost bko`n    HostName 130.210.50.127`n    User ubuntu`n    IdentityFile ~/.ssh/oracle_bko`n"
        Write-Host "added 'Host bko' to $cfg"
    }
}

Step "6. Claude memory (Hinglish replies, keep HANDOFF updated)"
# Claude Code keeps a project's memory under ~/.claude/projects/<folder path, with : and \ as ->/memory
foreach ($dir in @($Root, $repo)) {  # Claude may be opened in either folder
    $proj = ($dir -replace "[^A-Za-z0-9]", "-")
    Copy-IfMissing (Join-Path $Kit "claude-memory") (Join-Path $HOME ".claude\projects\$proj\memory")
}

Step "7. Tests"
Push-Location $repo
& $py -m pytest -q
Pop-Location

Write-Host "`nDone. Still to do by hand:" -ForegroundColor Green
Write-Host "  gh auth login            (GitHub sign-in, for push and PRs)"
Write-Host "  git config --global user.name / user.email   (if this computer has none)"
Write-Host "  ssh bko                  (checks the Oracle server key)"
Write-Host "  Open Claude Code in $Root and say: HANDOFF.md padho"
