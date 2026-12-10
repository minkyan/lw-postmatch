[CmdletBinding()]
param(
    [string]$GamePath = "C:\Program Files (x86)\Steam\steamapps\common\Lambda Wars"
)

$ErrorActionPreference = "Stop"
$game = (Resolve-Path -LiteralPath $GamePath).Path
$lw = Join-Path $game "lambdawars"

if (-not (Test-Path -LiteralPath (Join-Path $lw "python"))) {
    throw "Not a Lambda Wars install: $game"
}

$py = Join-Path $lw "python\postmatch"
$auto = Join-Path $lw "python\autorun_once\lw_postmatch.py"
$ui = Join-Path $lw "ui\viewport\wars"

if (Test-Path -LiteralPath $py) {
    Remove-Item -LiteralPath $py -Recurse -Force
    Write-Host "removed postmatch module"
}
if (Test-Path -LiteralPath $auto) {
    Remove-Item -LiteralPath $auto -Force
    Write-Host "removed autorun bootstrap"
}

foreach ($name in @("postgame.html", "postgame.css")) {
    $target = Join-Path $ui $name
    $backup = "$target.bak_pre_postmatch"
    if (Test-Path -LiteralPath $backup) {
        Copy-Item -LiteralPath $backup -Destination $target -Force
        Write-Host "restored $name"
    }
}

Write-Host ""
Write-Host "Uninstalled lw-postmatch. Runtime files (lw_report.json, lw_reports,"
Write-Host "lw_postmatch.log) were left in the game folder."
Write-Host "Restart Lambda Wars."
