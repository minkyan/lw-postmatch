[CmdletBinding()]
param(
    [string]$GamePath = "C:\Program Files (x86)\Steam\steamapps\common\Lambda Wars"
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$game = (Resolve-Path -LiteralPath $GamePath).Path
$lw = Join-Path $game "lambdawars"

if (-not (Test-Path -LiteralPath (Join-Path $lw "python"))) {
    throw "Not a Lambda Wars install: $game"
}

$pySrc = Join-Path $here "lambdawars\python\postmatch"
$pyDst = Join-Path $lw "python\postmatch"
$autoSrc = Join-Path $here "lambdawars\python\autorun_once\lw_postmatch.py"
$autoDst = Join-Path $lw "python\autorun_once"
$uiSrc = Join-Path $here "lambdawars\ui\viewport\wars"
$uiDst = Join-Path $lw "ui\viewport\wars"

New-Item -ItemType Directory -Force -Path $pyDst | Out-Null
New-Item -ItemType Directory -Force -Path $autoDst | Out-Null
New-Item -ItemType Directory -Force -Path $uiDst | Out-Null

foreach ($name in @("postgame.html", "postgame.css")) {
    $target = Join-Path $uiDst $name
    $backup = "$target.bak_pre_postmatch"
    if ((Test-Path -LiteralPath $target) -and -not (Test-Path -LiteralPath $backup)) {
        Copy-Item -LiteralPath $target -Destination $backup -Force
        Write-Host "backed up $name"
    }
}

Copy-Item -Path (Join-Path $pySrc "*") -Destination $pyDst -Recurse -Force
Copy-Item -LiteralPath $autoSrc -Destination (Join-Path $autoDst "lw_postmatch.py") -Force
Copy-Item -LiteralPath (Join-Path $uiSrc "postgame.html") -Destination $uiDst -Force
Copy-Item -LiteralPath (Join-Path $uiSrc "postgame.css") -Destination $uiDst -Force

Write-Host ""
Write-Host "Installed lw-postmatch into:"
Write-Host "  $game"
Write-Host ""
Write-Host "Restart Lambda Wars, then use lw_report_test in the console."
