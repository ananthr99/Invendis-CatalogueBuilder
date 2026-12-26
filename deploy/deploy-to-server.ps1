# Deploy Invendis Catalogue Builder to the Linux server, from this PC, in one command.
# From the repository folder (or double-click deploy\deploy.cmd):
#
#     powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1             # install / update
#     powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1 -Status     # installed vs GitHub
#     powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1 -History    # past deployments
#     powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1 -Version 88f4c69   # a specific commit
#
# What it does:
#   1. checks your work is committed and pushed (the server installs what is on GitHub, not this PC);
#   2. connects to the server over SSH (host alias "portal-server" in ~\.ssh\config, as for the Employee Portal);
#   3. FIRST TIME: copies the repository from GitHub to the server and runs deploy/install.sh with
#        - the Microsoft IDs from backend\.env  (AZURE_TENANT_ID, AZURE_CLIENT_ID)
#        - the editors from backend\work\allowed_users.txt (or the older backend\allowed_users.txt)
#        - the website address = the server's address in your SSH settings (or -Site)
#      and removes the copy afterwards;
#      LATER: runs "sudo catalogue-deploy" there (fetches the latest commit from GitHub and installs it).
# You type only your sudo password on the server. The summary at the end shows the website address.
param(
    [string]$Server = "portal-server",   # an ssh host alias, or user@address
    [string]$Site,                        # website address (first installation only); default: the SSH address
    [string]$Version,                     # install this commit/tag instead of the latest on GitHub
    [switch]$Status,
    [switch]$History,
    [switch]$Force,                       # deploy even if this PC has changes that are not on GitHub
    [switch]$DryRun                       # only show what would be run on the server
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

foreach ($tool in "ssh", "git") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool not found. (ssh: Settings > System > Optional features > OpenSSH Client.)"
    }
}
function Ssh-Run([string]$cmd) {   # no input: Windows ssh can otherwise hang after the command has finished
    & ssh -n -o ConnectTimeout=15 $Server $cmd
}
function Ssh-Tty([string]$cmd) {   # with a terminal, so sudo can ask for the password
    # Returns nothing on purpose: capturing the output ($x = ...) would hide the server's messages and the
    # sudo password prompt. The exit code is in $LASTEXITCODE afterwards.
    if ($DryRun) { Write-Host "[dry run] ssh -t $Server $cmd"; $global:LASTEXITCODE = 0; return }
    & ssh -t -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=8 $Server $cmd
}

# ------------------------------------------------------------------------------------------------ status / history
if ($Status -or $History) {
    $opt = if ($Status) { "--status" } else { "--history" }
    Ssh-Tty "sudo catalogue-deploy $opt"
    exit $LASTEXITCODE
}

# ------------------------------------------------------------------------------------------------ 1. GitHub up to date?
Write-Host "==> Checking that your work is on GitHub"
$branch = "main"
# The server installs main. On another branch (e.g. feature work), stop with a clear message instead of
# "commits not pushed": the fixes to deploy are on main.
$current = (& git rev-parse --abbrev-ref HEAD).Trim()
if ($current -ne $branch -and -not $Version) {
    Write-Host "    You are on branch '$current', but the server installs '$branch'." -ForegroundColor Yellow
    Write-Host "    To deploy fixes:  git switch $branch   (commit or stash your work on '$current' first), then run this again." -ForegroundColor Yellow
    Write-Host "    To install another commit on purpose:  -Version <commit>" -ForegroundColor Yellow
    exit 1
}
$dirty = & git status --porcelain
& git fetch -q origin $branch
if ($LASTEXITCODE) { throw "Could not reach GitHub (git fetch failed)." }
$ahead = [int](& git rev-list --count "origin/$branch..HEAD")
$problems = @()
if ($dirty) { $problems += "you have changes that are not committed (git status)" }
if ($ahead -gt 0) { $problems += "$ahead commit(s) on this PC are not pushed to GitHub (git push)" }
if ($problems -and -not $Version) {
    Write-Host "    The server installs what is on GitHub ($branch), so these would NOT be deployed:" -ForegroundColor Yellow
    $problems | ForEach-Object { Write-Host "    - $_" -ForegroundColor Yellow }
    if (-not $Force) {
        Write-Host "    Commit and push first, or run again with -Force to deploy GitHub's version anyway." -ForegroundColor Yellow
        exit 1
    }
}
if ($Version -and $Version -notmatch '^[A-Za-z0-9._/-]+$') { throw "Not a valid version: $Version" }
Write-Host "    GitHub $branch : $(& git log -1 --format='%h  %s' "origin/$branch")"

# ------------------------------------------------------------------------------------------------ 2. connect
Write-Host "==> Connecting to $Server"
if ($DryRun) {
    $installed = "no"
} else {
    $installed = Ssh-Run 'if [ -x /usr/local/sbin/catalogue-deploy ]; then echo yes; else echo no; fi'
    if ($LASTEXITCODE) { throw "Cannot connect to $Server over SSH (see the message above)." }
    $installed = ($installed | Select-Object -Last 1).Trim()
}

# ------------------------------------------------------------------------------------------------ 3a. update
if ($installed -eq "yes") {
    Write-Host "==> Updating (enter your sudo password on the server if asked)"
    Ssh-Tty "sudo catalogue-deploy $Version"
    $rc = $LASTEXITCODE
} else {
    # -------------------------------------------------------------------------------------------- 3b. first time
    Write-Host "==> Not installed yet: first installation"
    function Env-Value([string]$key) {
        $line = Get-Content "backend\.env" -ErrorAction SilentlyContinue | Where-Object { $_ -match "^\s*$key\s*=" } | Select-Object -First 1
        if ($line) { return ($line -replace "^\s*$key\s*=\s*", "" -replace '\s+#.*$', "").Trim().Trim('"') }
        return ""
    }
    $guid = '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
    $tenant = Env-Value "AZURE_TENANT_ID"
    $client = Env-Value "AZURE_CLIENT_ID"
    if ($tenant -notmatch $guid -or $client -notmatch $guid) {
        throw "backend\.env needs AZURE_TENANT_ID and AZURE_CLIENT_ID (the IDs from the Azure app registration's Overview page)."
    }
    $editors = @()
    $editorsFile = @("backend\work\allowed_users.txt", "backend\allowed_users.txt") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($editorsFile) {
        $editors = Get-Content $editorsFile | ForEach-Object { ($_ -split "#")[0].Trim() } |
            Where-Object { $_ -match '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$' }
    }
    if (-not $editors) { throw "backend\work\allowed_users.txt has no editor emails: add at least yours." }
    if (-not $Site) {
        $Site = ((& ssh -G $Server | Where-Object { $_ -like "hostname *" } | Select-Object -First 1) -replace "^hostname\s+", "").Trim()
    }
    if ($Site -notmatch '^[A-Za-z0-9.-]+$') { throw "Not a valid website address: $Site (use -Site)" }
    $url = (& git remote get-url origin).Trim()
    if ($url -notmatch '^https://github\.com/[A-Za-z0-9._/-]+$') { throw "Unexpected GitHub address: $url" }
    $checkout = if ($Version) { "git -C ~/cb-setup checkout -q $Version && " } else { "" }

    Write-Host "    Website:   https://${Site}:8444/"
    Write-Host "    Sign-in:   tenant $($tenant.Substring(0, 8))..., client $($client.Substring(0, 8))... (from backend\.env)"
    Write-Host "    Editors:   $($editors -join ', ') (from $editorsFile)"
    Write-Host ""
    Write-Host "    Before the first sign-in, Azure needs this redirect URI (app registration > Authentication >"
    Write-Host "    Single-page application): https://${Site}:8444/" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "==> Installing on $Server (enter your sudo password on the server if asked; the first time takes several minutes)"
    # (no double quotes inside: Windows PowerShell 5.1 passes them to ssh incorrectly)
    $remote = "command -v git >/dev/null || { sudo apt-get update -q && sudo apt-get install -y -q git; } ; " +
              "rm -rf ~/cb-setup && git clone -q $url ~/cb-setup && $checkout" +
              "sudo env SITE=$Site AZURE_TENANT_ID=$tenant AZURE_CLIENT_ID=$client EDITORS=$($editors -join ',') " +
              "bash ~/cb-setup/deploy/install.sh; rc=`$?; rm -rf ~/cb-setup; exit `$rc"
    Ssh-Tty $remote
    $rc = $LASTEXITCODE
}

Write-Host ""
if ($rc -eq 0) {
    Write-Host "Done. Read the Summary above for the website address and anything that needs attention." -ForegroundColor Green
} else {
    Write-Host "The installation stopped with an error (exit code $rc): see the messages above." -ForegroundColor Red
    Write-Host "Full log on the server:  ssh $Server sudo tail -n 100 /var/log/catalogue-builder-install.log"
    exit $rc
}
