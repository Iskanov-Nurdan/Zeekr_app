$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$archiveName = "zeekr-release.zip"
$archivePath = Join-Path $projectRoot $archiveName
$stagingPath = Join-Path ([System.IO.Path]::GetTempPath()) ("zeekr-release-" + [System.Guid]::NewGuid().ToString("N"))

$excludedDirectories = @(".git", ".venv", "__pycache__")
$excludedFiles = @("db.sqlite3", "db.sqlite3-journal", $archiveName)

New-Item -ItemType Directory -Path $stagingPath | Out-Null

try {
    Get-ChildItem -LiteralPath $projectRoot -Force | Where-Object {
        $_.Name -notin $excludedDirectories -and $_.Name -notin $excludedFiles
    } | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $stagingPath -Recurse -Force
    }

    Get-ChildItem -LiteralPath $stagingPath -Recurse -Force | Where-Object {
        $_.PSIsContainer -and $_.Name -in $excludedDirectories
    } | Remove-Item -Recurse -Force

    Get-ChildItem -LiteralPath $stagingPath -Recurse -Force | Where-Object {
        -not $_.PSIsContainer -and $_.Name -in $excludedFiles
    } | Remove-Item -Force

    if (Test-Path -LiteralPath $archivePath) {
        Remove-Item -LiteralPath $archivePath -Force
    }

    Compress-Archive -Path (Join-Path $stagingPath '*') -DestinationPath $archivePath -Force
    Write-Output "Created $archivePath"
}
finally {
    if (Test-Path -LiteralPath $stagingPath) {
        Remove-Item -LiteralPath $stagingPath -Recurse -Force
    }
}
