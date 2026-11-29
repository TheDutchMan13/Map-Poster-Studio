# update_release.ps1  -  publish (or re-publish) Map Poster Studio on GitHub.
#
# One command does everything:
#   1. commits whatever you changed (message: "Map Poster Studio X.Y.Z"),
#   2. runs the theme regression test (skipped if you haven't built yet),
#   3. pushes main to GitHub,
#   4. tags the version in mapposter\__init__.py (vX.Y.Z) and pushes the tag.
#      GitHub then builds the installer and publishes the release; this script
#      follows the build and opens the release page when it is up.
#
# If a release or tag for this version already exists on GitHub, it is REPLACED
# with a fresh build of your current code (you are asked first; -Yes skips the
# question). To publish a new version number instead, raise __version__ in
# mapposter\__init__.py and installer\MapPosterStudio.iss first.
#
# Run it (from anywhere):
#     powershell -ExecutionPolicy Bypass -File "$env:USERPROFILE\Downloads\update_release.ps1"
#
# Options:
#     -Message "text"   commit message (default: Map Poster Studio X.Y.Z)
#     -Yes              don't ask before replacing an existing release
#     -DryRun           show what would happen and change nothing
#     -Local            build the installer on this PC instead of on GitHub
#     -Draft            with -Local: create the release as a draft
#     -NoWait           push the tag and stop; don't follow the GitHub build
#     -SkipTests        skip the local regression test
#     -Root "folder"    project folder (default: C:\MapPosterStudio)
#
# Needs: git, and GitHub CLI (gh) logged in (gh auth login).

param(
    [string]$Root = "C:\MapPosterStudio",
    [string]$Message = "",
    [switch]$Yes,
    [switch]$DryRun,
    [switch]$Local,
    [switch]$Draft,
    [switch]$NoWait,
    [switch]$SkipTests
)

# git and gh print progress on stderr; Windows PowerShell 5.1 treats that as an
# error under "Stop", so exit codes are checked by hand instead.
$ErrorActionPreference = "Continue"

function Fail($msg) {
    Write-Host ""
    Write-Host "ERROR: $msg" -ForegroundColor Red
    exit 1
}
function Step($msg) {
    Write-Host ""
    Write-Host "== $msg" -ForegroundColor Cyan
}
function Ask($question) {
    if ($Yes) { return $true }
    $a = Read-Host "$question (y/N)"
    return ($a -match '^(y|yes)$')
}

if (-not (Test-Path (Join-Path $Root "mapposter\__init__.py"))) {
    Fail "Project not found in $Root. Pass -Root <folder>."
}
Set-Location $Root
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Fail "git was not found." }
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Fail "GitHub CLI (gh) was not found. Install it from https://cli.github.com, then run: gh auth login"
}
gh auth status *> $null
if ($LASTEXITCODE -ne 0) { Fail "gh is not logged in. Run: gh auth login" }

# ---- version ------------------------------------------------------------------
$m = [regex]::Match((Get-Content "mapposter\__init__.py" -Raw), '__version__\s*=\s*"([^"]+)"')
if (-not $m.Success) { Fail "Could not read __version__ from mapposter\__init__.py" }
$Version = $m.Groups[1].Value
$Tag = "v$Version"
if (-not $Message) { $Message = "Map Poster Studio $Version" }

$iss = Get-Content "installer\MapPosterStudio.iss" -Raw -ErrorAction SilentlyContinue
if ($iss -and $iss -notmatch [regex]::Escape("`"$Version`"")) {
    Write-Host "Note: installer\MapPosterStudio.iss has a different default version than $Version." -ForegroundColor Yellow
    Write-Host "      (The build passes the right one, so this is harmless.)"
}

$branch = (git rev-parse --abbrev-ref HEAD).Trim()
$changed = @(git status --porcelain)
gh release view $Tag *> $null
$releaseExists = ($LASTEXITCODE -eq 0)
git fetch origin --tags --quiet
if ($LASTEXITCODE -ne 0) { Fail "Could not reach GitHub (git fetch failed). Check your internet connection." }
$remoteTag = [bool](git ls-remote --tags origin "refs/tags/$Tag")

Write-Host "Map Poster Studio $Version  (tag $Tag)"
Write-Host "Branch: $branch    Changed files: $($changed.Count)"
Write-Host ("GitHub release {0}: {1}" -f $Tag, $(if ($releaseExists) { "exists (will be replaced)" } elseif ($remoteTag) { "no, but the tag exists (will be moved)" } else { "not yet - this will create it" }))

if ($DryRun) {
    Write-Host ""
    Write-Host "Dry run: nothing was changed." -ForegroundColor Yellow
    exit 0
}

# ---- 1. commit ------------------------------------------------------------------
Step "Committing your changes"
if ($changed.Count -gt 0) {
    if (-not (git config user.email)) {
        git config user.name "TheDutchMan13"
        git config user.email "248779876+TheDutchMan13@users.noreply.github.com"
    }
    git add -A
    git commit -q -m $Message
    if ($LASTEXITCODE -ne 0) { Fail "git commit failed. Scroll up for the reason." }
    Write-Host "Committed $($changed.Count) changed file(s): $Message"
} else {
    Write-Host "Nothing new to commit."
}

# ---- 2. regression test -------------------------------------------------------------
if (-not $SkipTests) {
    Step "Theme regression test"
    if (Test-Path ".venv\Scripts\python.exe") {
        & .venv\Scripts\python.exe tests\regress.py
        if ($LASTEXITCODE -ne 0) {
            Write-Host ""
            Write-Host "The theme test found changes (see tests\output\*_diff.png)." -ForegroundColor Yellow
            if (-not (Ask "Publish anyway?")) {
                Fail "Stopped. If the changes are intended run: run_tests.bat --update, then run this again."
            }
        }
    } else {
        Write-Host "(no .venv yet, skipping; GitHub runs the test anyway)"
    }
}

# ---- 3. main ----------------------------------------------------------------------------
Step "Updating main on GitHub"
if ($branch -ne "main") {
    git checkout main --quiet
    if ($LASTEXITCODE -ne 0) { Fail "Could not switch to main." }
    git merge --ff-only $branch --quiet
    if ($LASTEXITCODE -ne 0) { Fail "main cannot fast-forward to $branch. Rebase $branch onto main first." }
}
$behind = [int](git rev-list --count "main..origin/main")
if ($behind -gt 0) { Fail "GitHub has $behind commit(s) you don't have. Run: git pull --rebase, then this again." }
$ahead = [int](git rev-list --count "origin/main..main")
if ($ahead -gt 0) {
    git push origin main
    if ($LASTEXITCODE -ne 0) { Fail "git push failed. Scroll up for the reason." }
    Write-Host "Pushed $ahead commit(s)."
} else {
    Write-Host "main is already up to date on GitHub."
}

# ---- 4. replace an existing release / tag ------------------------------------------------
$head = (git rev-parse HEAD).Trim()
if ($releaseExists -or $remoteTag) {
    Step "Replacing $Tag"
    if (-not (Ask "Delete the existing $Tag (release and tag) and publish a fresh one?")) {
        Fail "Stopped. Nothing was deleted."
    }
    if ($releaseExists) {
        gh release delete $Tag --cleanup-tag --yes
        if ($LASTEXITCODE -ne 0) { Fail "Could not delete the old release." }
    } elseif ($remoteTag) {
        git push origin ":refs/tags/$Tag"
    }
    if (git tag -l $Tag) { git tag -d $Tag | Out-Null }
    Write-Host "Old $Tag removed."
}

# ---- 5a. build on this PC ----------------------------------------------------------------------
if ($Local) {
    Step "Building and releasing on this PC"
    $script = Join-Path $Root "tools\create_release.ps1"
    if (-not (Test-Path $script)) { Fail "tools\create_release.ps1 is missing." }
    $rel = @{ Root = $Root }
    if ($Draft) { $rel.Draft = $true }
    & $script @rel
    if ($LASTEXITCODE -ne 0) { Fail "The local release did not finish. See the messages above." }
    Write-Host "All done." -ForegroundColor Green
    exit 0
}

# ---- 5b. tag; GitHub builds and publishes -------------------------------------------------------
if (-not (Test-Path ".github\workflows\release.yml")) {
    Fail ".github\workflows\release.yml is missing, so GitHub can't build. Use -Local to build on this PC."
}
Step "Tagging $Tag"
git tag -a $Tag -m "Map Poster Studio $Version"
if ($LASTEXITCODE -ne 0) { Fail "Could not create the tag." }
git push origin $Tag
if ($LASTEXITCODE -ne 0) { Fail "Could not push the tag $Tag." }
Write-Host "Tag pushed. GitHub is building the installer (about 10 minutes)."

if ($NoWait) {
    Write-Host "Follow it with: gh run list --workflow release.yml"
    exit 0
}

Step "Following the GitHub build"
$runId = $null
for ($i = 0; $i -lt 30 -and -not $runId; $i++) {
    Start-Sleep -Seconds 4
    $runId = gh run list --workflow release.yml --branch $Tag --limit 1 --json databaseId --jq ".[0].databaseId" 2>$null
}
if (-not $runId) { Fail "Could not find the GitHub build. Look under the Actions tab of the repository." }
gh run watch $runId --exit-status
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "The GitHub build failed. Details: gh run view $runId --log-failed" -ForegroundColor Red
    Write-Host "To build on this PC instead, run this script again with -Local."
    exit 1
}

Step "Done"
gh release view $Tag --web
Write-Host "Release $Tag is up." -ForegroundColor Green
